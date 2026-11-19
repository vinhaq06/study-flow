import re
from collections import Counter
from dataclasses import dataclass

import pymupdf  # PyMuPDF

MIN_CHARS = 20 


@dataclass
class PageText:
    number: int
    text: str

    @property
    def is_empty(self) -> bool:
        return len(self.text.strip()) < MIN_CHARS


@dataclass
class Group:
    start: int
    end: int
    text: str

    @property
    def label(self) -> str:
        pages = f"Trang {self.start}" if self.start == self.end else f"Trang {self.start}-{self.end}"
        return f"{pages} ({len(self.text)} ký tự)"


def extract_pages(pdf_bytes: bytes) -> list[PageText]:
    """Trích text từng trang, sắp theo thứ tự đọc (trên xuống dưới, trái sang phải)."""
    pages: list[PageText] = []
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        for number, page in enumerate(doc, start=1):
            blocks = [b for b in page.get_text("blocks") if b[6] == 0]
            blocks.sort(key=lambda b: (round(b[1] / 12), b[0]))
            text = "\n".join(b[4].strip() for b in blocks if b[4].strip())
            pages.append(PageText(number, text))
    return pages


def _norm(line: str) -> str:
    """Normalize"""
    return re.sub(r"\d+", "#", line.strip().lower())


def strip_repeated_lines(
    pages: list[PageText], threshold: float = 0.5, min_pages: int = 4
) -> list[PageText]:
    if len(pages) < min_pages:
        return pages
    counts: Counter[str] = Counter()
    for p in pages:
        counts.update({_norm(l) for l in p.text.splitlines() if l.strip()})
    repeated = {k for k, c in counts.items() if c > len(pages) * threshold}

    cleaned = []
    for p in pages:
        kept = [
            l for l in p.text.splitlines()
            if l.strip()
            and _norm(l) not in repeated
            and not re.fullmatch(r"\s*\d{1,3}\s*", l)
        ]
        cleaned.append(PageText(p.number, "\n".join(kept)))
    return cleaned


def group_pages(pages: list[PageText], size: int = 4, max_chars: int = 6000) -> list[Group]:
    groups: list[Group] = []
    current: list[PageText] = []

    def flush() -> None:
        if current:
            text = "\n\n".join(f"[Trang {p.number}]\n{p.text}" for p in current)
            groups.append(Group(current[0].number, current[-1].number, text))
            current.clear()

    chars = 0
    for p in pages:
        if p.is_empty:
            continue
        if current and (len(current) >= size or chars + len(p.text) > max_chars):
            flush()
            chars = 0
        current.append(p)
        chars += len(p.text)
    flush()
    return groups

def pages_to_text(pages: list[PageText], start: int, end: int) -> str:
    """Ghép text các trang từ start đến end (gồm cả hai đầu), bỏ trang rỗng."""
    chosen = [p for p in pages if start <= p.number <= end and not p.is_empty]
    return "\n\n".join(f"[Trang {p.number}]\n{p.text}" for p in chosen)