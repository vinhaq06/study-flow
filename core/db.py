import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from core.models import Card, Deck, Exam
from core.sm2 import SM2State

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "study.db"
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
IS_PG = DATABASE_URL.startswith(("postgres://", "postgresql://"))

if IS_PG:
    import psycopg2
    import psycopg2.extras


class _DBCursor:
    """Adapter thống nhất cú pháp giữa SQLite (?) và PostgreSQL (%s)."""

    def __init__(self, cur: Any, is_pg: bool):
        self._cur = cur
        self._is_pg = is_pg
        self.lastrowid: int | None = getattr(cur, "lastrowid", None)

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()


class _DBConnection:
    def __init__(self, raw_conn: Any, is_pg: bool):
        self._conn = raw_conn
        self._is_pg = is_pg

    def execute(self, sql: str, params: tuple | list = ()) -> _DBCursor:
        if not self._is_pg:
            cur = self._conn.execute(sql, params)
            return _DBCursor(cur, False)

        pg_sql = sql.replace("?", "%s")
        is_insert = pg_sql.lstrip().upper().startswith("INSERT INTO")
        if is_insert and "RETURNING" not in pg_sql.upper() and "ON CONFLICT" not in pg_sql.upper():
            pg_sql = pg_sql.rstrip().rstrip(";") + " RETURNING id"

        cur = self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(pg_sql, params)
        wrapped = _DBCursor(cur, True)
        if is_insert and "RETURNING id" in pg_sql:
            row = cur.fetchone()
            if row:
                wrapped.lastrowid = row["id"]
        return wrapped

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            self.rollback()
        else:
            self.commit()


def get_connection() -> _DBConnection:
    if IS_PG:
        url = DATABASE_URL.replace("postgres://", "postgresql://", 1)
        conn = psycopg2.connect(url)
        return _DBConnection(conn, True)

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return _DBConnection(conn, False)


SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS exams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    exam_datetime TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    exam_id INTEGER REFERENCES exams(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    deck_id INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    front TEXT NOT NULL,
    back TEXT NOT NULL,
    image_path TEXT,
    next_review TEXT NOT NULL DEFAULT (date('now')),
    interval INTEGER NOT NULL DEFAULT 0,
    ease REAL NOT NULL DEFAULT 2.5,
    repetitions INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS review_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    card_id INTEGER NOT NULL,
    deck_id INTEGER NOT NULL,
    rating INTEGER,
    reviewed_on TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS api_usage (
    day TEXT NOT NULL,
    model TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, model)
);

CREATE TABLE IF NOT EXISTS user_ai_usage (
    user_id INTEGER NOT NULL,
    day TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
);
"""

PG_SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS exams (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        exam_datetime TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS decks (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        exam_id INTEGER REFERENCES exams(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cards (
        id SERIAL PRIMARY KEY,
        deck_id INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
        front TEXT NOT NULL,
        back TEXT NOT NULL,
        image_path TEXT,
        next_review TEXT NOT NULL DEFAULT CURRENT_DATE::text,
        interval INTEGER NOT NULL DEFAULT 0,
        ease DOUBLE PRECISION NOT NULL DEFAULT 2.5,
        repetitions INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS review_logs (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL,
        card_id INTEGER NOT NULL,
        deck_id INTEGER NOT NULL,
        rating INTEGER,
        reviewed_on TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS api_usage (
        day TEXT NOT NULL,
        model TEXT NOT NULL,
        count INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (day, model)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_ai_usage (
        user_id INTEGER NOT NULL,
        day TEXT NOT NULL,
        count INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, day)
    )
    """,
]


def init_db() -> None:
    with closing(get_connection()) as conn, conn:
        if IS_PG:
            for stmt in PG_SCHEMA:
                conn.execute(stmt)
            return

        conn._conn.executescript(SQLITE_SCHEMA)
        card_cols = {r["name"] for r in conn.execute("PRAGMA table_info(cards)").fetchall()}
        if "image_path" not in card_cols:
            conn.execute("ALTER TABLE cards ADD COLUMN image_path TEXT")

        for tbl in ("exams", "decks", "review_logs"):
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
            if "user_id" not in cols:
                conn.execute(f"ALTER TABLE {tbl} ADD COLUMN user_id INTEGER")


# ---------------------------------------------------------------- Users & Auth
def _hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        salt, _ = stored.split("$", 1)
    except ValueError:
        return False
    return hmac.compare_digest(_hash_password(password, salt), stored)


