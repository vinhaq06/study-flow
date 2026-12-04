from dataclasses import asdict

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response

from api.dependencies import get_current_user
from core.backup import export_cards_csv, import_cards_csv
from core.db import DB_PATH, IS_PG

router = APIRouter(prefix="/api/backup", tags=["backup"])


@router.get("/export")
def api_backup_export(user: dict = Depends(get_current_user)):
    csv_text = export_cards_csv(user_id=user["id"])
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="flashcards_backup.csv"'},
    )


@router.get("/sqlite")
def api_backup_sqlite(user: dict = Depends(get_current_user)):
    if IS_PG or user["id"] != 1:
        raise HTTPException(403, "Không có quyền tải file cơ sở dữ liệu hệ thống.")
    if not DB_PATH.exists():
        raise HTTPException(404, "Chưa có file database.")
    return Response(
        content=DB_PATH.read_bytes(),
        media_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="study.db"'},
    )


@router.post("/import")
async def api_backup_import(file: UploadFile = File(...), user: dict = Depends(get_current_user)):
    raw = await file.read()
    try:
        res = import_cards_csv(raw.decode("utf-8-sig"), user_id=user["id"])
    except (UnicodeDecodeError, ValueError) as err:
        raise HTTPException(400, f"Lỗi đọc file CSV: {err}") from err
    return asdict(res)