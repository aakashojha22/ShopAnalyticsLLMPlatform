"""Tiny SQLite helper. No ORM — just sqlite3."""
import sqlite3
from pathlib import Path
from contextlib import contextmanager

DB_PATH = Path(__file__).parent / "shop_analytics.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    email          TEXT PRIMARY KEY,
    password_hash  TEXT NOT NULL,
    full_name      TEXT NOT NULL,
    role           TEXT NOT NULL CHECK (role IN ('admin','business_user')),
    is_active      INTEGER NOT NULL DEFAULT 1,
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS companies (
    company_id    TEXT PRIMARY KEY,
    company_name  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_company_access (
    email       TEXT NOT NULL,
    company_id  TEXT NOT NULL,
    PRIMARY KEY (email, company_id),
    FOREIGN KEY (email)      REFERENCES users(email)         ON DELETE CASCADE,
    FOREIGN KEY (company_id) REFERENCES companies(company_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS query_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    email       TEXT NOT NULL,
    company_id  TEXT NOT NULL,
    question    TEXT NOT NULL,
    answer      TEXT,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS errors (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    email       TEXT,
    kind        TEXT NOT NULL,
    message     TEXT NOT NULL,
    traceback   TEXT,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_schema():
    with get_conn() as conn:
        conn.executescript(SCHEMA)


def get_user(email):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ? AND is_active = 1", (email,)).fetchone()
        return dict(row) if row else None


def get_user_companies(email):
    """Returns list of {company_id, company_name} the user can see."""
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT c.company_id, c.company_name
            FROM user_company_access a
            JOIN companies c ON c.company_id = a.company_id
            WHERE a.email = ?
            ORDER BY c.company_name
        """, (email,)).fetchall()
        return [dict(r) for r in rows]


def user_has_company(email, company_id):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT 1 FROM user_company_access WHERE email = ? AND company_id = ?",
            (email, company_id),
        ).fetchone()
        return row is not None


def log_query(email, company_id, question, answer):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO query_history (email, company_id, question, answer) VALUES (?, ?, ?, ?)",
            (email, company_id, question, answer),
        )


def log_error(email, kind, message, traceback=None):
    try:
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO errors (email, kind, message, traceback) VALUES (?, ?, ?, ?)",
                (email, kind, message[:2000] if message else "", traceback),
            )
    except Exception:
        pass  # never let error-logging crash a request


def get_history(email, limit=20):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, question, company_id, created_at FROM query_history "
            "WHERE email = ? ORDER BY id DESC LIMIT ?",
            (email, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def get_history_item(email, item_id):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM query_history WHERE id = ? AND email = ?",
            (item_id, email),
        ).fetchone()
        return dict(row) if row else None


def list_users():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT email, full_name, role, is_active FROM users ORDER BY email"
        ).fetchall()
        return [dict(r) for r in rows]


def list_companies():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT company_id, company_name FROM companies ORDER BY company_id"
        ).fetchall()
        return [dict(r) for r in rows]


def add_user(email, password, full_name, role):
    from werkzeug.security import generate_password_hash
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
            (email.lower(), generate_password_hash(password, method="pbkdf2:sha256"), full_name, role),
        )


def delete_user(email):
    with get_conn() as conn:
        conn.execute("DELETE FROM users WHERE email = ?", (email,))


def set_user_companies(email, company_ids):
    with get_conn() as conn:
        conn.execute("DELETE FROM user_company_access WHERE email = ?", (email,))
        for cid in company_ids:
            conn.execute(
                "INSERT INTO user_company_access (email, company_id) VALUES (?, ?)",
                (email, cid),
            )