def create_user(username: str, password: str) -> dict:
    clean_user = username.strip().lower()
    if len(clean_user) < 3:
        raise ValueError("Tên đăng nhập phải có ít nhất 3 ký tự.")
    if len(password) < 8:
        raise ValueError("Mật khẩu phải có ít nhất 8 ký tự.")

    with closing(get_connection()) as conn, conn:
        exists = conn.execute("SELECT id FROM users WHERE username = ?", (clean_user,)).fetchone()
        if exists:
            raise ValueError("Tên đăng nhập này đã tồn tại.")

        user_count = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
        cur = conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (clean_user, _hash_password(password)),
        )
        uid = cur.lastrowid

        # Nếu là tài khoản đầu tiên trên máy local, tự nhận toàn bộ dữ liệu cũ chưa có chủ
        if int(user_count) == 0:
            conn.execute("UPDATE exams SET user_id = ? WHERE user_id IS NULL", (uid,))
            conn.execute("UPDATE decks SET user_id = ? WHERE user_id IS NULL", (uid,))
            conn.execute("UPDATE review_logs SET user_id = ? WHERE user_id IS NULL", (uid,))

    return {"id": uid, "username": clean_user}


def authenticate_user(username: str, password: str) -> dict | None:
    clean_user = username.strip().lower()
    with closing(get_connection()) as conn:
        row = conn.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?", (clean_user,)
        ).fetchone()
    if not row or not _verify_password(password, row["password_hash"]):
        return None
    return {"id": row["id"], "username": row["username"]}


def get_user_by_id(user_id: int) -> dict | None:
    with closing(get_connection()) as conn:
        row = conn.execute("SELECT id, username FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"id": row["id"], "username": row["username"]} if row else None


# ---------------------------------------------------------------- Exams
def add_exam(name: str, exam_datetime: datetime, user_id: int = 1) -> int:
    with closing(get_connection()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO exams (user_id, name, exam_datetime) VALUES (?, ?, ?)",
            (user_id, name.strip(), exam_datetime.isoformat(timespec="minutes")),
        )
        return cur.lastrowid


def list_exams(user_id: int = 1) -> list[Exam]:
    with closing(get_connection()) as conn:
        rows = conn.execute(
            "SELECT id, name, exam_datetime FROM exams WHERE user_id = ? ORDER BY exam_datetime ASC",
            (user_id,),
        ).fetchall()
    return [Exam(r["id"], r["name"], datetime.fromisoformat(r["exam_datetime"])) for r in rows]


def delete_exam(exam_id: int, user_id: int = 1) -> None:
    with closing(get_connection()) as conn, conn:
        conn.execute("DELETE FROM exams WHERE id = ? AND user_id = ?", (exam_id, user_id))


# ---------------------------------------------------------------- Decks
def add_deck(name: str, exam_id: int | None = None, user_id: int = 1) -> int:
    name = name.strip()
    if not name:
        raise ValueError("Tên deck không được để trống.")
    with closing(get_connection()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO decks (user_id, name, exam_id) VALUES (?, ?, ?)",
            (user_id, name, exam_id),
        )
        return cur.lastrowid


def list_decks(today: date | None = None, user_id: int = 1) -> list[Deck]:
    today = today or date.today()
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT d.id, d.name, d.exam_id, e.name AS exam_name,
                   (SELECT COUNT(*) FROM cards c WHERE c.deck_id = d.id) AS card_count,
                   (SELECT COUNT(*) FROM cards c WHERE c.deck_id = d.id AND c.next_review <= ?) AS due_count
            FROM decks d
            LEFT JOIN exams e ON e.id = d.exam_id
            WHERE d.user_id = ?
            ORDER BY (e.exam_datetime IS NULL), e.exam_datetime, d.name
            """,
            (today.isoformat(), user_id),
        ).fetchall()
    return [
        Deck(r["id"], r["name"], r["exam_id"], r["exam_name"], r["card_count"], r["due_count"])
        for r in rows
    ]


def deck_belongs_to_user(deck_id: int, user_id: int) -> bool:
    with closing(get_connection()) as conn:
        row = conn.execute(
            "SELECT id FROM decks WHERE id = ? AND user_id = ?", (deck_id, user_id)
        ).fetchone()
    return row is not None


def delete_deck(deck_id: int, user_id: int = 1) -> None:
    with closing(get_connection()) as conn, conn:
        conn.execute("DELETE FROM decks WHERE id = ? AND user_id = ?", (deck_id, user_id))

def update_deck(deck_id: int, name: str, exam_id: int | None = None, user_id: int = 1) -> None:
    name = name.strip()
    if not name:
        raise ValueError("Tên bộ thẻ không được để trống.")
    with closing(get_connection()) as conn, conn:
        if exam_id is not None:
            conn.execute(
                "UPDATE decks SET name = ?, exam_id = ? WHERE id = ? AND user_id = ?",
                (name, exam_id, deck_id, user_id),
            )
        else:
            conn.execute(
                "UPDATE decks SET name = ? WHERE id = ? AND user_id = ?",
                (name, deck_id, user_id),
            )


# ---------------------------------------------------------------- Cards
def _row_to_card(r: Any) -> Card:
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


def get_card(card_id: int, user_id: int = 1) -> Card | None:
    with closing(get_connection()) as conn:
        row = conn.execute(
            """
            SELECT c.* FROM cards c
            JOIN decks d ON d.id = c.deck_id
            WHERE c.id = ? AND d.user_id = ?
            """,
            (card_id, user_id),
        ).fetchone()
    return _row_to_card(row) if row else None


def list_cards(deck_id: int, user_id: int = 1) -> list[Card]:
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT c.* FROM cards c
            JOIN decks d ON d.id = c.deck_id
            WHERE c.deck_id = ? AND d.user_id = ?
            ORDER BY c.id
            """,
            (deck_id, user_id),
        ).fetchall()
    return [_row_to_card(r) for r in rows]


