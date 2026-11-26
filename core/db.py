import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from core.models import Card, Deck, Exam
from core.sm2 import SM2State

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "study.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS exams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    exam_datetime TEXT NOT NULL -- chuỗi ISO, ví dụ 2026-11-23T07:30
);

CREATE TABLE IF NOT EXISTS decks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    exam_id INTEGER REFERENCES exams(id) ON DELETE SET NULL -- deck có thể không thuộc kỳ thi nào
);

CREATE TABLE IF NOT EXISTS cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    deck_id INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    front TEXT NOT NULL,
    back TEXT NOT NULL,
    image_path TEXT,
    next_review TEXT NOT NULL DEFAULT (date('now')),
    interval INTEGER NOT NULL DEFAULT 0, -- số ngày (SM-2)
    ease REAL NOT NULL DEFAULT 2.5, -- hệ số dễ (SM-2)
    repetitions INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS review_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    card_id INTEGER NOT NULL,
    deck_id INTEGER NOT NULL,
    rating INTEGER,
    reviewed_on TEXT NOT NULL -- chuỗi ISO YYYY-MM-DD
);

CREATE TABLE IF NOT EXISTS api_usage (
    day TEXT NOT NULL,
    model TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, model)
);
"""


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with closing(get_connection()) as conn, conn:
        conn.executescript(SCHEMA)
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(cards)").fetchall()}
        if "image_path" not in cols:
            conn.execute("ALTER TABLE cards ADD COLUMN image_path TEXT")


# ---------------------------------------------------------------- Exams
def add_exam(name: str, exam_datetime: datetime) -> int:
    with closing(get_connection()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO exams (name, exam_datetime) VALUES (?, ?)",
            (name.strip(), exam_datetime.isoformat(timespec="minutes")),
        )
        return cur.lastrowid


def list_exams() -> list[Exam]:
    with closing(get_connection()) as conn:
        rows = conn.execute(
            "SELECT id, name, exam_datetime FROM exams ORDER BY exam_datetime ASC"
        ).fetchall()
    return [
        Exam(r["id"], r["name"], datetime.fromisoformat(r["exam_datetime"]))
        for r in rows
    ]


def delete_exam(exam_id: int) -> None:
    """Xóa kỳ thi. Các deck thuộc kỳ thi đó được giữ lại (exam_id thành NULL)."""
    with closing(get_connection()) as conn, conn:
        conn.execute("DELETE FROM exams WHERE id = ?", (exam_id,))


# ---------------------------------------------------------------- Decks
def add_deck(name: str, exam_id: int | None = None) -> int:
    name = name.strip()
    if not name:
        raise ValueError("Tên deck không được để trống.")
    with closing(get_connection()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO decks (name, exam_id) VALUES (?, ?)", (name, exam_id)
        )
        return cur.lastrowid


def list_decks(today: date | None = None) -> list[Deck]:
    """Deck kèm tên kỳ thi, số thẻ và số thẻ đến hạn. Deck của kỳ thi gần nhất lên đầu."""
    today = today or date.today()
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT d.id, d.name, d.exam_id, e.name AS exam_name,
                   (SELECT COUNT(*) FROM cards c WHERE c.deck_id = d.id) AS card_count,
                   (SELECT COUNT(*) FROM cards c WHERE c.deck_id = d.id AND c.next_review <= ?) AS due_count
            FROM decks d
            LEFT JOIN exams e ON e.id = d.exam_id
            ORDER BY (e.exam_datetime IS NULL), e.exam_datetime, d.name
            """,
            (today.isoformat(),),
        ).fetchall()
    return [
        Deck(r["id"], r["name"], r["exam_id"], r["exam_name"], r["card_count"], r["due_count"])
        for r in rows
    ]


def delete_deck(deck_id: int) -> None:
    """Xóa deck và toàn bộ thẻ trong đó (ON DELETE CASCADE)."""
    with closing(get_connection()) as conn, conn:
        conn.execute("DELETE FROM decks WHERE id = ?", (deck_id,))


