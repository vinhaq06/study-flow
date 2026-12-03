import hashlib
import os
import re
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, Field

from ai.chat import MAX_CONTEXT_CHARS, MAX_HISTORY, chat
from ai.llm import DEFAULT_MODEL, LLMError, generate_cards, generate_cards_from_images_batch
from ai.page_classifier import PAGE_TYPE_LABELS, analyze_pdf, render_page_png
from ai.rag import retrieve_tutor_context
from core.backup import export_cards_csv, import_cards_csv
from core.countdown import status_color, time_left
from core.db import (
    DB_PATH,
    add_card,
    add_deck,
    add_exam,
    authenticate_user,
    check_and_increment_user_ai_quota,
    create_user,
    deck_belongs_to_user,
    delete_card,
    delete_deck,
    delete_exam,
    get_card,
    get_due_cards,
    get_exam_card_stats,
    get_overview_stats,
    get_review_counts_by_day,
    get_usage,
    get_user_by_id,
    init_db,
    list_cards,
    list_decks,
    list_exams,
    save_review,
    update_card,
    update_deck,
)
from core.quotes import quote_of_the_day
from core.sm2 import Rating, review

PROJECT_ROOT = Path(__file__).resolve().parent
IMAGES_DIR = PROJECT_ROOT / "data" / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)

SECRET_KEY = os.getenv("SECRET_KEY", "studyflow-dev-secret-change-on-render")
DAILY_AI_LIMIT = int(os.getenv("DAILY_AI_LIMIT", "30"))
_serializer = URLSafeTimedSerializer(SECRET_KEY)

app = FastAPI(title="StudyFlow")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Phục vụ ảnh sơ đồ của flashcard qua đường dẫn /data/images/...
app.mount("/data/images", StaticFiles(directory=str(IMAGES_DIR)), name="card_images")


@app.on_event("startup")
def on_startup() -> None:
    init_db()


# ---------------- Schemas ----------------
class AuthIn(BaseModel):
    username: str
    password: str


class ExamIn(BaseModel):
    name: str
    exam_datetime: str  # ISO string: YYYY-MM-DDTHH:MM


class DeckIn(BaseModel):
    name: str
    exam_id: int | None = None


class CardIn(BaseModel):
    deck_id: int
    front: str
    back: str
    image_path: str | None = None


class CardUpdateIn(BaseModel):
    front: str
    back: str


class BulkCardItem(BaseModel):
    front: str
    back: str
    image_path: str | None = None


class BulkCardsIn(BaseModel):
    deck_id: int
    cards: list[BulkCardItem]


class ReviewIn(BaseModel):
    rating: Literal[1, 3, 4, 5]


class PdfPagePlan(BaseModel):
    number: int
    page_type: Literal["text", "diagram", "formula", "scan", "skip"]
    selected: bool = True


class PdfGenerateIn(BaseModel):
    pdf_id: str
    pages: list[PdfPagePlan]
    language: Literal["vi_en", "source", "en"] = "vi_en"
    group_size: int = Field(default=4, ge=2, le=6)
    max_cards_text: int = Field(default=8, ge=1, le=15)
    max_cards_img: int = Field(default=3, ge=1, le=8)