def update_card(card_id: int, front: str, back: str, user_id: int = 1) -> None:
    front, back = front.strip(), back.strip()
    if not front or not back:
        raise ValueError("Thẻ cần có cả mặt trước và mặt sau.")
    with closing(get_connection()) as conn, conn:
        conn.execute(
            """
            UPDATE cards SET front = ?, back = ?
            WHERE id = ? AND deck_id IN (SELECT id FROM decks WHERE user_id = ?)
            """,
            (front, back, card_id, user_id),
        )


def delete_card(card_id: int, user_id: int = 1) -> None:
    with closing(get_connection()) as conn, conn:
        conn.execute(
            """
            DELETE FROM cards
            WHERE id = ? AND deck_id IN (SELECT id FROM decks WHERE user_id = ?)
            """,
            (card_id, user_id),
        )


def get_due_cards(deck_id: int | None = None, today: date | None = None, user_id: int = 1) -> list[Card]:
    today = today or date.today()
    sql = """
        SELECT c.* FROM cards c
        JOIN decks d ON d.id = c.deck_id
        WHERE d.user_id = ? AND c.next_review <= ?
    """
    params: list = [user_id, today.isoformat()]
    if deck_id is not None:
        sql += " AND c.deck_id = ?"
        params.append(deck_id)
    sql += " ORDER BY c.next_review, c.id"
    with closing(get_connection()) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_row_to_card(r) for r in rows]


def save_review(
    card_id: int,
    state: SM2State,
    next_review: date,
    rating: int | None = None,
    today: date | None = None,
    user_id: int = 1,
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
                "INSERT INTO review_logs (user_id, card_id, deck_id, rating, reviewed_on) VALUES (?, ?, ?, ?, ?)",
                (user_id, card_id, row["deck_id"], int(rating) if rating is not None else None, today.isoformat()),
            )


# ---------------------------------------------------------------- Stats & Dashboard
def get_exam_card_stats(exam_id: int, today: date | None = None, user_id: int = 1) -> dict[str, int]:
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
            WHERE d.exam_id = ? AND d.user_id = ?
            """,
            (today.isoformat(), exam_id, user_id),
        ).fetchone()
    return {
        "total": int(row["total"]),
        "unlearned": int(row["unlearned"]),
        "due": int(row["due"]),
    }


def get_review_counts_by_day(
    days: int = 14, today: date | None = None, user_id: int = 1
) -> list[tuple[date, int]]:
    today = today or date.today()
    start = today - timedelta(days=days - 1)
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT reviewed_on, COUNT(*) AS cnt
            FROM review_logs
            WHERE user_id = ? AND reviewed_on BETWEEN ? AND ?
            GROUP BY reviewed_on
            """,
            (user_id, start.isoformat(), today.isoformat()),
        ).fetchall()
    by_day = {r["reviewed_on"]: int(r["cnt"]) for r in rows}
    return [
        (start + timedelta(days=i), by_day.get((start + timedelta(days=i)).isoformat(), 0))
        for i in range(days)
    ]


