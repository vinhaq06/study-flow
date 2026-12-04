import re
import secrets
import time
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

import api.dependencies as deps
from ai.llm import LLMError, generate_cards, generate_cards_from_images_batch
from ai.page_classifier import PAGE_TYPE_LABELS, analyze_pdf, render_page_png
from api.dependencies import (
    PDF_STORE,
    PDF_STORE_LOCK,
    cleanup_pdf_store_unlocked,
    enforce_ai_quota,
    get_current_user,
    get_current_user_flexible,
    get_owned_pdf,
)

router = APIRouter(prefix="/api/pdf", tags=["pdf"])

PROJECT_ROOT = Path(__file__).resolve().parent.parent
IMAGES_DIR = PROJECT_ROOT / "data" / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)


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


@router.post("/analyze")
async def api_analyze_pdf(file: UploadFile = File(...), user: dict = Depends(get_current_user)):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Vui lòng tải lên file định dạng .pdf")

    chunks = bytearray()
    chunk_size = 64 * 1024  # 64 KB mỗi lần đọc
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        if not chunks and not chunk.startswith(b"%PDF-"):
            raise HTTPException(400, "File tải lên không đúng định dạng PDF hợp lệ.")
        chunks.extend(chunk)
        if len(chunks) > deps.MAX_PDF_BYTES:
            raise HTTPException(
                413,
                f"File PDF vượt quá giới hạn dung lượng cho phép ({deps.MAX_PDF_BYTES // (1024 * 1024)} MB).",
            )

    if not chunks:
        raise HTTPException(400, "File PDF rỗng, vui lòng chọn file hợp lệ.")

    pdf_bytes = bytes(chunks)
    try:
        pages = analyze_pdf(pdf_bytes)
    except Exception as err:
        raise HTTPException(400, "Không thể đọc file PDF (file bị hỏng hoặc có mật khẩu).") from err

    pdf_id = secrets.token_urlsafe(16)
    with PDF_STORE_LOCK:
        cleanup_pdf_store_unlocked(user_id=user["id"])
        PDF_STORE[pdf_id] = {
            "user_id": user["id"],
            "bytes": pdf_bytes,
            "pages": pages,
            "filename": file.filename,
            "created_at": time.time(),
        }

    return {
        "pdf_id": pdf_id,
        "filename": file.filename,
        "page_type_labels": PAGE_TYPE_LABELS,
        "pages": [asdict(p) for p in pages],
    }


@router.get("/{pdf_id}/page/{page_num}/image")
def api_pdf_page_image(
    pdf_id: str,
    page_num: int,
    user: dict = Depends(get_current_user_flexible),
):
    entry = get_owned_pdf(pdf_id, user["id"])
    try:
        png = render_page_png(entry["bytes"], page_num, dpi=140)
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    return Response(content=png, media_type="image/png")


@router.post("/generate")
async def api_pdf_generate(
    body: PdfGenerateIn,
    request: Request,
    user: dict = Depends(get_current_user),
):
    entry = get_owned_pdf(body.pdf_id, user["id"])
    enforce_ai_quota(user)

    pdf_bytes: bytes = entry["bytes"]
    pages_by_num = {p.number: p for p in entry["pages"]}
    active = [p for p in body.pages if p.selected and p.page_type != "skip"]
    if not active:
        raise HTTPException(400, "Chưa chọn trang nào để sinh thẻ.")

    generated: list[dict] = []
    errors: list[str] = []

    text_nums = sorted(p.number for p in active if p.page_type == "text" and p.number in pages_by_num)
    if text_nums:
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