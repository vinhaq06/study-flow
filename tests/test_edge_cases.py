import pytest
from fastapi.testclient import TestClient

import api.tutor
import server
from ai.llm import LLMError, parse_cards
from core import db


@pytest.fixture
def edge_client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "edge_test.db")
    monkeypatch.setattr("api.backup.DB_PATH", tmp_path / "edge_test.db")
    db.init_db()
    with TestClient(server.app) as c:
        reg = c.post("/api/auth/register", json={"username": "edgetester", "password": "Password123!"})
        headers = {"Authorization": f"Bearer {reg.json()['token']}"}
        yield c, headers


def test_reject_non_pdf_extension(edge_client):
    client, headers = edge_client
    res = client.post(
        "/api/pdf/analyze",
        files={"file": ("notes.txt", b"plain text content", "text/plain")},
        headers=headers,
    )
    assert res.status_code == 400


def test_reject_empty_or_corrupted_pdf(edge_client):
    client, headers = edge_client

    # File PDF 0 byte
    empty_res = client.post(
        "/api/pdf/analyze",
        files={"file": ("empty.pdf", b"", "application/pdf")},
        headers=headers,
    )
    assert empty_res.status_code == 400

    # File giả mạo đuôi .pdf nhưng nội dung rác
    corrupt_res = client.post(
        "/api/pdf/analyze",
        files={"file": ("corrupt.pdf", b"%PDF-1.4 broken binary garbage", "application/pdf")},
        headers=headers,
    )
    assert corrupt_res.status_code == 400


def test_malformed_llm_json_returns_empty_safely():
    assert parse_cards("Đây là văn bản thường từ AI, không phải JSON array") == []
    assert parse_cards('{"not_a_list": true}') == []
    assert parse_cards('[{"front": "Thiếu mặt sau"}]') == []


def test_tutor_chat_handles_llm_error_gracefully(edge_client, monkeypatch):
    client, headers = edge_client

    def mock_broken_chat(messages, context=None):
        raise LLMError("Gemini API timeout / invalid response")

    monkeypatch.setattr(api.tutor, "chat", mock_broken_chat)
    res = client.post(
        "/api/tutor/chat",
        json={"messages": [{"role": "user", "content": "Hello"}]},
        headers=headers,
    )
    assert res.status_code == 400
    assert "Gemini API timeout" in res.json()["detail"]