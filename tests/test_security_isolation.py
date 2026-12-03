import io
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

import core.db as db
import server
from ai.llm import parse_cards


def _make_sample_pdf_bytes(text: str = "Thuật toán Dijkstra tìm đường đi ngắn nhất.") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _register_and_login(client: TestClient, username: str, password: str = "StrongPass123") -> dict:
    res = client.post("/api/auth/register", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


def test_multi_user_pdf_and_backup_isolation(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "isolation.db")
    monkeypatch.setattr(db, "IS_PG", False)
    server._PDF_STORE.clear()
    server._AUTH_ATTEMPTS.clear()
    db.init_db()

    client = TestClient(server.app)
    user_a = _register_and_login(client, "alice_student")
    user_b = _register_and_login(client, "bob_student")
    hdr_a = {"Authorization": f"Bearer {user_a['token']}"}
    hdr_b = {"Authorization": f"Bearer {user_b['token']}"}

    # 1. User A tạo deck & card -> User B không thấy và không thêm thẻ vào được
    deck_a = client.post("/api/decks", json={"name": "Giải tích 1"}, headers=hdr_a).json()["id"]
    client.post(
        "/api/cards",
        json={"deck_id": deck_a, "front": "Định nghĩa giới hạn?", "back": "Epsilon-Delta (tr. 1)"},
        headers=hdr_a,
    )
    assert client.get("/api/decks", headers=hdr_b).json() == []
    forbidden_card = client.post(
        "/api/cards",
        json={"deck_id": deck_a, "front": "Hack", "back": "Hack"},
        headers=hdr_b,
    )
    assert forbidden_card.status_code == 403

    # 2. User A upload PDF -> User B không thể xem ảnh trang, generate hay chat trên PDF của A
    pdf_bytes = _make_sample_pdf_bytes()
    up = client.post(
        "/api/pdf/analyze",
        files={"file": ("lecture.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        headers=hdr_a,
    )
    assert up.status_code == 200
    pdf_id = up.json()["pdf_id"]

    # Không có token -> 401
    assert client.get(f"/api/pdf/{pdf_id}/page/1/image").status_code == 401
    # User B dùng token của B -> 403
    assert client.get(f"/api/pdf/{pdf_id}/page/1/image", headers=hdr_b).status_code == 403
    # User A xem được bình thường -> 200
    assert client.get(f"/api/pdf/{pdf_id}/page/1/image", headers=hdr_a).status_code == 200

    gen_b = client.post(
        "/api/pdf/generate",
        json={"pdf_id": pdf_id, "pages": [{"number": 1, "page_type": "text", "selected": True}]},
        headers=hdr_b,
    )
    assert gen_b.status_code == 403

    chat_b = client.post(
        "/api/tutor/chat",
        json={"messages": [{"role": "user", "content": "Tóm tắt trang 1"}], "pdf_id": pdf_id},
        headers=hdr_b,
    )
    assert chat_b.status_code == 403

    # 3. Backup Export / Import cô lập hoàn toàn giữa User A và User B
    export_b = client.get("/api/backup/export", headers=hdr_b)
    assert export_b.status_code == 200
    assert "Định nghĩa giới hạn?" not in export_b.text

    csv_payload = "deck,front,back\nMạng máy tính,TCP là gì?,Giao thức hướng kết nối\n".encode()
    imp_b = client.post(
        "/api/backup/import",
        files={"file": ("backup.csv", io.BytesIO(csv_payload), "text/csv")},
        headers=hdr_b,
    )
    assert imp_b.status_code == 200
    # Xác minh dữ liệu import nằm đúng trong tài khoản B và không tràn sang A
    decks_b_names = [d["name"] for d in client.get("/api/decks", headers=hdr_b).json()]
    decks_a_names = [d["name"] for d in client.get("/api/decks", headers=hdr_a).json()]
    assert decks_b_names == ["Imported"]
    assert "Imported" not in decks_a_names


def test_pdf_size_limit_ttl_and_sm2_again_consistency(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "limits.db")
    monkeypatch.setattr(db, "IS_PG", False)
    monkeypatch.setattr(server, "MAX_PDF_BYTES", 1024)  # 1 KB cho test nhanh
    server._PDF_STORE.clear()
    server._AUTH_ATTEMPTS.clear()
    db.init_db()

    client = TestClient(server.app)
    u = _register_and_login(client, "charlie_student")
    hdr = {"Authorization": f"Bearer {u['token']}"}

    # 1. File vượt quá MAX_PDF_BYTES -> 413
    oversized = b"%PDF-1.4\n" + (b"0" * 2048)
    res_big = client.post(
        "/api/pdf/analyze",
        files={"file": ("big.pdf", io.BytesIO(oversized), "application/pdf")},
        headers=hdr,
    )
    assert res_big.status_code == 413

    # 2. Kiểm tra TTL tự giải phóng phiên PDF hết hạn
    server._PDF_STORE["expired_id"] = {
        "user_id": u["user"]["id"],
        "bytes": b"%PDF-1.4",
        "pages": [],
        "filename": "old.pdf",
        "created_at": time.time() - (server.PDF_TTL_SECONDS + 10),
    }
    assert client.get("/api/pdf/expired_id/page/1/image", headers=hdr).status_code == 404
    assert "expired_id" not in server._PDF_STORE

    # 3. Đồng bộ preview và kết quả thực tế của nút Again (rating=1)
    deck_id = client.post("/api/decks", json={"name": "SM2 Test"}, headers=hdr).json()["id"]
    card_id = client.post(
        "/api/cards",
        json={"deck_id": deck_id, "front": "Q", "back": "A"},
        headers=hdr,
    ).json()["id"]

    due_items = client.get("/api/cards/due", headers=hdr).json()
    preview_again_interval = due_items[0]["next_intervals"]["1"]

    rev_res = client.post(f"/api/cards/{card_id}/review", json={"rating": 1}, headers=hdr).json()
    assert preview_again_interval == rev_res["interval"] == 1


def test_quota_guard_blocks_gemini_and_invalid_json_handled(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "quota.db")
    monkeypatch.setattr(db, "IS_PG", False)
    monkeypatch.setattr(server, "DAILY_AI_LIMIT", 1)
    server._AUTH_ATTEMPTS.clear()
    db.init_db()

    client = TestClient(server.app)
    u = _register_and_login(client, "dave_student")
    hdr = {"Authorization": f"Bearer {u['token']}"}

    with patch("server.chat", return_value="Câu trả lời mẫu") as mock_chat:
        r1 = client.post(
            "/api/tutor/chat",
            json={"messages": [{"role": "user", "content": "Hello"}]},
            headers=hdr,
        )
        assert r1.status_code == 200
        assert mock_chat.call_count == 1

        # Lượt thứ 2 vượt quota -> 429 và KHÔNG được gọi sang Gemini
        r2 = client.post(
            "/api/tutor/chat",
            json={"messages": [{"role": "user", "content": "Hello again"}]},
            headers=hdr,
        )
        assert r2.status_code == 429
        assert mock_chat.call_count == 1

    # Parser xử lý an toàn khi LLM trả JSON lỗi định dạng
    assert parse_cards("Not a valid JSON response at all") == []

def test_concurrent_pdf_session_access_and_eviction(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "concurrent_pdf.db")
    monkeypatch.setattr(db, "IS_PG", False)
    monkeypatch.setattr(server, "MAX_PDFS_PER_USER", 3)
    with server._PDF_STORE_LOCK:
        server._PDF_STORE.clear()
    with server._AUTH_ATTEMPTS_LOCK:
        server._AUTH_ATTEMPTS.clear()
    db.init_db()

    client = TestClient(server.app)
    u = _register_and_login(client, "concurrent_user")
    hdr = {"Authorization": f"Bearer {u['token']}"}
    sample_pdf = _make_sample_pdf_bytes("Concurrent session test page")

    def upload_one(idx: int) -> str:
        res = client.post(
            "/api/pdf/analyze",
            files={"file": (f"doc_{idx}.pdf", io.BytesIO(sample_pdf), "application/pdf")},
            headers=hdr,
        )
        assert res.status_code == 200
        return res.json()["pdf_id"]

    # Upload 6 file đồng thời -> chỉ giữ tối đa MAX_PDFS_PER_USER (3) session
    with ThreadPoolExecutor(max_workers=6) as pool:
        pdf_ids = list(pool.map(upload_one, range(6)))

    with server._PDF_STORE_LOCK:
        active_ids = [
            pid for pid, item in server._PDF_STORE.items() if item["user_id"] == u["user"]["id"]
        ]
    assert len(active_ids) == 3

    # Đọc ảnh trang đồng thời trên session đang active -> không race condition
    target_id = active_ids[-1]
    assert target_id in pdf_ids

    def fetch_page(_: int) -> int:
        return client.get(f"/api/pdf/{target_id}/page/1/image", headers=hdr).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(fetch_page, range(8)))
    assert all(code == 200 for code in statuses)


def test_auth_rate_limiter_enforces_limit_under_concurrency(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "ratelimit.db")
    monkeypatch.setattr(db, "IS_PG", False)
    with server._AUTH_ATTEMPTS_LOCK:
        server._AUTH_ATTEMPTS.clear()
    db.init_db()

    client = TestClient(server.app)

    def attempt_login(_: int) -> int:
        res = client.post(
            "/api/auth/login",
            json={"username": "nonexistent_user", "password": "WrongPassword123"},
        )
        return res.status_code

    # Bắn 20 request login đồng thời (vượt ngưỡng 15 req/phút) -> đúng 15 lượt 401 và 5 lượt bị chặn 429
    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(attempt_login, range(20)))

    assert codes.count(401) == 15
    assert codes.count(429) == 5