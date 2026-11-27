"""Thread-safe SQLite database schema and connection helper."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import threading
import time
from zoneinfo import ZoneInfo
import datetime as dt

SCHEMA = """
CREATE TABLE IF NOT EXISTS admins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'owner',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS org_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS employees (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    department TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    device_name TEXT NOT NULL DEFAULT '',
    os_type TEXT NOT NULL DEFAULT '',
    os_version TEXT NOT NULL DEFAULT '',
    agent_version TEXT NOT NULL DEFAULT '',
    agent_token_hash TEXT NOT NULL DEFAULT '',
    review_token TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL,
    enrolled_at TEXT,
    last_heartbeat_at TEXT,
    last_heartbeat_unix REAL,
    paused INTEGER NOT NULL DEFAULT 0,
    suspended INTEGER NOT NULL DEFAULT 0,
    accessibility INTEGER NOT NULL DEFAULT 0,
    screen_recording INTEGER NOT NULL DEFAULT 0,
    active_app TEXT NOT NULL DEFAULT '',
    queue_backlog INTEGER NOT NULL DEFAULT 0,
    source_errors TEXT NOT NULL DEFAULT '{}',
    outside_work_hours INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS invite_codes (
    code TEXT PRIMARY KEY,
    employee_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    FOREIGN KEY(employee_id) REFERENCES employees(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id TEXT NOT NULL,
    client_uid TEXT NOT NULL,
    day TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    occurred_at TEXT,
    kind TEXT NOT NULL,
    app TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    payload TEXT NOT NULL,
    UNIQUE(employee_id, client_uid),
    FOREIGN KEY(employee_id) REFERENCES employees(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_events_emp_day ON events(employee_id, day, id);
CREATE INDEX IF NOT EXISTS idx_events_day_kind ON events(day, kind);

CREATE TABLE IF NOT EXISTS daily_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id TEXT NOT NULL,
    day TEXT NOT NULL,
    status TEXT NOT NULL,
    mode TEXT NOT NULL,
    input_fingerprint TEXT NOT NULL,
    ai_markdown TEXT NOT NULL,
    employee_note TEXT NOT NULL DEFAULT '',
    final_markdown TEXT NOT NULL,
    generator TEXT NOT NULL DEFAULT 'heuristic',
    generated_at TEXT NOT NULL,
    confirmed_at TEXT,
    review_deadline_at TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    UNIQUE(employee_id, day),
    FOREIGN KEY(employee_id) REFERENCES employees(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS team_summaries (
    day TEXT PRIMARY KEY,
    input_fingerprint TEXT NOT NULL,
    markdown TEXT NOT NULL,
    generator TEXT NOT NULL DEFAULT 'heuristic',
    generated_at TEXT NOT NULL,
    employee_count INTEGER NOT NULL DEFAULT 0
);
"""


def now_iso(tz_name: str = "Asia/Shanghai") -> str:
    return dt.datetime.now(ZoneInfo(tz_name)).isoformat(timespec="seconds")


def today_str(tz_name: str = "Asia/Shanghai") -> str:
    return dt.datetime.now(ZoneInfo(tz_name)).strftime("%Y-%m-%d")


class Database:
    """Short-lived connection per call with write serialization for safe concurrency."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db_path = self.data_dir / "workpulse.sqlite3"
        self._write_lock = threading.RLock()
        self.init_schema()

    def _open(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def init_schema(self) -> None:
        with self._write_lock:
            conn = self._open()
            try:
                conn.executescript(SCHEMA)
                conn.commit()
            finally:
                conn.close()

    @contextmanager
    def read(self):
        conn = self._open()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def write(self):
        with self._write_lock:
            conn = self._open()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()


def json_loads_safe(raw: str | None, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return default
