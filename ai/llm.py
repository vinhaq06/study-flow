import json
import os
import re
from pathlib import Path
import time
from dotenv import load_dotenv

from ai.prompts import SYSTEM_PROMPT, build_user_prompt

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DEFAULT_MODEL = "gemini-3.8-flash"
MAX_INPUT_CHARS = 12000

FALLBACK_MODEL = "gemini-3.5-flash-lite"
RETRY_DELAYS = (2, 5)  # giây chờ giữa các lần thử lại khi model quá tải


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


class LLMError(Exception):
    """Lỗi có thông điệp thân thiện để hiện thẳng cho người dùng."""


def parse_cards(raw: str) -> list[dict]:
    """Đọc JSON model trả về, lọc thẻ hợp lệ và bỏ thẻ trùng mặt trước."""
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if isinstance(data, dict):
        data = data.get("cards", [])
    if not isinstance(data, list):
        return []

    cards, seen = [], set()
    for item in data:
        if not isinstance(item, dict):
            continue
        front = str(item.get("front", "")).strip()
        back = str(item.get("back", "")).strip()
        if front and back and front.lower() not in seen:
            seen.add(front.lower())
            cards.append({"front": front, "back": back})
    return cards


def generate_cards(text: str, max_cards: int = 8) -> list[dict]:
    """Gửi đoạn text cho Gemini, trả về [{'front': ..., 'back': ...}, ...].

    Gặp lỗi quá tải thì thử lại vài lần, rồi chuyển sang model dự phòng."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise LLMError("Chưa có GEMINI_API_KEY trong file .env.")
    primary = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
    fallback = os.getenv("GEMINI_FALLBACK_MODEL", FALLBACK_MODEL).strip()
    models = [primary] + ([fallback] if fallback and fallback != primary else [])

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        response_mime_type="application/json",
        temperature=0.3,
    )
    prompt = build_user_prompt(text[:MAX_INPUT_CHARS], max_cards)

    last_kind, last_msg = "other", ""
    for model in models:
        for attempt in range(len(RETRY_DELAYS) + 1):
            try:
                response = client.models.generate_content(
                    model=model, contents=prompt, config=config
                )
                raw = response.text or ""
            except Exception as err:  # SDK ném nhiều loại lỗi khác nhau
                last_msg = str(err)
                last_kind = _kind(last_msg)
                if last_kind == "busy" and attempt < len(RETRY_DELAYS):
                    time.sleep(RETRY_DELAYS[attempt])
                    continue
                if last_kind in ("busy", "quota", "model"):
                    break  # thử model dự phòng
                if last_kind == "auth":
                    raise LLMError(f"Gemini từ chối yêu cầu. Chi tiết từ Google: {last_msg[:300]}") from err
                raise LLMError(f"Lỗi khi gọi Gemini: {last_msg[:300]}") from err
            else:
                cards = parse_cards(raw)
                if cards:
                    return cards[:max_cards]
                raise LLMError(
                    "Model trả về kết quả không đọc được hoặc không tạo được thẻ. "
                    "Thử lại hoặc chọn nhóm trang khác."
                )

    if last_kind == "busy":
        raise LLMError("Gemini đang quá tải (đã thử lại và thử cả model dự phòng). Đợi vài phút rồi thử lại.")
    if last_kind == "quota":
        raise LLMError("Hết quota miễn phí (tạm thời) ở cả hai model. Đợi một lúc hoặc sang ngày mai.")
    raise LLMError(
        f"Không tìm thấy model “{primary}” hoặc model dự phòng. Kiểm tra lại GEMINI_MODEL trong .env."
    )
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise LLMError("Chưa có GEMINI_API_KEY trong file .env.")
    model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL

    from google import genai
    from google.genai import types

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model,
            contents=build_user_prompt(text[:MAX_INPUT_CHARS], max_cards),
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                temperature=0.3,
            ),
        )
        raw = response.text or ""
    except Exception as err:  # SDK ném nhiều loại lỗi khác nhau
        msg = str(err)
        if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
            raise LLMError("Hết quota miễn phí (tạm thời). Đợi một lúc rồi thử lại.") from err
        if "404" in msg or "NOT_FOUND" in msg:
            raise LLMError(
                f"Không tìm thấy model “{model}”. Kiểm tra tên model trong AI Studio "
                "rồi sửa GEMINI_MODEL trong .env."
            ) from err
        if "API key" in msg or "403" in msg or "401" in msg:
            raise LLMError("API key không hợp lệ hoặc chưa được cấp quyền.") from err
        raise LLMError(f"Lỗi khi gọi Gemini: {msg[:300]}") from err

    cards = parse_cards(raw)
    if not cards:
        raise LLMError("Model trả về kết quả không đọc được hoặc không tạo được thẻ. Thử lại hoặc chọn nhóm trang khác.")
    return cards[:max_cards]