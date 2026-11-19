from ai.llm import parse_cards


def test_parse_plain_json():
    raw = '[{"front": "Q1", "back": "A1"}, {"front": "Q2", "back": "A2"}]'
    assert parse_cards(raw) == [{"front": "Q1", "back": "A1"}, {"front": "Q2", "back": "A2"}]


def test_parse_strips_code_fences():
    raw = '```json\n[{"front": "Q", "back": "A"}]\n```'
    assert parse_cards(raw) == [{"front": "Q", "back": "A"}]


def test_parse_accepts_cards_key():
    assert parse_cards('{"cards": [{"front": "Q", "back": "A"}]}') == [{"front": "Q", "back": "A"}]


def test_parse_drops_invalid_and_duplicate_items():
    raw = '[{"front": "Q", "back": "A"}, {"front": "q", "back": "B"}, {"front": "", "back": "C"}, "rác"]'
    assert parse_cards(raw) == [{"front": "Q", "back": "A"}]


def test_parse_garbage_returns_empty():
    assert parse_cards("không phải json") == []