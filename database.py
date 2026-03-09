"""
Database layer using SQLite — no installation required, built into Python.
Data is stored in attendance_bot.db in the same folder as the bot.
"""

import sqlite3
import os
import logging

logger = logging.getLogger(__name__)

DB_PATH = os.environ.get("DB_PATH", "attendance_bot.db")


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row           # rows behave like dicts
    conn.execute("PRAGMA foreign_keys = ON")  # enforce FK constraints
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id INTEGER UNIQUE NOT NULL,
    name        TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS subjects (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id                 INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    subject_name            TEXT    NOT NULL,
    min_required_percentage REAL    NOT NULL DEFAULT 75.0
);

CREATE TABLE IF NOT EXISTS attendance_summary (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id       INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    total_classes    INTEGER NOT NULL DEFAULT 0,
    attended_classes INTEGER NOT NULL DEFAULT 0
);
"""


class Database:
    def init_db(self):
        with _get_conn() as conn:
            conn.executescript(SCHEMA)
        logger.info(f"SQLite database ready at: {os.path.abspath(DB_PATH)}")

    # ── Users ──────────────────────────────────────────────────────────────

    def get_or_create_user(self, telegram_id: int, name: str) -> int:
        with _get_conn() as conn:
            row = conn.execute(
                "SELECT id FROM users WHERE telegram_id = ?", (telegram_id,)
            ).fetchone()
            if row:
                return row["id"]
            cur = conn.execute(
                "INSERT INTO users (telegram_id, name) VALUES (?, ?)",
                (telegram_id, name)
            )
            return cur.lastrowid

    # ── Subjects ───────────────────────────────────────────────────────────

    def add_subject(self, user_id: int, subject_name: str, min_pct: float = 75.0) -> int:
        with _get_conn() as conn:
            cur = conn.execute(
                "INSERT INTO subjects (user_id, subject_name, min_required_percentage) VALUES (?, ?, ?)",
                (user_id, subject_name, min_pct)
            )
            subject_id = cur.lastrowid
            conn.execute(
                "INSERT INTO attendance_summary (subject_id) VALUES (?)",
                (subject_id,)
            )
            return subject_id

    def get_subjects(self, user_id: int) -> list:
        with _get_conn() as conn:
            rows = conn.execute(
                """
                SELECT s.id, s.subject_name, s.min_required_percentage,
                       a.total_classes, a.attended_classes
                FROM subjects s
                JOIN attendance_summary a ON a.subject_id = s.id
                WHERE s.user_id = ?
                ORDER BY s.id
                """,
                (user_id,)
            ).fetchall()
            return [dict(r) for r in rows]

    def get_subject_by_id(self, subject_id: int) -> dict:
        with _get_conn() as conn:
            row = conn.execute(
                """
                SELECT s.id, s.subject_name, s.min_required_percentage,
                       a.total_classes, a.attended_classes
                FROM subjects s
                JOIN attendance_summary a ON a.subject_id = s.id
                WHERE s.id = ?
                """,
                (subject_id,)
            ).fetchone()
            return dict(row)

    def delete_subject(self, subject_id: int):
        with _get_conn() as conn:
            conn.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))

    # ── Attendance mutations ───────────────────────────────────────────────

    def increment_total(self, subject_id: int):
        with _get_conn() as conn:
            conn.execute(
                "UPDATE attendance_summary SET total_classes = total_classes + 1 WHERE subject_id = ?",
                (subject_id,)
            )

    def increment_both(self, subject_id: int):
        with _get_conn() as conn:
            conn.execute(
                """UPDATE attendance_summary
                   SET total_classes    = total_classes    + 1,
                       attended_classes = attended_classes + 1
                   WHERE subject_id = ?""",
                (subject_id,)
            )

    def update_total(self, subject_id: int, value: int):
        with _get_conn() as conn:
            conn.execute(
                "UPDATE attendance_summary SET total_classes = ? WHERE subject_id = ?",
                (value, subject_id)
            )

    def update_attended(self, subject_id: int, value: int):
        with _get_conn() as conn:
            conn.execute(
                "UPDATE attendance_summary SET attended_classes = ? WHERE subject_id = ?",
                (value, subject_id)
            )

    def update_min_pct(self, subject_id: int, value: float):
        with _get_conn() as conn:
            conn.execute(
                "UPDATE subjects SET min_required_percentage = ? WHERE id = ?",
                (value, subject_id)
            )

    # ── Reset ──────────────────────────────────────────────────────────────

    def reset_user(self, user_id: int):
        """Delete all subjects — cascade removes attendance_summary rows too."""
        with _get_conn() as conn:
            conn.execute("DELETE FROM subjects WHERE user_id = ?", (user_id,))
