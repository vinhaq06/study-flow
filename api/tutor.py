import os
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ai.chat import MAX_CONTEXT_CHARS, MAX_HISTORY, chat
from ai.llm import DEFAULT_MODEL, LLMError
from ai.rag import retrieve_tutor_context
from api.dependencies import enforce_ai_quota, get_current_user, get_owned_pdf
from core.db import get_usage

router = APIRouter(prefix="/api/tutor", tags=["tutor"])


class ChatMsg(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class TutorChatIn(BaseModel):
    messages: list[ChatMsg]
    pdf_id: str | None = None
    page_start: int | None = None
    page_end: int | None = None


@router.post("/chat")
def api_tutor_chat(body: TutorChatIn, user: dict = Depends(get_current_user)):
    context = ""
    retrieved_pages: list[int] = []
    if body.pdf_id:
        entry = get_owned_pdf(
            body.pdf_id,
            user["id"],
            expired_msg="Phiên tài liệu PDF đã hết hạn (do server vừa khởi động lại). Vui lòng đính kèm lại file PDF.",
        )
        enforce_ai_quota(user)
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
    else:
        enforce_ai_quota(user)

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