# ---------------------------------------------------------------- Cards
def _row_to_card(r: sqlite3.Row) -> Card:
    img = r["image_path"] if "image_path" in r.keys() else None
    return Card(
        id=r["id"],
        deck_id=r["deck_id"],
        front=r["front"],
        back=r["back"],
        next_review=date.fromisoformat(r["next_review"]),
        interval=r["interval"],
        ease=r["ease"],
        repetitions=r["repetitions"],
        image_path=img,
    )


def add_card(
    deck_id: int,
    front: str,
    back: str,
    today: date | None = None,
    image_path: str | None = None,
) -> int:
    front, back = front.strip(), back.strip()
    if not front or not back:
        raise ValueError("Thẻ cần có cả mặt trước và mặt sau.")
    today = today or date.today()
    clean_img = image_path.strip() if image_path and image_path.strip() else None
    with closing(get_connection()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO cards (deck_id, front, back, image_path, next_review) VALUES (?, ?, ?, ?, ?)",
            (deck_id, front, back, clean_img, today.isoformat()),
        )
        return cur.lastrowid


def get_card(card_id: int) -> Card | None:
    with closing(get_connection()) as conn:
        row = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
    return _row_to_card(row) if row else None


def list_cards(deck_id: int) -> list[Card]:
    with closing(get_connection()) as conn:
        rows = conn.execute(
            "SELECT * FROM cards WHERE deck_id = ? ORDER BY id", (deck_id,)
        ).fetchall()
    return [_row_to_card(r) for r in rows]


def update_card(card_id: int, front: str, back: str) -> None:
    front, back = front.strip(), back.strip()
    if not front or not back:
        raise ValueError("Thẻ cần có cả mặt trước và mặt sau.")
    with closing(get_connection()) as conn, conn:
        conn.execute(
            "UPDATE cards SET front = ?, back = ? WHERE id = ?", (front, back, card_id)
        )


def delete_card(card_id: int) -> None:
    with closing(get_connection()) as conn, conn:
        conn.execute("DELETE FROM cards WHERE id = ?", (card_id,))


def get_due_cards(deck_id: int | None = None, today: date | None = None) -> list[Card]:
    """Thẻ đến hạn (next_review <= hôm nay). deck_id=None nghĩa là mọi deck."""
    today = today or date.today()
    sql = "SELECT * FROM cards WHERE next_review <= ?"
    params: list = [today.isoformat()]
    if deck_id is not None:
        sql += " AND deck_id = ?"
        params.append(deck_id)
    sql += " ORDER BY next_review, id"
    with closing(get_connection()) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_row_to_card(r) for r in rows]


def count_due(deck_id: int | None = None, today: date | None = None) -> int:
    today = today or date.today()
    sql = "SELECT COUNT(*) FROM cards WHERE next_review <= ?"
    params: list = [today.isoformat()]
    if deck_id is not None:
        sql += " AND deck_id = ?"
        params.append(deck_id)
    with closing(get_connection()) as conn:
        return conn.execute(sql, params).fetchone()[0]


def save_review(
    card_id: int,
    state: SM2State,
    next_review: date,
    rating: int | None = None,
    today: date | None = None,
) -> None:
    today = today or date.today()
    with closing(get_connection()) as conn, conn:
        row = conn.execute("SELECT deck_id FROM cards WHERE id = ?", (card_id,)).fetchone()
        conn.execute(
            """UPDATE cards
               SET repetitions = ?, interval = ?, ease = ?, next_review = ?
               WHERE id = ?""",
            (state.repetitions, state.interval, state.ease, next_review.isoformat(), card_id),
        )
        if row is not None:
            conn.execute(
                "INSERT INTO review_logs (card_id, deck_id, rating, reviewed_on) VALUES (?, ?, ?, ?)",
                (card_id, row["deck_id"], int(rating) if rating is not None else None, today.isoformat()),
            )


