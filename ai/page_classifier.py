import re
from collections import Counter
from dataclasses import dataclass
from typing import Literal
import pymupdf

PageType = Literal["text", "diagram", "formula", "scan", "skip"]

PAGE_TYPE_LABELS: dict[PageType, str] = {
    "text": "Nhiều chữ (gom nhóm)",
    "diagram": "Sơ đồ / Hình ảnh",
    "formula": "Công thức toán",
    "scan": "Trang scan / Ảnh",
    "skip": "Bỏ qua (bìa/mục lục/rác)",
}

SKIP_KEYWORDS = (
    "thank you",
    "thanks for listening",
    "any questions",
    "q&a",
    "outline",
    "agenda",
    "table of contents",
    "mục lục",
    "nội dung trình bày",
    "cảm ơn",
    "hỏi đáp",
    "tài liệu tham khảo",
    "references",
)

TOC_HEADER_RE = re.compile(
    r"^(contents|table of contents|outline|agenda|syllabus|course overview|"
    r"mục lục|nội dung(\s+bài\s+học|\s+chương|\s+môn\s+học)?|cấu trúc\s+chương\s+trình)\s*:?$",
    re.IGNORECASE,
)
LECTURE_LIST_RE = re.compile(r"\b(lecture|chương|chapter|part|phần)\s*[1-9]\b", re.IGNORECASE)

VISUAL_CUE_RE = re.compile(
    r"\b(example|ví dụ|figure|fig\.|diagram|sơ đồ|hình|minh họa|graph|tree|cây|đồ thị)\b",
    re.IGNORECASE,
)

MATH_CHARS_RE = re.compile(r"[∑∫√≈≠≤≥∞∂∇∆∈∉⊂⊃∪∩∀∃±×÷→←↔⇒⇔αβγδεθλμπσωΦΨΩ^_]")
BROKEN_FONT_RE = re.compile(r"\ufffd|\(cid:\d+\)")
EQUATION_RE = re.compile(r"(?<![a-zA-Z])[a-zA-Z]\s*=\s*[^=\s]")


@dataclass
class PageInfo:
    number: int
    raw_text: str
    text: str
    char_count: int
    num_images: int
    num_drawings: int
    page_type: PageType
    selected: bool


