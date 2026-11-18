import json
from datetime import date
from pathlib import Path

QUOTES_PATH = Path(__file__).resolve().parent.parent / "data" / "quotes.json"
FALLBACK = {"text": "Mỗi ngày một chút, rồi sẽ tới.", "author": None, "lang": "vi"}


def load_quotes(path: Path = QUOTES_PATH) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    return [q for q in data if isinstance(q, dict) and str(q.get("text", "")).strip()]


def quote_of_the_day(day: date | None = None, quotes: list[dict] | None = None) -> dict:
    day = day or date.today()
    quotes = load_quotes() if quotes is None else quotes
    if not quotes:
        return FALLBACK
    return quotes[day.toordinal() % len(quotes)]