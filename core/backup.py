import csv
import io
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime

from core.db import get_connection

CSV_COLUMNS = [
    "exam_name",
    "exam_datetime",
    "deck_name",
    "front",
    "back",
    "image_path",
    "next_review",
    "interval",
    "ease",
    "repetitions",
]


@dataclass
class ImportResult:
    added: int
    skipped_duplicates: int
    skipped_invalid: int


def export_cards_csv(user_id: int = 1) -> str:
    """Xuất toàn bộ thẻ của user kèm deck, kỳ thi và lịch sử SM-2 ra chuỗi CSV (UTF-8 BOM)."""
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS)
    writer.writeheader()

    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT
                e.name AS exam_name,
                e.exam_datetime AS exam_datetime,
                d.name AS deck_name,
                c.front,
                c.back,
                c.image_path,
                c.next_review,
                c.interval,
                c.ease,
                c.repetitions
            FROM cards c
            JOIN decks d ON d.id = c.deck_id
            LEFT JOIN exams e ON e.id = d.exam_id
            WHERE d.user_id = ?
            ORDER BY COALESCE(e.name, ''), d.name, c.id
            """,
            (user_id,),
        ).fetchall()

    for r in rows:
        writer.writerow(
            {
                "exam_name": r["exam_name"] or "",
                "exam_datetime": r["exam_datetime"] or "",
                "deck_name": r["deck_name"],
                "front": r["front"],
                "back": r["back"],
                "image_path": r["image_path"] or "",
                "next_review": r["next_review"],
                "interval": r["interval"],
                "ease": r["ease"],
                "repetitions": r["repetitions"],
            }
        )
    return buf.getvalue()


def import_cards_csv(csv_text: str, default_deck: str = "Imported", user_id: int = 1) -> ImportResult:
    """Nhập thẻ từ CSV cho user. Tự tạo kỳ thi/deck nếu chưa tồn tại và bỏ qua thẻ trùng."""
    clean_text = csv_text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(clean_text))
    if not reader.fieldnames or "front" not in reader.fieldnames or "back" not in reader.fieldnames:
        raise ValueError("File CSV thiếu cột bắt buộc 'front' hoặc 'back'.")

    added = duplicates = invalid = 0
    today_iso = date.today().isoformat()

    with closing(get_connection()) as conn, conn:
        exams_by_name = {
            r["name"].strip().lower(): r["id"]
            for r in conn.execute("SELECT id, name FROM exams WHERE user_id = ?", (user_id,)).fetchall()
        }
        decks_by_key = {
            (r["exam_id"], r["name"].strip().lower()): r["id"]
            for r in conn.execute("SELECT id, name, exam_id FROM decks WHERE user_id = ?", (user_id,)).fetchall()
        }
        existing_cards = {
            (r["deck_id"], r["front"].strip().lower())
            for r in conn.execute(
                """
                SELECT c.deck_id, c.front
                FROM cards c
                JOIN decks d ON d.id = c.deck_id
                WHERE d.user_id = ?
                """,
                (user_id,),
            ).fetchall()
        }

        for row in reader:
            front = (row.get("front") or "").strip()
            back = (row.get("back") or "").strip()
            if not front or not back:
                invalid += 1
                continue

            exam_name = (row.get("exam_name") or "").strip()
            exam_dt_raw = (row.get("exam_datetime") or "").strip()
            exam_id: int | None = None
            if exam_name:
                ex_key = exam_name.lower()
                if ex_key in exams_by_name:
                    exam_id = exams_by_name[ex_key]
                else:
                    try:
                        dt_iso = datetime.fromisoformat(exam_dt_raw).isoformat(timespec="minutes")
                    except ValueError:
                        dt_iso = f"{date.today().year}-12-31T08:00"
                    cur = conn.execute(
                        "INSERT INTO exams (user_id, name, exam_datetime) VALUES (?, ?, ?) RETURNING id",
                        (user_id, exam_name, dt_iso),
                    )
                    exam_id = cur.fetchone()["id"]
                    exams_by_name[ex_key] = exam_id

            deck_name = (row.get("deck_name") or "").strip() or default_deck
            d_key = (exam_id, deck_name.lower())
            if d_key in decks_by_key:
                deck_id = decks_by_key[d_key]
            else:
                cur = conn.execute(
                    "INSERT INTO decks (user_id, name, exam_id) VALUES (?, ?, ?) RETURNING id",
                    (user_id, deck_name, exam_id),
                )
                deck_id = cur.fetchone()["id"]
                decks_by_key[d_key] = deck_id

            card_key = (deck_id, front.lower())
            if card_key in existing_cards:
                duplicates += 1
                continue

            next_rev = (row.get("next_review") or "").strip() or today_iso
            try:
                date.fromisoformat(next_rev)
            except ValueError:
                next_rev = today_iso

            try:
                interval = max(0, int(row.get("interval") or 0))
            except ValueError:
                interval = 0
            try:
                ease = max(1.3, float(row.get("ease") or 2.5))
            except ValueError:
                ease = 2.5
            try:
                repetitions = max(0, int(row.get("repetitions") or 0))
            except ValueError:
                repetitions = 0

            image_path = (row.get("image_path") or "").strip() or None

            conn.execute(
                """
                INSERT INTO cards (deck_id, front, back, image_path, next_review, interval, ease, repetitions)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (deck_id, front, back, image_path, next_rev, interval, ease, repetitions),
            )
            existing_cards.add(card_key)
            added += 1

    return ImportResult(added=added, skipped_duplicates=duplicates, skipped_invalid=invalid)