def _norm(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


def _is_skip_slide(number: int, text: str, num_images: int, num_drawings: int) -> bool:
    clean = text.strip()
    lower = clean.lower()

    if not clean and num_images == 0 and num_drawings == 0:
        return True

    # Quét 6 dòng đầu để tránh bị text sidebar đẩy chữ "Contents" xuống dưới
    top_lines = [ln.strip() for ln in clean.splitlines()[:6] if ln.strip()]
    if len(clean) < 1200 and any(TOC_HEADER_RE.match(ln) for ln in top_lines):
        return True

    # Slide liệt kê từ 3 Lecture/Chương trở lên chắc chắn là trang đề cương môn học
    if len(clean) < 1200 and len(LECTURE_LIST_RE.findall(clean)) >= 3:
        return True

    if len(clean) < 250 and any(kw in lower for kw in SKIP_KEYWORDS):
        return True

    if number == 1 and len(clean) < 120 and not MATH_CHARS_RE.search(clean):
        return True

    return False


def _has_heavy_formula(raw_text: str, clean_text: str) -> bool:
    if len(BROKEN_FONT_RE.findall(raw_text)) >= 2:
        return True
    math_hits = len(MATH_CHARS_RE.findall(clean_text))
    eq_hits = len(EQUATION_RE.findall(clean_text))
    return math_hits >= 3 or (math_hits + eq_hits >= 4 and len(clean_text) < 450)


def _has_embedded_diagram(clean_text: str, num_images: int, num_drawings: int) -> bool:
    """Nhận diện trang vừa có chữ giải thích vừa có sơ đồ/cây/đồ thị đi kèm."""
    if num_images >= 1:
        return True
    if num_drawings >= 8:
        return True
    if num_drawings >= 4 and VISUAL_CUE_RE.search(clean_text):
        return True
    return False


def classify_page(
    number: int,
    raw_text: str,
    clean_text: str,
    num_images: int,
    num_drawings: int,
) -> PageType:
    """Phân loại 1 trang slide bằng luật thuần túy, không tốn token LLM."""
    char_count = len(clean_text.strip())

    if _is_skip_slide(number, clean_text, num_images, num_drawings):
        return "skip"

    if _has_heavy_formula(raw_text, clean_text):
        return "formula"

    # Ít chữ nhưng có ảnh nhúng và không có nét vẽ vector -> trang scan
    if char_count < 30 and num_images >= 1 and num_drawings == 0:
        return "scan"

    # Bắt sơ đồ/biểu đồ kể cả khi slide có kèm chữ định nghĩa (>= 100 ký tự)
    if _has_embedded_diagram(clean_text, num_images, num_drawings):
        return "diagram"

    if char_count >= 100:
        return "text"

    if char_count < 45:
        return "skip"

    return "text"


def _find_repeated_image_xrefs(doc: pymupdf.Document) -> set[int]:
    """Tìm các ảnh (logo trường, watermark template) lặp lại trên >40% số trang."""
    if len(doc) < 4:
        return set()
    xref_counts: Counter[int] = Counter()
    for page in doc:
        page_xrefs = {img[0] for img in page.get_images(full=True)}
        xref_counts.update(page_xrefs)
    return {xref for xref, count in xref_counts.items() if count > len(doc) * 0.4}


def _count_meaningful_images(page: pymupdf.Page, ignored_xrefs: set[int]) -> int:
    """Đếm ảnh nội dung thực sự trên trang, bỏ qua logo lặp lại và icon nhỏ (< 80x80 px)."""
    count = 0
    for img in page.get_images(full=True):
        xref, width, height = img[0], img[2], img[3]
        if xref in ignored_xrefs:
            continue
        if width >= 80 and height >= 80:
            count += 1
    return count


def _extract_page_markdown(page: pymupdf.Page, repeated: set[str]) -> str:
    """Chuyển trang slide thuần chữ sang Markdown gọn nhẹ, giữ cấu trúc tiêu đề & bullet."""
    page_dict = page.get_text("dict")
    blocks = [b for b in page_dict.get("blocks", []) if b.get("type") == 0]
    blocks.sort(key=lambda b: (round(b["bbox"][1] / 12), b["bbox"][0]))

    sizes = [
        round(span["size"], 1)
        for b in blocks
        for line in b.get("lines", [])
        for span in line.get("spans", [])
        if span.get("text", "").strip()
    ]
    body_size = Counter(sizes).most_common(1)[0][0] if sizes else 12.0

    md_blocks: list[str] = []
    for b in blocks:
        lines_out: list[str] = []
        max_size = 0.0
        for line in b.get("lines", []):
            txt = "".join(s.get("text", "") for s in line.get("spans", [])).strip()
            if not txt or _norm(txt) in repeated or re.fullmatch(r"\s*\d{1,3}\s*", txt):
                continue
            line_size = max((s.get("size", 0) for s in line.get("spans", [])), default=0)
            max_size = max(max_size, line_size)
            txt = re.sub(r"^[•▪▸►◦‣]\s*", "- ", txt)
            lines_out.append(txt)

        if not lines_out:
            continue
        joined = " ".join(lines_out) if len(lines_out) == 1 else "\n".join(lines_out)
        if max_size >= body_size * 1.35 and len(joined) < 120:
            md_blocks.append(f"## {joined}")
        elif max_size >= body_size * 1.15 and len(joined) < 120:
            md_blocks.append(f"### {joined}")
        else:
            md_blocks.append(joined)

    return "\n\n".join(md_blocks)


def analyze_pdf(pdf_bytes: bytes) -> list[PageInfo]:
    """Đọc toàn bộ PDF, lọc header/footer/logo lặp, phân loại từng trang và convert Markdown cho trang chữ."""
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        ignored_xrefs = _find_repeated_image_xrefs(doc)
        raw_pages: list[tuple[int, str, int, int]] = []
        for number, page in enumerate(doc, start=1):
            blocks = [b for b in page.get_text("blocks") if b[6] == 0]
            blocks.sort(key=lambda b: (round(b[1] / 12), b[0]))
            text = "\n".join(b[4].strip() for b in blocks if b[4].strip())
            num_images = _count_meaningful_images(page, ignored_xrefs)
            num_drawings = len(page.get_drawings())
            raw_pages.append((number, text, num_images, num_drawings))

        repeated: set[str] = set()
        if len(raw_pages) >= 4:
            counts: Counter[str] = Counter()
            for _, text, _, _ in raw_pages:
                counts.update({_norm(line) for line in text.splitlines() if line.strip()})
            repeated = {k for k, c in counts.items() if c > len(raw_pages) * 0.5}

        results: list[PageInfo] = []
        for number, raw_text, num_images, num_drawings in raw_pages:
            if repeated:
                kept = [
                    line
                    for line in raw_text.splitlines()
                    if line.strip()
                    and _norm(line) not in repeated
                    and not re.fullmatch(r"\s*\d{1,3}\s*", line)
                ]
                clean_text = "\n".join(kept)
            else:
                clean_text = raw_text

            ptype = classify_page(number, raw_text, clean_text, num_images, num_drawings)
            if ptype == "text":
                md_text = _extract_page_markdown(doc[number - 1], repeated)
                if md_text.strip():
                    clean_text = md_text

            results.append(
                PageInfo(
                    number=number,
                    raw_text=raw_text,
                    text=clean_text,
                    char_count=len(clean_text.strip()),
                    num_images=num_images,
                    num_drawings=num_drawings,
                    page_type=ptype,
                    selected=(ptype != "skip"),
                )
            )
    return results


def render_page_png(pdf_bytes: bytes, page_number: int, dpi: int = 150) -> bytes:
    """Render 1 trang PDF (1-indexed) thành bytes ảnh PNG."""
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        if page_number < 1 or page_number > len(doc):
            raise ValueError(f"Số trang không hợp lệ: {page_number}")
        page = doc[page_number - 1]
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        return pix.tobytes("png")