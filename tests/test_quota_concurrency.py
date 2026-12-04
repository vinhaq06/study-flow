from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

import server
from core import db


@pytest.fixture
def quota_client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "quota_test.db")
    monkeypatch.setattr("api.backup.DB_PATH", tmp_path / "quota_test.db")
    monkeypatch.setattr("api.dependencies.DAILY_AI_LIMIT", 3)
    # Mock hàm chat để không gọi Gemini API thật khi test concurrency
    monkeypatch.setattr("api.tutor.chat", lambda messages, context=None: "Mock AI reply")
    db.init_db()
    with TestClient(server.app) as c:
        yield c


def test_concurrent_ai_requests_strictly_enforce_daily_quota(quota_client: TestClient):
    reg = quota_client.post("/api/auth/register", json={"username": "spammer", "password": "Password123!"})
    headers = {"Authorization": f"Bearer {reg.json()['token']}"}
    payload = {"messages": [{"role": "user", "content": "Giải thích SM-2"}]}

    def send_chat_request(_: int) -> int:
        res = quota_client.post("/api/tutor/chat", json=payload, headers=headers)
        return res.status_code

    # Bắn đồng thời 8 request khi DAILY_AI_LIMIT = 3
    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(send_chat_request, range(8)))

    assert statuses.count(200) == 3
    assert statuses.count(429) == 5