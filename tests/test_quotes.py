from datetime import date
from pathlib import Path

from core.quotes import FALLBACK, load_quotes, quote_of_the_day

QUOTES = [{"text": "A"}, {"text": "B"}, {"text": "C"}]


def test_same_day_same_quote():
    d = date(2026, 11, 18)
    assert quote_of_the_day(d, QUOTES) == quote_of_the_day(d, QUOTES)


def test_next_day_changes_quote():
    d1, d2 = date(2026, 11, 18), date(2026, 11, 19)
    assert quote_of_the_day(d1, QUOTES) != quote_of_the_day(d2, QUOTES)


def test_cycles_through_all_quotes():
    seen = {quote_of_the_day(date(2026, 11, 18 + i), QUOTES)["text"] for i in range(3)}
    assert seen == {"A", "B", "C"}


def test_empty_list_returns_fallback():
    assert quote_of_the_day(date(2026, 11, 18), []) == FALLBACK


def test_missing_file_returns_empty():
    assert load_quotes(Path("khong_co_file_nay.json")) == []


def test_real_quotes_file_is_valid():
    quotes = load_quotes()
    assert len(quotes) > 0
    assert all(q["text"].strip() for q in quotes)