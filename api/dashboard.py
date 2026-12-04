from datetime import datetime

from fastapi import APIRouter, Depends

from api.dependencies import get_current_user
from core.countdown import status_color, time_left
from core.db import get_exam_card_stats, get_overview_stats, list_decks, list_exams
from core.quotes import quote_of_the_day

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/dashboard")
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