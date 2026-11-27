from datetime import date, datetime, timedelta

import pytest

from core import db
from core.sm2 import Rating, review


@pytest.fixture
def db_(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.create_user("testuser", "password123")
    return db


def test_new_card_is_due_today(db_):
    deck = db_.add_deck("Ch1")
    db_.add_card(deck, "Q", "A")
    assert len(db_.get_due_cards()) == 1
    assert db_.list_decks()[0].due_count == 1


def test_review_makes_card_not_due_until_next_day(db_):
    deck = db_.add_deck("Ch1")
    db_.add_card(deck, "Q", "A")
    card = db_.get_due_cards()[0]
    new_state, next_date = review(card.to_state(), Rating.GOOD)
    db_.save_review(card.id, new_state, next_date)
    assert len(db_.get_due_cards()) == 0
    assert len(db_.get_due_cards(today=date.today() + timedelta(days=1))) == 1


def test_empty_card_is_rejected(db_):
    deck = db_.add_deck("Ch1")
    with pytest.raises(ValueError):
        db_.add_card(deck, "  ", "A")


def test_delete_deck_removes_its_cards(db_):
    deck = db_.add_deck("Ch1")
    card_id = db_.add_card(deck, "Q", "A")
    db_.delete_deck(deck)
    assert db_.get_card(card_id) is None


def test_delete_exam_keeps_deck_without_exam(db_):
    exam = db_.add_exam("Math", datetime(2030, 1, 1, 8, 0))
    db_.add_deck("Ch1", exam)
    db_.delete_exam(exam)
    deck = db_.list_decks()[0]
    assert deck.exam_id is None and deck.exam_name is None


def test_due_cards_can_filter_by_deck(db_):
    d1, d2 = db_.add_deck("A"), db_.add_deck("B")
    db_.add_card(d1, "Q1", "A1")
    db_.add_card(d2, "Q2", "A2")
    assert len(db_.get_due_cards()) == 2
    assert len(db_.get_due_cards(deck_id=d1)) == 1