# ---------------------------------------------------------------- Stats & Dashboard
def get_exam_card_stats(exam_id: int, today: date | None = None) -> dict[str, int]:
    """Thống kê thẻ của một kỳ thi: tổng thẻ, chưa thuộc (repetitions == 0), và đến hạn hôm nay."""
    today = today or date.today()
    with closing(get_connection()) as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(c.id) AS total,
                COALESCE(SUM(CASE WHEN c.repetitions = 0 THEN 1 ELSE 0 END), 0) AS unlearned,
                COALESCE(SUM(CASE WHEN c.next_review <= ? THEN 1 ELSE 0 END), 0) AS due
            FROM decks d
            LEFT JOIN cards c ON c.deck_id = d.id
            WHERE d.exam_id = ?
            """,
            (today.isoformat(), exam_id),
        ).fetchone()
    return {
        "total": int(row["total"]),
        "unlearned": int(row["unlearned"]),
        "due": int(row["due"]),
    }


def get_review_counts_by_day(days: int = 14, today: date | None = None) -> list[tuple[date, int]]:
    """Trả về danh sách (ngày, số lượt ôn) của `days` ngày gần nhất, đủ cả ngày nghỉ (0 lượt)."""
    today = today or date.today()
    start = today - timedelta(days=days - 1)
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT reviewed_on, COUNT(*) AS cnt
            FROM review_logs
            WHERE reviewed_on BETWEEN ? AND ?
            GROUP BY reviewed_on
            """,
            (start.isoformat(), today.isoformat()),
        ).fetchall()
    by_day = {r["reviewed_on"]: int(r["cnt"]) for r in rows}
    return [
        (start + timedelta(days=i), by_day.get((start + timedelta(days=i)).isoformat(), 0))
        for i in range(days)
    ]


def get_study_streak(today: date | None = None) -> int:
    """Tính chuỗi ngày học liên tiếp (streak). Nếu hôm nay chưa học nhưng hôm qua có học thì vẫn giữ chuỗi."""
    today = today or date.today()
    with closing(get_connection()) as conn:
        rows = conn.execute(
            "SELECT DISTINCT reviewed_on FROM review_logs ORDER BY reviewed_on DESC"
        ).fetchall()
    studied_days = {date.fromisoformat(r["reviewed_on"]) for r in rows}
    if not studied_days:
        return 0

    cursor = today if today in studied_days else today - timedelta(days=1)
    if cursor not in studied_days:
        return 0

    streak = 0
    while cursor in studied_days:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def get_overview_stats(today: date | None = None) -> dict[str, int]:
    today = today or date.today()
    with closing(get_connection()) as conn:
        total_cards = conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
        mastered_cards = conn.execute(
            "SELECT COUNT(*) FROM cards WHERE repetitions >= 2 AND interval >= 6"
        ).fetchone()[0]
        due_today = conn.execute(
            "SELECT COUNT(*) FROM cards WHERE next_review <= ?", (today.isoformat(),)
        ).fetchone()[0]
        reviewed_today = conn.execute(
            "SELECT COUNT(*) FROM review_logs WHERE reviewed_on = ?", (today.isoformat(),)
        ).fetchone()[0]
    return {
        "total_cards": int(total_cards),
        "mastered_cards": int(mastered_cards),
        "due_today": int(due_today),
        "reviewed_today": int(reviewed_today),
        "streak": get_study_streak(today),
    }


# ---------------------------------------------------------------- Usage
def record_usage(model: str, today: date | None = None) -> None:
    """Cộng 1 vào số lần gọi API của model trong ngày."""
    day = (today or date.today()).isoformat()
    with closing(get_connection()) as conn, conn:
        conn.execute(
            """INSERT INTO api_usage (day, model, count) VALUES (?, ?, 1)
               ON CONFLICT(day, model) DO UPDATE SET count = count + 1""",
            (day, model),
        )


def get_usage(today: date | None = None) -> dict[str, int]:
    """Số lần gọi API hôm nay, theo từng model."""
    day = (today or date.today()).isoformat()
    with closing(get_connection()) as conn:
        rows = conn.execute(
            "SELECT model, count FROM api_usage WHERE day = ?", (day,)
        ).fetchall()
    return {r["model"]: r["count"] for r in rows}