def get_study_streak(today: date | None = None, user_id: int = 1) -> int:
    today = today or date.today()
    with closing(get_connection()) as conn:
        rows = conn.execute(
            "SELECT DISTINCT reviewed_on FROM review_logs WHERE user_id = ? ORDER BY reviewed_on DESC",
            (user_id,),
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


def get_overview_stats(today: date | None = None, user_id: int = 1) -> dict[str, int]:
    today = today or date.today()
    with closing(get_connection()) as conn:
        total_cards = conn.execute(
            "SELECT COUNT(*) AS cnt FROM cards c JOIN decks d ON d.id = c.deck_id WHERE d.user_id = ?",
            (user_id,),
        ).fetchone()["cnt"]
        mastered_cards = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM cards c
            JOIN decks d ON d.id = c.deck_id
            WHERE d.user_id = ? AND c.repetitions >= 2 AND c.interval >= 6
            """,
            (user_id,),
        ).fetchone()["cnt"]
        due_today = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM cards c
            JOIN decks d ON d.id = c.deck_id
            WHERE d.user_id = ? AND c.next_review <= ?
            """,
            (user_id, today.isoformat()),
        ).fetchone()["cnt"]
        reviewed_today = conn.execute(
            "SELECT COUNT(*) AS cnt FROM review_logs WHERE user_id = ? AND reviewed_on = ?",
            (user_id, today.isoformat()),
        ).fetchone()["cnt"]
    return {
        "total_cards": int(total_cards),
        "mastered_cards": int(mastered_cards),
        "due_today": int(due_today),
        "reviewed_today": int(reviewed_today),
        "streak": get_study_streak(today, user_id=user_id),
    }


# ---------------------------------------------------------------- Usage & Quota
def record_usage(model: str, today: date | None = None) -> None:
    day = (today or date.today()).isoformat()
    with closing(get_connection()) as conn, conn:
        conn.execute(
            """INSERT INTO api_usage (day, model, count) VALUES (?, ?, 1)
               ON CONFLICT(day, model) DO UPDATE SET count = api_usage.count + 1""",
            (day, model),
        )


def get_usage(today: date | None = None) -> dict[str, int]:
    day = (today or date.today()).isoformat()
    with closing(get_connection()) as conn:
        rows = conn.execute("SELECT model, count FROM api_usage WHERE day = ?", (day,)).fetchall()
    return {r["model"]: r["count"] for r in rows}

_QUOTA_LOCK = threading.Lock()

def check_and_increment_user_ai_quota(
    user_id: int, daily_limit: int = 30, today: date | None = None
) -> tuple[bool, int]:
    """Kiểm tra và cộng 1 lượt gọi AI trong ngày của user một cách nguyên tử (thread-safe & multi-worker safe)."""
    day = (today or date.today()).isoformat()
    with _QUOTA_LOCK, closing(get_connection()) as conn, conn:
        if not IS_PG:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT count FROM user_ai_usage WHERE user_id = ? AND day = ?", (user_id, day)
            ).fetchone()
            used = int(row["count"]) if row else 0
            if used >= daily_limit:
                return False, used
            conn.execute(
                """INSERT INTO user_ai_usage (user_id, day, count) VALUES (?, ?, 1)
                   ON CONFLICT(user_id, day) DO UPDATE SET count = user_ai_usage.count + 1""",
                (user_id, day),
            )
            return True, used + 1

        # PostgreSQL: khóa dòng qua SELECT ... FOR UPDATE (hoặc atomic UPSERT có điều kiện)
        if daily_limit <= 0:
            return False, 0
        row = conn.execute(
            """INSERT INTO user_ai_usage (user_id, day, count) VALUES (?, ?, 1)
               ON CONFLICT (user_id, day) DO UPDATE
               SET count = user_ai_usage.count + 1
               WHERE user_ai_usage.count < ?
               RETURNING count""",
            (user_id, day, daily_limit),
        ).fetchone()
        if row:
            return True, int(row["count"])
        cur = conn.execute(
            "SELECT count FROM user_ai_usage WHERE user_id = ? AND day = ?", (user_id, day)
        ).fetchone()
        return False, int(cur["count"]) if cur else daily_limit