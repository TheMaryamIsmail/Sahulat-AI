import json
import os
import shutil
import sqlite3
from datetime import datetime

DB_PATH = os.getenv("DB_PATH", "data/sahulat.db")
SEED_DB_PATH = "data/sahulat.db"

def get_conn():
    db_dir = os.path.dirname(os.path.abspath(DB_PATH))
    os.makedirs(db_dir, exist_ok=True)
    # On a newly mounted Railway volume, initialize it from the checked-in
    # synthetic SQLite database once. Never overwrite an existing volume DB.
    if os.path.abspath(DB_PATH) != os.path.abspath(SEED_DB_PATH) and not os.path.exists(DB_PATH):
        if os.path.isfile(SEED_DB_PATH):
            shutil.copy2(SEED_DB_PATH, DB_PATH)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_memory (
            session_id TEXT PRIMARY KEY,
            customer_id TEXT,
            area TEXT,
            preferred_language TEXT,
            prefer_female_provider INTEGER DEFAULT 0,
            spent_pkr REAL DEFAULT 0.0,
            updated_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS bookings_live (
            booking_id TEXT PRIMARY KEY,
            session_id TEXT,
            customer_id TEXT,
            provider_id TEXT,
            provider_name TEXT,
            service_id TEXT,
            service_name TEXT,
            area TEXT,
            date TEXT,
            slot TEXT,
            quoted_price_pkr REAL,
            payment_status TEXT,
            status TEXT,
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            role TEXT,
            content TEXT,
            agent_used TEXT,
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS trace_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            step_type TEXT,
            agent_name TEXT,
            detail_json TEXT,
            created_at TEXT
        )
    """)
    conn.commit()
    conn.close()

def get_or_create_memory(session_id: str) -> dict:
    init_db()
    conn = get_conn()
    row = conn.execute("SELECT * FROM user_memory WHERE session_id = ?", (session_id,)).fetchone()
    if not row:
        now = datetime.utcnow().isoformat()
        conn.execute(
            "INSERT INTO user_memory (session_id, customer_id, area, preferred_language, prefer_female_provider, spent_pkr, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (session_id, "C00001", "", "English", 0, 0.0, now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM user_memory WHERE session_id = ?", (session_id,)).fetchone()
    conn.close()
    return dict(row)

def update_memory(session_id: str, **kwargs):
    mem = get_or_create_memory(session_id)
    mem.update({k: v for k, v in kwargs.items() if v is not None})
    conn = get_conn()
    conn.execute(
        """UPDATE user_memory
           SET customer_id=?, area=?, preferred_language=?, prefer_female_provider=?, spent_pkr=?, updated_at=?
           WHERE session_id=?""",
        (
            mem["customer_id"],
            mem["area"],
            mem["preferred_language"],
            int(mem["prefer_female_provider"]),
            float(mem["spent_pkr"]),
            datetime.utcnow().isoformat(),
            session_id,
        ),
    )
    conn.commit()
    conn.close()

def save_booking(record: dict):
    init_db()
    conn = get_conn()
    conn.execute(
        """INSERT OR REPLACE INTO bookings_live
           (booking_id, session_id, customer_id, provider_id, provider_name, service_id, service_name, area, date, slot, quoted_price_pkr, payment_status, status, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            record["booking_id"],
            record["session_id"],
            record["customer_id"],
            record["provider_id"],
            record["provider_name"],
            record["service_id"],
            record["service_name"],
            record["area"],
            record["date"],
            record["slot"],
            record["quoted_price_pkr"],
            record.get("payment_status", "UNPAID"),
            record.get("status", "Confirmed"),
            datetime.utcnow().isoformat(),
        ),
    )
    conn.commit()
    conn.close()

def cancel_booking_db(booking_id: str) -> bool:
    init_db()
    conn = get_conn()
    cur = conn.execute("UPDATE bookings_live SET status = 'Cancelled' WHERE booking_id = ?", (booking_id,))
    conn.commit()
    changed = cur.rowcount > 0
    conn.close()
    return changed

def mark_booking_paid(booking_id: str) -> dict:
    init_db()
    conn = get_conn()
    row = conn.execute("SELECT * FROM bookings_live WHERE booking_id = ?", (booking_id,)).fetchone()
    if not row:
        conn.close()
        return {}
    conn.execute("UPDATE bookings_live SET payment_status = 'PAID' WHERE booking_id = ?", (booking_id,))
    conn.commit()
    updated = dict(conn.execute("SELECT * FROM bookings_live WHERE booking_id = ?", (booking_id,)).fetchone())
    conn.close()
    return updated

def list_bookings(session_id: str = None) -> list:
    init_db()
    conn = get_conn()
    if session_id:
        rows = conn.execute("SELECT * FROM bookings_live WHERE session_id = ? ORDER BY created_at DESC", (session_id,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM bookings_live ORDER BY created_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]

def append_chat(session_id: str, role: str, content: str, agent_used: str = "Orchestrator"):
    init_db()
    conn = get_conn()
    conn.execute(
        "INSERT INTO chat_history (session_id, role, content, agent_used, created_at) VALUES (?, ?, ?, ?, ?)",
        (session_id, role, content, agent_used, datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()

def get_chat_history(session_id: str) -> list:
    init_db()
    conn = get_conn()
    rows = conn.execute("SELECT * FROM chat_history WHERE session_id = ? ORDER BY id ASC", (session_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def save_trace(session_id: str, step_type: str, agent_name: str, detail: dict):
    init_db()
    conn = get_conn()
    conn.execute(
        "INSERT INTO trace_logs (session_id, step_type, agent_name, detail_json, created_at) VALUES (?, ?, ?, ?, ?)",
        (session_id, step_type, agent_name, json.dumps(detail, ensure_ascii=False), datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()

def get_traces(session_id: str = None, limit: int = 50) -> list:
    init_db()
    conn = get_conn()
    if session_id:
        rows = conn.execute(
            "SELECT * FROM trace_logs WHERE session_id = ? ORDER BY id DESC LIMIT ?", (session_id, limit)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM trace_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]
