from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.dependencies import get_current_user
from core.db import add_deck, delete_deck, list_decks, update_deck

router = APIRouter(prefix="/api/decks", tags=["decks"])


class DeckIn(BaseModel):
    name: str
    exam_id: int | None = None


class DeckUpdateIn(BaseModel):
    name: str
    exam_id: int | None = None


@router.get("")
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


@router.post("")
def api_add_deck(body: DeckIn, user: dict = Depends(get_current_user)):
    try:
        deck_id = add_deck(body.name, body.exam_id, user_id=user["id"])
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    return {"id": deck_id}


@router.delete("/{deck_id}")
def api_delete_deck(deck_id: int, user: dict = Depends(get_current_user)):
    delete_deck(deck_id, user_id=user["id"])
    return {"ok": True}


@router.put("/{deck_id}")
def api_update_deck(deck_id: int, body: DeckUpdateIn, user: dict = Depends(get_current_user)):
    try:
        update_deck(deck_id, body.name, body.exam_id, user_id=user["id"])
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    return {"ok": True}