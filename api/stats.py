from fastapi import APIRouter, Depends

from api.dependencies import get_current_user
from core.db import get_overview_stats, get_review_counts_by_day, get_usage, list_decks

router = APIRouter(prefix="/api", tags=["stats"])


@router.get("/stats")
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