import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from core.models import Exam

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "study.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS exams (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    exam_datetime TEXT NOT NULL            -- chuỗi ISO, ví dụ 2026-11-23T07:30
);

CREATE TABLE IF NOT EXISTS decks (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    name    TEXT NOT NULL,
    exam_id INTEGER REFERENCES exams(id) ON DELETE SET NULL   -- deck có thể không thuộc kỳ thi nào
);

CREATE TABLE IF NOT EXISTS cards (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    deck_id      INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    front        TEXT NOT NULL,
    back         TEXT NOT NULL,
    next_review  TEXT NOT NULL DEFAULT (date('now')),
    interval     INTEGER NOT NULL DEFAULT 0,      -- số ngày (SM-2)
    ease         REAL NOT NULL DEFAULT 2.5,       -- hệ số dễ (SM-2)
    repetitions  INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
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
    with closing(get_connection()) as conn, conn:
        conn.execute("DELETE FROM exams WHERE id = ?", (exam_id,))