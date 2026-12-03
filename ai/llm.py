import json
import os
import re
import threading
import time
from pathlib import Path

from dotenv import load_dotenv

from ai.prompts import SYSTEM_PROMPT, build_image_prompt, build_user_prompt, get_language_instruction

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DEFAULT_MODEL = "gemini-4-hydrogen"
FALLBACK_MODEL = "gemini-3.5-flash-lite"
MAX_INPUT_CHARS = 16000
RETRY_DELAYS = (2, 5)  # giây chờ khi model quá tải (503)
MIN_CALL_INTERVAL = float(os.getenv("GEMINI_MIN_INTERVAL", "2.5"))  # giãn cách tối thiểu giữa các lần gọi (giây)

_rate_lock = threading.Lock()
_last_call_ts = 0.0
_key_cursor = 0


class LLMError(Exception):
    """Lỗi có thông điệp thân thiện để hiện thẳng cho người dùng."""


def _get_api_keys() -> list[str]:
    """Đọc danh sách key từ GEMINI_API_KEYS (cách nhau dấu phẩy) hoặc GEMINI_API_KEY."""
    raw_multi = os.getenv("GEMINI_API_KEYS", "")
    raw_single = os.getenv("GEMINI_API_KEY", "")
    keys: list[str] = []
    for chunk in (raw_multi + "," + raw_single).split(","):
        k = chunk.strip()
        if k and k not in keys:
            keys.append(k)
    return keys


def _extract_retry_seconds(msg: str) -> float | None:
    """Đọc số giây Google yêu cầu chờ trong thông báo 429 (VD: 'Please retry in 28.4s')."""
    m = re.search(r"retry\s+in\s+([0-9]+(?:\.[0-9]+)?)s", msg, flags=re.IGNORECASE)
    if m:
        return min(float(m.group(1)) + 1.0, 45.0)
    return None


def _pace_requests() -> None:
    """Giãn nhịp gọi API để tránh bắn dồn dập làm vượt trần RPM của gói miễn phí."""
    global _last_call_ts
    with _rate_lock:
        now = time.monotonic()
        wait = MIN_CALL_INTERVAL - (now - _last_call_ts)
        if wait > 0:
            time.sleep(wait)
        _last_call_ts = time.monotonic()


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


def _fix_markdown_tables(text: str) -> str:
    """Tách các hàng bảng Markdown bị LLM viết dính liền trên 1 dòng thành nhiều dòng chuẩn."""
    if "|" in text and re.search(r"\|\s*:?-+:?\s*\|", text):
        text = re.sub(r"\|\s+\|", "|\n|", text)
        text = re.sub(r"([^\n])\n(\|[^\n]+\|\n\|[\s:-]+\|)", r"\1\n\n\2", text)
        text = re.sub(r"\|\s*(\(tr\.\s*\d+\))", r"|\n\n\1", text)
    return text


def _text(value) -> str:
    if isinstance(value, list):
        raw = "\n".join(f"- {str(v).strip()}" for v in value if str(v).strip())
    else:
        raw = "" if value is None else str(value).strip()
    return _fix_markdown_tables(raw)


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
            cards.append(
                {
                    "front": front,
                    "back": back,
                    "needs_image": bool(item.get("needs_image", False)),
                }
            )
    return cards


def _record_usage(model: str) -> None:
    """Đếm số lần gọi thành công. Lỗi ghi DB không được làm hỏng lời gọi."""
    try:
        from core.db import record_usage
        record_usage(model)
    except Exception:
        pass


