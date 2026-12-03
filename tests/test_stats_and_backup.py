from datetime import date, datetime, timedelta

import pytest

from core import backup, db
from core.sm2 import Rating, review


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "stats.db")
    db.init_db()
    db.create_user("testuser", "password123")
    return db


def test_streak_and_daily_review_counts(isolated_db):
    today = date(2026, 11, 26)
    deck = isolated_db.add_deck("Giải tích")
    c1 = isolated_db.add_card(deck, "Đạo hàm của sin(x)?", "cos(x)", today=today)
    c2 = isolated_db.add_card(deck, "Đạo hàm của cos(x)?", "-sin(x)", today=today)

    # Ôn 2 ngày liên tiếp: hôm qua và hôm nay
    s1, d1 = review(isolated_db.get_card(c1).to_state(), Rating.GOOD, today - timedelta(days=1))
    isolated_db.save_review(c1, s1, d1, rating=Rating.GOOD, today=today - timedelta(days=1))

    s2, d2 = review(isolated_db.get_card(c2).to_state(), Rating.EASY, today)
    isolated_db.save_review(c2, s2, d2, rating=Rating.EASY, today=today)

    assert isolated_db.get_study_streak(today) == 2
    # Hôm nay chưa học thì streak hôm qua vẫn được bảo toàn
    assert isolated_db.get_study_streak(today + timedelta(days=1)) == 2
    # Bỏ lỡ 2 ngày thì streak về 0
    assert isolated_db.get_study_streak(today + timedelta(days=2)) == 0

    counts = dict(isolated_db.get_review_counts_by_day(days=3, today=today))
    assert counts[today - timedelta(days=2)] == 0
    assert counts[today - timedelta(days=1)] == 1
    assert counts[today] == 1


def test_exam_card_stats_and_csv_roundtrip(isolated_db):
    today = date(2026, 11, 26)
    exam_id = isolated_db.add_exam("Machine Learning", datetime(2026, 12, 5, 8, 0))
    deck_id = isolated_db.add_deck("Chương 1", exam_id=exam_id)
    c1 = isolated_db.add_card(deck_id, "Overfitting là gì?", "Học vẹt dữ liệu train", today=today)
    isolated_db.add_card(deck_id, "Underfitting là gì?", "Chưa học đủ đặc trưng", today=today)

    # Ôn xong 1 thẻ -> còn 1 thẻ chưa thuộc & 1 thẻ đến hạn
    st_new, next_d = review(isolated_db.get_card(c1).to_state(), Rating.GOOD, today)
    isolated_db.save_review(c1, st_new, next_d, rating=Rating.GOOD, today=today)

    ex_stats = isolated_db.get_exam_card_stats(exam_id, today=today)
    assert ex_stats == {"total": 2, "unlearned": 1, "due": 1}

    # Export CSV -> xóa sạch DB -> Import lại vẫn giữ nguyên kỳ thi, deck và tiến độ SM-2
    exported = backup.export_cards_csv(user_id=1)
    isolated_db.delete_deck(deck_id)
    isolated_db.delete_exam(exam_id)
    assert isolated_db.list_decks(today=today) == []

    res = backup.import_cards_csv(exported, user_id=1)
    assert res.added == 2
    assert res.skipped_duplicates == 0

    # Import lần 2 không tạo thẻ trùng
    res_dup = backup.import_cards_csv(exported, user_id=1)
    assert res_dup.added == 0
    assert res_dup.skipped_duplicates == 2

    restored_decks = isolated_db.list_decks(today=today)
    assert len(restored_decks) == 1
    assert restored_decks[0].exam_name == "Machine Learning"
    assert restored_decks[0].due_count == 1