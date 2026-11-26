import json
import os
import re
import time
from pathlib import Path
from dotenv import load_dotenv
from ai.prompts import SYSTEM_PROMPT, build_image_prompt, build_user_prompt

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DEFAULT_MODEL = "gemini-3.8-flash"
FALLBACK_MODEL = "gemini-3.5-flash-lite"
MAX_INPUT_CHARS = 12000
RETRY_DELAYS = (2, 5)  # giây chờ giữa các lần thử lại khi model quá tải


class LLMError(Exception):
    """Lỗi có thông điệp thân thiện để hiện thẳng cho người dùng."""


def _kind(msg: str) -> str:
    """Phân loại lỗi từ thông báo của Google."""
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
        return "quota"
    if "503" in msg or "UNAVAILABLE" in msg or "DEADLINE_EXCEEDED" in msg:
        return "busy"
    if "404" in msg or "NOT_FOUND" in msg:
        return "model"
    if any(s in msg for s in ("API key", "401", "403", "UNAUTHENTICATED", "PERMISSION_DENIED")):
        return "auth"
    return "other"


def _collect(node, out: list) -> None:
    """Duyệt đệ quy, gom mọi object có cả 'front' và 'back', bất kể JSON lồng sâu cỡ nào."""
    if isinstance(node, dict):
        if "front" in node and "back" in node:
            out.append(node)
            return
        for value in node.values():
            _collect(value, out)
    elif isinstance(node, list):
        for value in node:
            _collect(value, out)


def _text(value) -> str:
    if isinstance(value, list):
        return "\n".join(f"- {str(v).strip()}" for v in value if str(v).strip())
    return "" if value is None else str(value).strip()


def parse_cards(raw: str) -> list[dict]:
    """Đọc JSON model trả về, lọc thẻ hợp lệ và bỏ thẻ trùng mặt trước."""
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []

    found: list[dict] = []
    _collect(data, found)
    cards, seen = [], set()
    for item in found:
        front, back = _text(item.get("front")), _text(item.get("back"))
        if front and back and front.lower() not in seen:
            seen.add(front.lower())
            cards.append({"front": front, "back": back})
    return cards


def _record_usage(model: str) -> None:
    """Đếm số lần gọi thành công. Lỗi ghi DB không được làm hỏng lời gọi."""
    try:
        from core.db import record_usage
        record_usage(model)
    except Exception:
        pass


def call_model(contents, config) -> str:
    """Gọi Gemini, trả về text. Quá tải thì thử lại, rồi chuyển sang model dự phòng.
    Đây là chỗ DUY NHẤT trong project gọi LLM."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise LLMError("Chưa có GEMINI_API_KEY trong file .env.")

    primary = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
    fallback = os.getenv("GEMINI_FALLBACK_MODEL", FALLBACK_MODEL).strip()
    models = [primary] + ([fallback] if fallback and fallback != primary else [])

    from google import genai

    client = genai.Client(api_key=api_key)
    last_kind, last_msg = "other", ""

    for model in models:
        for attempt in range(len(RETRY_DELAYS) + 1):
            try:
                response = client.models.generate_content(
                    model=model, contents=contents, config=config
                )
                text = response.text or ""
            except Exception as err:
                last_msg = str(err)
                last_kind = _kind(last_msg)
                if last_kind == "busy" and attempt < len(RETRY_DELAYS):
                    time.sleep(RETRY_DELAYS[attempt])
                    continue
                if last_kind in ("busy", "quota", "model"):
                    break  # thử model dự phòng
                if last_kind == "auth":
                    raise LLMError(
                        f"Gemini từ chối yêu cầu. Chi tiết từ Google: {last_msg[:300]}"
                    ) from err
                raise LLMError(f"Lỗi khi gọi Gemini: {last_msg[:300]}") from err

            _record_usage(model)
            return text

    if last_kind == "busy":
        raise LLMError(
            "Gemini đang quá tải (đã thử lại và thử cả model dự phòng). Đợi vài phút rồi thử lại."
        )
    if last_kind == "quota":
        raise LLMError(
            "Hết quota miễn phí (tạm thời) ở cả hai model. Đợi một lúc hoặc sang ngày mai."
        )
    raise LLMError(
        f"Không tìm thấy model “{primary}” hoặc model dự phòng. Kiểm tra lại GEMINI_MODEL trong .env."
    )


def generate_cards(text: str, max_cards: int = 8) -> list[dict]:
    """Gửi đoạn text cho Gemini, trả về [{'front': ..., 'back': ...}, ...]."""
    from google.genai import types

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        response_mime_type="application/json",
        temperature=0.3,
    )
    raw = call_model(build_user_prompt(text[:MAX_INPUT_CHARS], max_cards), config)
    cards = parse_cards(raw)
    if not cards:
        raise LLMError(
            "Model trả về kết quả không đọc được hoặc không tạo được thẻ. "
            f"Phần đầu phản hồi: {raw[:200]!r}"
        )
    return cards[:max_cards]


def generate_cards_from_image(
    image_bytes: bytes,
    page_num: int,
    page_type: str = "diagram",
    max_cards: int = 5,
) -> list[dict]:
    """Gửi ảnh trang slide (PNG) cho Gemini, trả về [{'front': ..., 'back': ...}, ...]."""
    from google.genai import types

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        response_mime_type="application/json",
        temperature=0.3,
    )
    contents = [
        types.Part.from_bytes(data=image_bytes, mime_type="image/png"),
        build_image_prompt(page_num, page_type, max_cards),
    ]
    raw = call_model(contents, config)
    cards = parse_cards(raw)
    if not cards:
        raise LLMError(
            f"Trang {page_num}: Model không tạo được thẻ từ ảnh. "
            f"Phần đầu phản hồi: {raw[:200]!r}"
        )
    return cards[:max_cards]