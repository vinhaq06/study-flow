import pytest

from ai.llm import LLMError, _kind, generate_cards_from_image, parse_cards


def test_parse_cards_handles_markdown_fences_and_dedups():
    raw = """```json
    [
      {"front": "Khái niệm X?", "back": "Định nghĩa X"},
      {"front": "khái niệm x?", "back": "Bị trùng"},
      {"front": "Công thức Y?", "back": ["Bước 1", "Bước 2"]}
    ]
    ```"""
    cards = parse_cards(raw)
    assert len(cards) == 2
    assert cards[1]["back"] == "- Bước 1\n- Bước 2"


def test_error_classification():
    assert _kind("429 RESOURCE_EXHAUSTED") == "quota"
    assert _kind("503 UNAVAILABLE") == "busy"
    assert _kind("404 NOT_FOUND") == "model"
    assert _kind("401 UNAUTHENTICATED") == "auth"


def test_generate_cards_from_image_calls_model(monkeypatch):
    captured = {}

    def fake_call_model(contents, config):
        captured["contents"] = contents
        return '[{"front": "Sơ đồ gồm mấy khối?", "back": "Gồm 3 khối chính (tr. 4)"}]'

    monkeypatch.setattr("ai.llm.call_model", fake_call_model)
    cards = generate_cards_from_image(b"\x89PNGfake", page_num=4, page_type="diagram")
    assert len(cards) == 1
    assert "3 khối" in cards[0]["back"]
    assert len(captured["contents"]) == 2


def test_generate_cards_from_image_raises_on_bad_json(monkeypatch):
    monkeypatch.setattr("ai.llm.call_model", lambda c, cfg: "không phải json")
    with pytest.raises(LLMError):
        generate_cards_from_image(b"\x89PNGfake", page_num=2, page_type="scan")