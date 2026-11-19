import pymupdf

from ai.pdf_reader import PageText, extract_pages, group_pages, strip_repeated_lines, pages_to_text


WORDS = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot"]


def make_pages(n: int) -> list[PageText]:
    return [
        PageText(i, f"Truong DH ABC\nSlide {i}\nNoi dung rieng {WORDS[i - 1]} cua trang nay")
        for i in range(1, n + 1)
    ]


def test_strip_header_and_footer():
    cleaned = strip_repeated_lines(make_pages(6))
    for p in cleaned:
        assert "Truong DH ABC" not in p.text
        assert "Slide" not in p.text
        assert "Noi dung rieng" in p.text


def test_short_documents_are_left_alone():
    pages = make_pages(2)
    assert strip_repeated_lines(pages) == pages


def test_group_skips_empty_pages_and_respects_size():
    pages = make_pages(5)
    pages[1] = PageText(2, "")
    groups = group_pages(pages, size=2)
    assert [(g.start, g.end) for g in groups] == [(1, 3), (4, 5)]


def test_group_respects_max_chars():
    pages = [PageText(i, "x" * 100) for i in range(1, 5)]
    groups = group_pages(pages, size=10, max_chars=250)
    assert [(g.start, g.end) for g in groups] == [(1, 2), (3, 4)]


def test_extract_pages_reads_real_pdf():
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Hello world, this is the first page")
    doc.new_page()  # trang trống
    pages = extract_pages(doc.tobytes())
    assert len(pages) == 2
    assert "first page" in pages[0].text
    assert pages[1].is_empty

def test_pages_to_text_selects_range_and_skips_empty():
    pages = [PageText(1, "a" * 30), PageText(2, ""), PageText(3, "c" * 30), PageText(4, "d" * 30)]
    text = pages_to_text(pages, 1, 3)
    assert "[Trang 1]" in text and "[Trang 3]" in text
    assert "[Trang 2]" not in text and "[Trang 4]" not in text