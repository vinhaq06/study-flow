import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from ai.llm import _get_api_keys

CHUNK_SIZE = 750
CHUNK_OVERLAP = 120
RRF_K = 60

EMBEDDING_MODELS = ("text-embedding-004", "gemini-embedding-001")


@dataclass
class Chunk:
    page_num: int
    chunk_idx: int
    text: str
    tokens: list[str]
    embedding: list[float] | None = None


class HybridIndex:
    """Chỉ mục kết hợp BM25 (từ khóa) + Dense Embedding (ngữ nghĩa) qua RRF."""

    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self.doc_freqs: Counter[str] = Counter()
        for c in chunks:
            self.doc_freqs.update(set(c.tokens))
        self.avgdl = (
            sum(len(c.tokens) for c in chunks) / len(chunks) if chunks else 1.0
        )

    def _bm25_scores(self, query_tokens: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
        n_docs = len(self.chunks)
        if n_docs == 0 or not query_tokens:
            return [0.0] * n_docs

        scores: list[float] = []
        for c in self.chunks:
            dl = len(c.tokens)
            tf_map = Counter(c.tokens)
            score = 0.0
            for qt in query_tokens:
                tf = tf_map.get(qt, 0)
                if tf == 0:
                    continue
                df = self.doc_freqs.get(qt, 0)
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                denom = tf + k1 * (1.0 - b + b * (dl / max(1.0, self.avgdl)))
                score += idf * ((tf * (k1 + 1.0)) / denom)
            scores.append(score)
        return scores

    def _dense_scores(self, query_text: str, query_tokens: list[str]) -> list[float]:
        has_embeddings = any(c.embedding is not None for c in self.chunks)
        if has_embeddings:
            q_emb = _embed_texts([query_text])
            if q_emb and q_emb[0]:
                qv = q_emb[0]
                return [
                    _cosine_sim(qv, c.embedding) if c.embedding is not None else 0.0
                    for c in self.chunks
                ]

        # Fallback: TF-IDF Cosine trên từ + bigram khi không gọi được Embedding API
        return self._tfidf_cosine_scores(query_tokens)

    def _tfidf_cosine_scores(self, query_tokens: list[str]) -> list[float]:
        n_docs = len(self.chunks)
        if n_docs == 0 or not query_tokens:
            return [0.0] * n_docs

        q_counts = Counter(query_tokens)
        q_weights: dict[str, float] = {}
        for tok, cnt in q_counts.items():
            df = self.doc_freqs.get(tok, 0)
            idf = math.log((n_docs + 1) / (df + 1)) + 1.0
            q_weights[tok] = cnt * idf

        q_norm = math.sqrt(sum(v * v for v in q_weights.values())) or 1.0
        scores: list[float] = []
        for c in self.chunks:
            c_counts = Counter(c.tokens)
            dot = 0.0
            c_sq = 0.0
            for tok, cnt in c_counts.items():
                df = self.doc_freqs.get(tok, 0)
                idf = math.log((n_docs + 1) / (df + 1)) + 1.0
                w = cnt * idf
                c_sq += w * w
                if tok in q_weights:
                    dot += w * q_weights[tok]
            c_norm = math.sqrt(c_sq) or 1.0
            scores.append(dot / (q_norm * c_norm))
        return scores

    def search(
        self,
        query: str,
        top_k: int = 8,
        page_start: int | None = None,
        page_end: int | None = None,
    ) -> list[Chunk]:
        if not self.chunks:
            return []

        valid_indices = [
            i
            for i, c in enumerate(self.chunks)
            if (page_start is None or c.page_num >= page_start)
            and (page_end is None or c.page_num <= page_end)
        ]
        if not valid_indices:
            return []

        q_tokens = _tokenize(query)
        bm25 = self._bm25_scores(q_tokens)
        dense = self._dense_scores(query, q_tokens)

        bm25_ranked = sorted(valid_indices, key=lambda i: bm25[i], reverse=True)
        dense_ranked = sorted(valid_indices, key=lambda i: dense[i], reverse=True)

        bm25_rank_map = {idx: rank for rank, idx in enumerate(bm25_ranked, start=1)}
        dense_rank_map = {idx: rank for rank, idx in enumerate(dense_ranked, start=1)}

        rrf_scores: dict[int, float] = {}
        for idx in valid_indices:
            rrf_scores[idx] = (
                1.0 / (RRF_K + bm25_rank_map[idx])
                + 1.0 / (RRF_K + dense_rank_map[idx])
            )

        top_indices = sorted(valid_indices, key=lambda i: rrf_scores[i], reverse=True)[:top_k]
        # Sắp xếp lại các đoạn được chọn theo đúng thứ tự trang để LLM đọc mạch lạc
        top_indices.sort(key=lambda i: (self.chunks[i].page_num, self.chunks[i].chunk_idx))
        return [self.chunks[i] for i in top_indices]


_INDEX_CACHE: dict[str, HybridIndex] = {}


def _tokenize(text: str) -> list[str]:
    words = re.findall(r"\w+", text.lower())
    bigrams = [f"{words[i]}_{words[i + 1]}" for i in range(len(words) - 1)]
    return words + bigrams


def _cosine_sim(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _embed_texts(texts: list[str]) -> list[list[float]] | None:
    """Tạo vector embedding qua Gemini API; trả về None nếu lỗi hoặc hết quota."""
    keys = _get_api_keys()
    if not keys or not texts:
        return None

    from google import genai

    client = genai.Client(api_key=keys[0])
    for model in EMBEDDING_MODELS:
        try:
            vectors: list[list[float]] = []
            # Gửi theo lô nhỏ 32 đoạn để tránh giới hạn payload
            for i in range(0, len(texts), 32):
                batch = texts[i : i + 32]
                res = client.models.embed_content(model=model, contents=batch)
                for emb in res.embeddings or []:
                    vectors.append(list(emb.values))
            if len(vectors) == len(texts):
                return vectors
        except Exception:
            continue
    return None


def _split_page_chunks(page_num: int, text: str) -> list[Chunk]:
    clean = text.strip()
    if not clean:
        clean = f"(Trang {page_num} là hình ảnh/sơ đồ/scan chưa có văn bản trích xuất sẵn)"

    if len(clean) <= CHUNK_SIZE:
        return [Chunk(page_num=page_num, chunk_idx=0, text=clean, tokens=_tokenize(clean))]

    chunks: list[Chunk] = []
    start = 0
    idx = 0
    while start < len(clean):
        end = min(len(clean), start + CHUNK_SIZE)
        if end < len(clean):
            # Ưu tiên ngắt ở cuối dòng hoặc dấu chấm câu gần nhất
            nl = clean.rfind("\n", start + CHUNK_SIZE // 2, end)
            dot = clean.rfind(". ", start + CHUNK_SIZE // 2, end)
            cut = max(nl, dot + 1 if dot != -1 else -1)
            if cut > start:
                end = cut

        piece = clean[start:end].strip()
        if piece:
            chunks.append(
                Chunk(page_num=page_num, chunk_idx=idx, text=piece, tokens=_tokenize(piece))
            )
            idx += 1

        if end >= len(clean):
            break
        start = max(end - CHUNK_OVERLAP, start + 1)

    return chunks


def get_or_build_index(pdf_id: str, pages: list) -> HybridIndex:
    if pdf_id in _INDEX_CACHE:
        return _INDEX_CACHE[pdf_id]

    all_chunks: list[Chunk] = []
    for p in pages:
        all_chunks.extend(_split_page_chunks(p.number, p.text))

    # Nhúng vector một lần duy nhất cho toàn bộ tài liệu (giới hạn 160 chunks để giữ độ trễ thấp)
    if 0 < len(all_chunks) <= 160:
        vectors = _embed_texts([c.text for c in all_chunks])
        if vectors:
            for c, vec in zip(all_chunks, vectors):
                c.embedding = vec

    index = HybridIndex(all_chunks)
    _INDEX_CACHE[pdf_id] = index
    return index


def retrieve_tutor_context(
    pdf_id: str,
    pages: list,
    query: str,
    page_start: int | None = None,
    page_end: int | None = None,
    top_k: int = 8,
) -> tuple[str, list[int]]:
    """Truy xuất Top-K đoạn liên quan nhất cho câu hỏi của sinh viên.

    Trả về: (chuỗi_ngữ_cảnh_đã_gắn_trang, danh_sách_số_trang_đã_trích).
    """
    lo = max(1, page_start or 1)
    hi = min(len(pages), page_end or len(pages))

    # Nếu tài liệu ngắn (<= 14.000 ký tự), giữ nguyên toàn bộ để không bỏ sót ngữ cảnh
    scoped_pages = [p for p in pages if lo <= p.number <= hi]
    full_chunks = [
        f"[Trang {p.number}]\n{p.text.strip() or f'(Trang {p.number} là hình ảnh/sơ đồ/scan)'}"
        for p in scoped_pages
    ]
    full_text = "\n\n".join(full_chunks)
    if len(full_text) <= 14_000:
        return full_text, [p.number for p in scoped_pages]

    index = get_or_build_index(pdf_id, pages)
    hits = index.search(query, top_k=top_k, page_start=lo, page_end=hi)
    if not hits:
        return full_text[:14_000], [p.number for p in scoped_pages[:5]]

    context = "\n\n".join(f"[Trang {c.page_num}]\n{c.text}" for c in hits)
    cited_pages = sorted({c.page_num for c in hits})
    return context, cited_pages