def call_model(contents, config) -> str:
    """Gọi Gemini với cơ chế giãn nhịp RPM, xoay vòng nhiều API key và tự chuyển model dự phòng."""
    global _key_cursor

    keys = _get_api_keys()
    if not keys:
        raise LLMError("Chưa có GEMINI_API_KEY hoặc GEMINI_API_KEYS trong file .env.")

    primary = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
    fallback = os.getenv("GEMINI_FALLBACK_MODEL", FALLBACK_MODEL).strip()
    models = [primary] + ([fallback] if fallback and fallback != primary else [])

    # Xoay vòng thứ tự key để chia đều tải
    with _rate_lock:
        start_idx = _key_cursor % len(keys)
        _key_cursor += 1
    ordered_keys = keys[start_idx:] + keys[:start_idx]

    from google import genai

    last_kind, last_msg = "other", ""
    min_retry_wait: float | None = None

    for api_key in ordered_keys:
        client = genai.Client(api_key=api_key)
        for model in models:
            for attempt in range(len(RETRY_DELAYS) + 1):
                _pace_requests()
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
                    if last_kind == "quota":
                        wait_s = _extract_retry_seconds(last_msg)
                        if wait_s is not None:
                            min_retry_wait = wait_s if min_retry_wait is None else min(min_retry_wait, wait_s)
                        break  # chuyển sang model dự phòng hoặc key kế tiếp
                    if last_kind in ("busy", "model"):
                        break
                    if last_kind == "auth":
                        break  # key này lỗi quyền -> thử key kế tiếp nếu có
                    raise LLMError(f"Lỗi khi gọi Gemini: {last_msg[:300]}") from err

                _record_usage(model)
                return text

    # Nếu tất cả key/model đều dính 429 tạm thời (RPM) và Google báo thời gian chờ ngắn (<= 35s),
    # tự động ngủ đúng thời gian đó và thử lại 1 lần cuối với key đầu tiên.
    if last_kind == "quota" and min_retry_wait is not None and min_retry_wait <= 35.0:
        time.sleep(min_retry_wait)
        client = genai.Client(api_key=ordered_keys[0])
        for model in models:
            try:
                response = client.models.generate_content(
                    model=model, contents=contents, config=config
                )
                text = response.text or ""
                _record_usage(model)
                return text
            except Exception as err:
                last_msg = str(err)
                last_kind = _kind(last_msg)

    if last_kind == "busy":
        raise LLMError(
            "Gemini đang quá tải (đã thử lại và thử cả model dự phòng). Đợi vài phút rồi thử lại."
        )
    if last_kind == "quota":
        raise LLMError(
            "Hết quota miễn phí (tạm thời) ở tất cả key/model. Đợi khoảng 1 phút hoặc thêm key dự phòng vào GEMINI_API_KEYS."
        )
    if last_kind == "auth":
        raise LLMError(f"API key không hợp lệ hoặc bị từ chối. Chi tiết: {last_msg[:300]}")
    raise LLMError(
        f"Không tìm thấy model “{primary}” hoặc model dự phòng. Kiểm tra lại GEMINI_MODEL trong .env."
    )


def generate_cards(text: str, max_cards: int = 8, language: str = "vi_en") -> list[dict]:
    """Gửi đoạn text cho Gemini, trả về [{'front': ..., 'back': ...}, ...]."""
    from google.genai import types

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        response_mime_type="application/json",
        temperature=0.3,
    )
    prompt = (
        build_user_prompt(text[:MAX_INPUT_CHARS], max_cards, language)
        + "\n\nQUY TẮC BẮT BUỘC: Bạn chỉ nhận được văn bản, KHÔNG có hình ảnh đi kèm. "
        "TUYỆT ĐỐI KHÔNG tạo câu hỏi phụ thuộc vào hình vẽ, đồ thị hoặc ví dụ trực quan không có trong văn bản "
        "(cấm dùng các cụm như 'based on the example', 'in the diagram', 'dựa vào hình trên'). "
        "Mọi câu hỏi phải tự đủ nghĩa (self-contained)."
    )
    raw = call_model(prompt, config)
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
    language: str = "vi_en",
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
        build_image_prompt(page_num, page_type, max_cards, language),
    ]
    raw = call_model(contents, config)
    cards = parse_cards(raw)
    if not cards:
        raise LLMError(
            f"Trang {page_num}: Model không tạo được thẻ từ ảnh. "
            f"Phần đầu phản hồi: {raw[:200]!r}"
        )
    return cards[:max_cards]


def generate_cards_from_images_batch(
    items: list[tuple[int, str, bytes]],
    max_cards_per_page: int = 3,
    language: str = "vi_en",
) -> list[dict]:
    """Gom nhiều trang ảnh/công thức vào 1 lần gọi Gemini để tiết kiệm token SYSTEM_PROMPT và RPM."""
    from google.genai import types

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        response_mime_type="application/json",
        temperature=0.3,
    )
    contents: list = []
    meta_desc: list[str] = []
    for page_num, page_type, img_bytes in items:
        contents.append(types.Part.from_bytes(data=img_bytes, mime_type="image/png"))
        contents.append(types.Part(text=f"[Ảnh phía trên là Trang {page_num} - loại: {page_type}]"))
        meta_desc.append(f"Trang {page_num} ({page_type})")

    prompt = (
        f"{get_language_instruction(language)}\n\n"
        f"Bạn nhận được {len(items)} trang slide: {', '.join(meta_desc)}.\n"
        f"- Với trang formula: chép chính xác công thức bằng LaTeX ($...$ hoặc $$...$$), giải thích biến & điều kiện.\n"
        f"- Với trang diagram/scan: đọc chữ/sơ đồ và hỏi về cấu trúc, luồng hoạt động, ý nghĩa.\n"
        f"- Chỉ đặt \"needs_image\": true cho thẻ thực sự cần nhìn hình vẽ/sơ đồ trực quan trên slide để hiểu đáp án; đặt false nếu thẻ chỉ hỏi định nghĩa chữ hoặc công thức.\n"
        f"- Tạo tối đa {max_cards_per_page} flashcard cho MỖI trang. Cuối mỗi đáp án BẮT BUỘC ghi đúng số trang dạng (tr. N)."
    )
    contents.append(types.Part(text=prompt))

    raw = call_model(contents, config)
    cards = parse_cards(raw)
    if not cards:
        raise LLMError(f"Không tạo được thẻ từ nhóm trang ảnh. Phản hồi: {raw[:200]!r}")
    return cards