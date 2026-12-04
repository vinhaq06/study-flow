from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.dependencies import get_current_user
from core.db import (
    add_card,
    deck_belongs_to_user,
    delete_card,
    get_card,
    get_due_cards,
    list_cards,
    save_review,
    update_card,
)
from core.sm2 import Rating, review

router = APIRouter(prefix="/api", tags=["cards"])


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


@router.get("/decks/{deck_id}/cards")
def api_list_cards(deck_id: int, user: dict = Depends(get_current_user)):
    return [_serialize_card(c) for c in list_cards(deck_id, user_id=user["id"])]


@router.post("/cards")
def api_add_card(body: CardIn, user: dict = Depends(get_current_user)):
    if not deck_belongs_to_user(body.deck_id, user["id"]):
        raise HTTPException(403, "Không có quyền truy cập bộ thẻ này.")
    try:
        cid = add_card(body.deck_id, body.front, body.back, image_path=body.image_path)
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    return {"id": cid}


@router.post("/cards/bulk")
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


@router.put("/cards/{card_id}")
def api_update_card(card_id: int, body: CardUpdateIn, user: dict = Depends(get_current_user)):
    try:
        update_card(card_id, body.front, body.back, user_id=user["id"])
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    return {"ok": True}


@router.delete("/cards/{card_id}")
def api_delete_card(card_id: int, user: dict = Depends(get_current_user)):
    delete_card(card_id, user_id=user["id"])
    return {"ok": True}


@router.get("/cards/due")
def api_due_cards(deck_id: int | None = None, user: dict = Depends(get_current_user)):
    cards = get_due_cards(deck_id, user_id=user["id"])
    result = []
    for c in cards:
        data = _serialize_card(c)
        data["next_intervals"] = {
            "1": review(c.to_state(), Rating.AGAIN)[0].interval,
            "3": review(c.to_state(), Rating.HARD)[0].interval,
            "4": review(c.to_state(), Rating.GOOD)[0].interval,
            "5": review(c.to_state(), Rating.EASY)[0].interval,
        }
        result.append(data)
    return result


@router.post("/cards/{card_id}/review")
def api_review_card(card_id: int, body: ReviewIn, user: dict = Depends(get_current_user)):
    card = get_card(card_id, user_id=user["id"])
    if card is None:
        raise HTTPException(404, "Không tìm thấy thẻ.")
    rating = Rating(body.rating)
    new_state, next_date = review(card.to_state(), rating)
    save_review(card.id, new_state, next_date, rating=rating, user_id=user["id"])
    return {"ok": True, "next_review": next_date.isoformat(), "interval": new_state.interval}