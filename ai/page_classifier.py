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

    # Trang trắng hoàn toàn (không chữ, không ảnh, không vector)
    if not clean and num_images == 0 and num_drawings == 0:
        return True

    # Chứa từ khóa slide mở đầu / kết thúc và nội dung ngắn
    if len(clean) < 250 and any(kw in lower for kw in SKIP_KEYWORDS):
        return True

    # Trang 1 thường là trang bìa nếu ít chữ và không chứa công thức
    if number == 1 and len(clean) < 120 and not MATH_CHARS_RE.search(clean):
        return True

    return False


def _has_heavy_formula(raw_text: str, clean_text: str) -> bool:
    if len(BROKEN_FONT_RE.findall(raw_text)) >= 2:
        return True
    math_hits = len(MATH_CHARS_RE.findall(clean_text))
    eq_hits = len(EQUATION_RE.findall(clean_text))
    return math_hits >= 3 or (math_hits + eq_hits >= 4 and len(clean_text) < 450)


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

    if char_count >= 100:
        return "text"

    # Ít chữ nhưng có ảnh nhúng và hầu như không có nét vẽ vector -> trang scan
    if char_count < 30 and num_images >= 1 and num_drawings == 0:
        return "scan"

    # Ít chữ nhưng có hình minh họa hoặc nhiều nét vẽ sơ đồ/biểu đồ
    if num_images >= 1 or num_drawings >= 5:
        return "diagram"

    # Ít chữ nhưng không có hình/công thức (slide tiêu đề chuyển mục)
    if char_count < 45:
        return "skip"

    return "text"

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
    """Đọc toàn bộ PDF, lọc header/footer lặp, phân loại từng trang và convert Markdown cho trang chữ."""
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        raw_pages: list[tuple[int, str, int, int]] = []
        for number, page in enumerate(doc, start=1):
            blocks = [b for b in page.get_text("blocks") if b[6] == 0]
            blocks.sort(key=lambda b: (round(b[1] / 12), b[0]))
            text = "\n".join(b[4].strip() for b in blocks if b[4].strip())
            num_images = len(page.get_images(full=False))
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