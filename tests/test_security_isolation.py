import pytest
from fastapi.testclient import TestClient

import server
from core import db


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "isolation_test.db")
    monkeypatch.setattr(server, "DB_PATH", tmp_path / "isolation_test.db")
    db.init_db()
    with TestClient(server.app) as c:
        yield c


def _register_and_headers(client: TestClient, username: str) -> dict[str, str]:
    res = client.post("/api/auth/register", json={"username": username, "password": "Password123!"})
    assert res.status_code == 200
    token = res.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_unauthenticated_access_is_blocked(client: TestClient):
    assert client.get("/api/decks").status_code == 401
    assert client.get("/api/dashboard").status_code == 401
    assert client.post("/api/tutor/chat", json={"messages": [{"role": "user", "content": "hi"}]}).status_code == 401


def test_user_cannot_access_or_modify_other_users_decks_and_cards(client: TestClient):
    headers_a = _register_and_headers(client, "alice")
    headers_b = _register_and_headers(client, "bob")

    # Alice tạo môn thi, bộ thẻ và flashcard riêng
    exam_res = client.post(
        "/api/exams",
        json={"name": "Giải tích 1", "exam_datetime": "2030-05-20T08:00"},
        headers=headers_a,
    )
    assert exam_res.status_code == 200
    alice_exam_id = exam_res.json()["id"]

    deck_res = client.post(
        "/api/decks",
        json={"name": "Bí kíp riêng của Alice", "exam_id": alice_exam_id},
        headers=headers_a,
    )
    assert deck_res.status_code == 200
    alice_deck_id = deck_res.json()["id"]

    card_res = client.post(
        "/api/cards",
        json={"deck_id": alice_deck_id, "front": "Định lý Lagrange", "back": "Nội dung bí mật"},
        headers=headers_a,
    )
    assert card_res.status_code == 200
    alice_card_id = card_res.json()["id"]

    # 1. Bob không nhìn thấy deck hay due cards của Alice
    bob_decks = client.get("/api/decks", headers=headers_b).json()
    assert all(d["id"] != alice_deck_id for d in bob_decks)

    bob_due = client.get("/api/cards/due", headers=headers_b).json()
    assert all(c["id"] != alice_card_id for c in bob_due)

    # 2. Bob không thể thêm thẻ lẻ hoặc bulk thẻ vào deck của Alice -> phải chặn 403
    add_forged = client.post(
        "/api/cards",
        json={"deck_id": alice_deck_id, "front": "Hack", "back": "Injected"},
        headers=headers_b,
    )
    assert add_forged.status_code == 403

    bulk_forged = client.post(
        "/api/cards/bulk",
        json={"deck_id": alice_deck_id, "cards": [{"front": "H1", "back": "B1"}]},
        headers=headers_b,
    )
    assert bulk_forged.status_code == 403

    # 3. Bob không thể xem danh sách thẻ hoặc review thẻ của Alice
    assert client.get(f"/api/decks/{alice_deck_id}/cards", headers=headers_b).json() == []
    assert client.post(f"/api/cards/{alice_card_id}/review", json={"rating": 4}, headers=headers_b).status_code == 404

    # 4. Bob gọi lệnh sửa/xóa deck, card, exam của Alice -> dữ liệu của Alice vẫn nguyên vẹn
    client.put(
        f"/api/decks/{alice_deck_id}",
        json={"name": "Bị Bob đổi tên", "exam_id": None},
        headers=headers_b,
    )
    client.delete(f"/api/cards/{alice_card_id}", headers=headers_b)
    client.delete(f"/api/decks/{alice_deck_id}", headers=headers_b)
    client.delete(f"/api/exams/{alice_exam_id}", headers=headers_b)

    alice_decks_after = client.get("/api/decks", headers=headers_a).json()
    assert len(alice_decks_after) == 1
    assert alice_decks_after[0]["name"] == "Bí kíp riêng của Alice"

    alice_cards_after = client.get(f"/api/decks/{alice_deck_id}/cards", headers=headers_a).json()
    assert len(alice_cards_after) == 1
    assert alice_cards_after[0]["front"] == "Định lý Lagrange"