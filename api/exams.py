from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.dependencies import get_current_user
from core.db import add_exam, delete_exam

router = APIRouter(prefix="/api/exams", tags=["exams"])


class ExamIn(BaseModel):
    name: str
    exam_datetime: str  # ISO string: YYYY-MM-DDTHH:MM


@router.post("")
def api_add_exam(body: ExamIn, user: dict = Depends(get_current_user)):
    if not body.name.strip():
        raise HTTPException(400, "Tên môn thi không được để trống.")
    try:
        dt = datetime.fromisoformat(body.exam_datetime)
    except ValueError as err:
        raise HTTPException(400, "Định dạng ngày giờ không hợp lệ.") from err
    exam_id = add_exam(body.name, dt, user_id=user["id"])
    return {"id": exam_id}


@router.delete("/{exam_id}")
def api_delete_exam(exam_id: int, user: dict = Depends(get_current_user)):
    delete_exam(exam_id, user_id=user["id"])
    return {"ok": True}