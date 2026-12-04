import os
import threading
import time
from collections import defaultdict, deque

from fastapi import Header, HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from core.db import check_and_increment_user_ai_quota, get_user_by_id

_DEV_SECRET_FALLBACK = "studyflow-dev-secret-change-on-render"
SECRET_KEY = os.getenv("SECRET_KEY", _DEV_SECRET_FALLBACK).strip() or _DEV_SECRET_FALLBACK
IS_PRODUCTION = bool(os.getenv("RENDER")) or os.getenv("ENV", "").strip().lower() == "production"
if IS_PRODUCTION and SECRET_KEY == _DEV_SECRET_FALLBACK:
    raise RuntimeError("SECRET_KEY environment variable must be explicitly configured in production.")

DAILY_AI_LIMIT = int(os.getenv("DAILY_AI_LIMIT", "30"))
MAX_PDF_BYTES = int(os.getenv("MAX_PDF_BYTES", str(20 * 1024 * 1024)))  # 20 MB
PDF_TTL_SECONDS = int(os.getenv("PDF_TTL_SECONDS", "3600"))  # 1 giờ
MAX_PDFS_PER_USER = int(os.getenv("MAX_PDFS_PER_USER", "5"))

_serializer = URLSafeTimedSerializer(SECRET_KEY)

# Shared in-memory states (single source of truth cho toàn bộ routers)
PDF_STORE: dict[str, dict] = {}
PDF_STORE_LOCK = threading.Lock()

AUTH_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)
AUTH_ATTEMPTS_LOCK = threading.Lock()


def make_token(user: dict) -> str:
    return _serializer.dumps({"id": user["id"], "username": user["username"]})


def decode_user_token(token: str) -> dict:
    try:
        data = _serializer.loads(token, max_age=60 * 60 * 24 * 30)  # Hạn 30 ngày
    except (BadSignature, SignatureExpired) as err:
        raise HTTPException(401, "Phiên đăng nhập hết hạn, vui lòng đăng nhập lại.") from err
    user = get_user_by_id(data["id"])
    if not user:
        raise HTTPException(401, "Tài khoản không tồn tại.")
    return user


def get_current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Vui lòng đăng nhập để tiếp tục.")
    token = authorization.split(" ", 1)[1].strip()
    return decode_user_token(token)


def get_current_user_flexible(
    authorization: str | None = Header(default=None),
    token: str | None = None,
) -> dict:
    """Hỗ trợ cả Bearer header lẫn query ?token= (dùng cho thẻ <img> preview trang PDF)."""
    raw_token: str | None = None
    if authorization and authorization.startswith("Bearer "):
        raw_token = authorization.split(" ", 1)[1].strip()
    elif token:
        raw_token = token.strip()

    if not raw_token:
        raise HTTPException(401, "Vui lòng đăng nhập để xem trang tài liệu.")
    return decode_user_token(raw_token)


def check_auth_rate_limit(request: Request, limit: int = 15, window_sec: int = 60) -> None:
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    with AUTH_ATTEMPTS_LOCK:
        bucket = AUTH_ATTEMPTS[ip]
        while bucket and now - bucket[0] > window_sec:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(429, "Quá nhiều yêu cầu đăng nhập/đăng ký. Vui lòng thử lại sau 1 phút.")
        bucket.append(now)


def enforce_ai_quota(user: dict) -> None:
    allowed, used = check_and_increment_user_ai_quota(user["id"], daily_limit=DAILY_AI_LIMIT)
    if not allowed:
        raise HTTPException(
            429,
            f"Bạn đã dùng hết {DAILY_AI_LIMIT} lượt AI miễn phí hôm nay ({used}/{DAILY_AI_LIMIT}). Quay lại vào ngày mai nhé!",
        )


def cleanup_pdf_store_unlocked(user_id: int | None = None) -> None:
    """Dọn dẹp phiên PDF quá hạn TTL và giới hạn số phiên tối đa mỗi user (gọi bên trong PDF_STORE_LOCK)."""
    now = time.time()
    expired = [
        pid
        for pid, item in PDF_STORE.items()
        if now - item.get("created_at", 0.0) > PDF_TTL_SECONDS
    ]
    for pid in expired:
        PDF_STORE.pop(pid, None)

    if user_id is not None:
        user_entries = sorted(
            [(pid, item) for pid, item in PDF_STORE.items() if item.get("user_id") == user_id],
            key=lambda kv: kv[1].get("created_at", 0.0),
        )
        while len(user_entries) >= MAX_PDFS_PER_USER:
            oldest_pid, _ = user_entries.pop(0)
            PDF_STORE.pop(oldest_pid, None)


def get_owned_pdf(pdf_id: str, user_id: int, expired_msg: str | None = None) -> dict:
    """Lấy phiên PDF sau khi kiểm tra TTL và quyền sở hữu của user hiện tại (thread-safe)."""
    with PDF_STORE_LOCK:
        cleanup_pdf_store_unlocked()
        entry = PDF_STORE.get(pdf_id)
    if not entry:
        raise HTTPException(404, expired_msg or "Phiên PDF đã hết hạn, vui lòng upload lại file.")
    if entry.get("user_id") != user_id:
        raise HTTPException(403, "Bạn không có quyền truy cập tài liệu PDF này.")
    return entry