class ChatMsg(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class TutorChatIn(BaseModel):
    messages: list[ChatMsg]
    pdf_id: str | None = None
    page_start: int | None = None
    page_end: int | None = None


# Cache tạm file PDF đã upload trong phiên làm việc của server
_PDF_STORE: dict[str, dict] = {}


# ---------------- Auth Helpers ----------------
def _make_token(user: dict) -> str:
    return _serializer.dumps({"id": user["id"], "username": user["username"]})


def get_current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Vui lòng đăng nhập để tiếp tục.")
    token = authorization.split(" ", 1)[1].strip()
    try:
        data = _serializer.loads(token, max_age=60 * 60 * 24 * 30)  # Hạn 30 ngày
    except (BadSignature, SignatureExpired) as err:
        raise HTTPException(401, "Phiên đăng nhập hết hạn, vui lòng đăng nhập lại.") from err
    user = get_user_by_id(data["id"])
    if not user:
        raise HTTPException(401, "Tài khoản không tồn tại.")
    return user


def _enforce_ai_quota(user: dict) -> None:
    allowed, used = check_and_increment_user_ai_quota(user["id"], daily_limit=DAILY_AI_LIMIT)
    if not allowed:
        raise HTTPException(
            429,
            f"Bạn đã dùng hết {DAILY_AI_LIMIT} lượt AI miễn phí hôm nay ({used}/{DAILY_AI_LIMIT}). Quay lại vào ngày mai nhé!",
        )


def _serialize_card(c) -> dict:
    return {
        "id": c.id,
        "deck_id": c.deck_id,
        "front": c.front,
        "back": c.back,
        "image_path": f"/{c.image_path}" if c.image_path else None,
        "raw_image_path": c.image_path,
        "next_review": c.next_review.isoformat(),
        "interval": c.interval,
        "ease": c.ease,
        "repetitions": c.repetitions,
    }


# ---------------- Auth Routes (Ý B) ----------------
@app.post("/api/auth/register")
def api_register(body: AuthIn):
    try:
        user = create_user(body.username, body.password)
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    return {"token": _make_token(user), "user": user}


@app.post("/api/auth/login")
def api_login(body: AuthIn):
    user = authenticate_user(body.username, body.password)
    if not user:
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu.")
    return {"token": _make_token(user), "user": user}


@app.get("/api/auth/me")
def api_me(user: dict = Depends(get_current_user)):
    return {"user": user}


# ---------------- Dashboard & Exams (Ý C) ----------------
@app.get("/api/dashboard")
def api_dashboard(user: dict = Depends(get_current_user)):
    uid = user["id"]
    now = datetime.now()
    exams = list_exams(user_id=uid)
    decks = list_decks(user_id=uid)
    stats = get_overview_stats(user_id=uid)

    exam_items = []
    nearest_summary = None
    for e in exams:
        is_past = e.exam_datetime <= now
        d, h, m = time_left(e.exam_datetime, now=now)
        item = {
            "id": e.id,
            "name": e.name,
            "exam_datetime": e.exam_datetime.isoformat(timespec="minutes"),
            "is_past": is_past,
            "days_left": d,
            "hours_left": h,
            "minutes_left": m,
            "color": "gray" if is_past else status_color(d),
        }
        exam_items.append(item)
        if not is_past and nearest_summary is None:
            ex_stats = get_exam_card_stats(e.id, user_id=uid)
            exam_decks = [dk for dk in decks if dk.exam_id == e.id and dk.due_count > 0]
            nearest_summary = {
                **item,
                **ex_stats,
                "target_deck_id": exam_decks[0].id if exam_decks else None,
            }

    return {
        "stats": stats,
        "nearest_exam": nearest_summary,
        "exams": exam_items,
        "quote": quote_of_the_day(),
    }


@app.post("/api/exams")
def api_add_exam(body: ExamIn, user: dict = Depends(get_current_user)):
    if not body.name.strip():
        raise HTTPException(400, "Tên môn thi không được để trống.")
    try:
        dt = datetime.fromisoformat(body.exam_datetime)
    except ValueError as err:
        raise HTTPException(400, "Định dạng ngày giờ không hợp lệ.") from err
    exam_id = add_exam(body.name, dt, user_id=user["id"])
    return {"id": exam_id}


@app.delete("/api/exams/{exam_id}")
def api_delete_exam(exam_id: int, user: dict = Depends(get_current_user)):
    delete_exam(exam_id, user_id=user["id"])
    return {"ok": True}


# ---------------- Decks & Cards (Ý C) ----------------
@app.get("/api/decks")
def api_list_decks(user: dict = Depends(get_current_user)):
    return [
        {
            "id": d.id,
            "name": d.name,
            "exam_id": d.exam_id,
            "exam_name": d.exam_name,
            "label": d.label,
            "card_count": d.card_count,
            "due_count": d.due_count,
        }
        for d in list_decks(user_id=user["id"])
    ]


@app.post("/api/decks")
def api_add_deck(body: DeckIn, user: dict = Depends(get_current_user)):
    try:
        deck_id = add_deck(body.name, body.exam_id, user_id=user["id"])
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    return {"id": deck_id}


@app.delete("/api/decks/{deck_id}")
def api_delete_deck(deck_id: int, user: dict = Depends(get_current_user)):
    delete_deck(deck_id, user_id=user["id"])
    return {"ok": True}

class DeckUpdateIn(BaseModel):
    name: str
    exam_id: int | None = None


@app.put("/api/decks/{deck_id}")
def api_update_deck(deck_id: int, body: DeckUpdateIn, user: dict = Depends(get_current_user)):
    try:
        update_deck(deck_id, body.name, body.exam_id, user_id=user["id"])
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    return {"ok": True}


@app.get("/api/decks/{deck_id}/cards")
def api_list_cards(deck_id: int, user: dict = Depends(get_current_user)):
    return [_serialize_card(c) for c in list_cards(deck_id, user_id=user["id"])]


@app.post("/api/cards")
def api_add_card(body: CardIn, user: dict = Depends(get_current_user)):
    if not deck_belongs_to_user(body.deck_id, user["id"]):
        raise HTTPException(403, "Không có quyền truy cập bộ thẻ này.")
    try:
        cid = add_card(body.deck_id, body.front, body.back, image_path=body.image_path)
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    return {"id": cid}


@app.post("/api/cards/bulk")
def api_bulk_add_cards(body: BulkCardsIn, user: dict = Depends(get_current_user)):
    if not deck_belongs_to_user(body.deck_id, user["id"]):
        raise HTTPException(403, "Không có quyền truy cập bộ thẻ này.")
    existing = {c.front.strip().lower() for c in list_cards(body.deck_id, user_id=user["id"])}
    saved = duplicates = 0
    for item in body.cards:
        front, back = item.front.strip(), item.back.strip()
        if not front or not back:
            continue
        if front.lower() in existing:
            duplicates += 1
            continue
        add_card(body.deck_id, front, back, image_path=item.image_path)
        existing.add(front.lower())
        saved += 1
    return {"saved": saved, "duplicates": duplicates}


@app.put("/api/cards/{card_id}")
def api_update_card(card_id: int, body: CardUpdateIn, user: dict = Depends(get_current_user)):
    try:
        update_card(card_id, body.front, body.back, user_id=user["id"])
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    return {"ok": True}


@app.delete("/api/cards/{card_id}")
def api_delete_card(card_id: int, user: dict = Depends(get_current_user)):
    delete_card(card_id, user_id=user["id"])
    return {"ok": True}


@app.get("/api/cards/due")
def api_due_cards(deck_id: int | None = None, user: dict = Depends(get_current_user)):
    cards = get_due_cards(deck_id, user_id=user["id"])
    result = []
    for c in cards:
        data = _serialize_card(c)
        data["next_intervals"] = {
            "1": 0,
            "3": review(c.to_state(), Rating.HARD)[0].interval,
            "4": review(c.to_state(), Rating.GOOD)[0].interval,
            "5": review(c.to_state(), Rating.EASY)[0].interval,
        }
        result.append(data)
    return result


@app.post("/api/cards/{card_id}/review")
def api_review_card(card_id: int, body: ReviewIn, user: dict = Depends(get_current_user)):
    card = get_card(card_id, user_id=user["id"])
    if card is None:
        raise HTTPException(404, "Không tìm thấy thẻ.")
    rating = Rating(body.rating)
    new_state, next_date = review(card.to_state(), rating)
    save_review(card.id, new_state, next_date, rating=rating, user_id=user["id"])
    return {"ok": True, "next_review": next_date.isoformat(), "interval": new_state.interval}


# ---------------- PDF Studio ----------------
@app.post("/api/pdf/analyze")
async def api_analyze_pdf(file: UploadFile = File(...), user: dict = Depends(get_current_user)):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Vui lòng tải lên file định dạng .pdf")
    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(400, "File PDF rỗng, vui lòng chọn file hợp lệ.")
    try:
        pages = analyze_pdf(pdf_bytes)
    except Exception as err:
        raise HTTPException(400, "Không thể đọc file PDF (file bị hỏng hoặc có mật khẩu).") from err
    pdf_id = hashlib.md5(pdf_bytes).hexdigest()[:12]
    _PDF_STORE[pdf_id] = {"bytes": pdf_bytes, "pages": pages, "filename": file.filename}
    return {
        "pdf_id": pdf_id,
        "filename": file.filename,
        "page_type_labels": PAGE_TYPE_LABELS,
        "pages": [asdict(p) for p in pages],
    }


@app.get("/api/pdf/{pdf_id}/page/{page_num}/image")
def api_pdf_page_image(pdf_id: str, page_num: int):
    entry = _PDF_STORE.get(pdf_id)
    if not entry:
        raise HTTPException(404, "Phiên PDF đã hết hạn, vui lòng upload lại file.")
    try:
        png = render_page_png(entry["bytes"], page_num, dpi=140)
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    return Response(content=png, media_type="image/png")


@app.post("/api/pdf/generate")
async def api_pdf_generate(body: PdfGenerateIn, request: Request, user: dict = Depends(get_current_user)):
    _enforce_ai_quota(user)
    entry = _PDF_STORE.get(body.pdf_id)
    if not entry:
        raise HTTPException(404, "Phiên PDF đã hết hạn, vui lòng upload lại file.")

    pdf_bytes: bytes = entry["bytes"]
    pages_by_num = {p.number: p for p in entry["pages"]}
    active = [p for p in body.pages if p.selected and p.page_type != "skip"]
    if not active:
        raise HTTPException(400, "Chưa chọn trang nào để sinh thẻ.")

    generated: list[dict] = []
    errors: list[str] = []

    text_nums = sorted(p.number for p in active if p.page_type == "text" and p.number in pages_by_num)
    if text_nums:
        # Gom nhóm trang Markdown theo group_size và giới hạn 6000 ký tự/lô
        batches: list[list[int]] = []
        cur_nums: list[int] = []
        cur_chars = 0
        for n in text_nums:
            t = pages_by_num[n].text.strip()
            if not t:
                continue
            if cur_nums and (len(cur_nums) >= body.group_size or cur_chars + len(t) > 6000):
                batches.append(cur_nums)
                cur_nums, cur_chars = [], 0
            cur_nums.append(n)
            cur_chars += len(t)
        if cur_nums:
            batches.append(cur_nums)

        for nums in batches:
            src = f"Trang {nums[0]}" if len(nums) == 1 else f"Trang {nums[0]}-{nums[-1]}"
            combined_md = "\n\n".join(f"[Trang {n}]\n{pages_by_num[n].text}" for n in nums)
            try:
                cards = generate_cards(combined_md, max_cards=body.max_cards_text, language=body.language)
            except LLMError as err:
                errors.append(f"{src}: {err}")
            else:
                for c in cards:
                    generated.append(
                        {"source": src, "front": c["front"], "back": c["back"], "image_path": ""}
                    )

    vision_pages = [p for p in active if p.page_type in ("diagram", "formula", "scan")]
    BATCH_IMG_SIZE = 3
    for i in range(0, len(vision_pages), BATCH_IMG_SIZE):
        if await request.is_disconnected():
            return {"cards": generated, "errors": errors}

        batch = vision_pages[i : i + BATCH_IMG_SIZE]
        batch_items: list[tuple[int, str, bytes]] = []
        png_by_page: dict[int, bytes] = {}

        for p in batch:
            png = render_page_png(pdf_bytes, p.number, dpi=140)
            batch_items.append((p.number, p.page_type, png))
            if p.page_type == "diagram":
                png_by_page[p.number] = png

        try:
            cards = generate_cards_from_images_batch(
                batch_items, max_cards_per_page=body.max_cards_img, language=body.language
            )
        except LLMError as err:
            lbl = ", ".join(str(p.number) for p in batch)
            errors.append(f"Trang {lbl}: {err}")
            continue

        saved_paths: dict[int, str] = {}
        for c in cards:
            m = re.search(r"\(tr\.\s*(\d+)\)", c["back"])
            p_num = int(m.group(1)) if m else batch[0].number

            img_url = ""
            if c.get("needs_image") and p_num in png_by_page:
                if p_num not in saved_paths:
                    img_file = IMAGES_DIR / f"{body.pdf_id}_p{p_num}.png"
                    img_file.write_bytes(png_by_page[p_num])
                    # Đảm bảo URL khớp với app.mount(...) trong server.py
                    saved_paths[p_num] = f"/data/images/{body.pdf_id}_p{p_num}.png"
                img_url = saved_paths[p_num]

            generated.append(
                {
                    "source": f"Trang {p_num}",
                    "front": c["front"],
                    "back": c["back"],
                    "image_path": img_url,
                }
            )

    return {"cards": generated, "errors": errors}


# ---------------- AI Tutor ----------------
@app.post("/api/tutor/chat")
def api_tutor_chat(body: TutorChatIn, user: dict = Depends(get_current_user)):
    _enforce_ai_quota(user)
    context = ""
    retrieved_pages: list[int] = []
    if body.pdf_id:
        entry = _PDF_STORE.get(body.pdf_id)
        if not entry:
            raise HTTPException(
                404,
                "Phiên tài liệu PDF đã hết hạn (do server vừa khởi động lại). Vui lòng đính kèm lại file PDF.",
            )
        latest_query = next(
            (m.content for m in reversed(body.messages) if m.role == "user" and m.content.strip()),
            "",
        )
        context, retrieved_pages = retrieve_tutor_context(
            pdf_id=body.pdf_id,
            pages=entry["pages"],
            query=latest_query,
            page_start=body.page_start,
            page_end=body.page_end,
        )

    try:
        reply = chat([m.model_dump() for m in body.messages], context=context or None)
    except LLMError as err:
        raise HTTPException(400, str(err)) from err

    return {
        "reply": reply,
        "retrieved_pages": retrieved_pages,
        "usage": get_usage(),
        "model": os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL,
        "max_history": MAX_HISTORY,
        "max_context_chars": MAX_CONTEXT_CHARS,
    }


# ---------------- Stats & Backup ----------------
@app.get("/api/stats")
def api_stats(user: dict = Depends(get_current_user)):
    uid = user["id"]
    daily = get_review_counts_by_day(days=14, user_id=uid)
    return {
        "overview": get_overview_stats(user_id=uid),
        "daily_reviews": [
            {"date": d.strftime("%d/%m"), "count": cnt} for d, cnt in daily
        ],
        "decks": [
            {
                "id": d.id,
                "label": d.label,
                "card_count": d.card_count,
                "due_count": d.due_count,
            }
            for d in list_decks(user_id=uid)
        ],
        "usage": get_usage(),
    }


@app.get("/api/backup/export")
def api_backup_export(user: dict = Depends(get_current_user)):
    csv_text = export_cards_csv()
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="flashcards_backup.csv"'},
    )


@app.get("/api/backup/sqlite")
def api_backup_sqlite(user: dict = Depends(get_current_user)):
    if not DB_PATH.exists():
        raise HTTPException(404, "Chưa có file database.")
    return Response(
        content=DB_PATH.read_bytes(),
        media_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="study.db"'},
    )


@app.post("/api/backup/import")
async def api_backup_import(file: UploadFile = File(...), user: dict = Depends(get_current_user)):
    raw = await file.read()
    try:
        res = import_cards_csv(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as err:
        raise HTTPException(400, f"Lỗi đọc file CSV: {err}") from err
    return asdict(res)

# ---------------- Serve Frontend (Production / Render) ----------------
DIST_DIR = PROJECT_ROOT / "frontend" / "dist"
if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(DIST_DIR), html=True), name="spa")