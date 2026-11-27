"""Local SQLite WAL event buffer, retry queue, and 24-hour local screenshot cleanup."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

from .config import local_day, stamp

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_uid TEXT UNIQUE NOT NULL,
    day TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    occurred_at TEXT,
    kind TEXT NOT NULL,
    app TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    payload TEXT NOT NULL,
    uploaded INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_local_events_uploaded ON events(uploaded, id);
CREATE INDEX IF NOT EXISTS idx_local_events_day ON events(day, id);

CREATE TABLE IF NOT EXISTS local_screenshots (
    path TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    ocr_ok INTEGER NOT NULL DEFAULT 0,
    deleted_at TEXT
);
"""


class LocalStore:
    def __init__(self, home: Path):
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.screenshots_root = self.home / "local_screenshots"
        self.screenshots_root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.home / "agent.sqlite3"
        self.conn = sqlite3.connect(str(self.db_path), timeout=10.0, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def add_event(
        self,
        kind: str,
        payload: dict,
        client_uid: str | None = None,
        captured_at: str | None = None,
    ) -> int | None:
        cap = captured_at or payload.get("captured_at") or stamp()
        day = local_day(cap)
        app = str(payload.get("app") or "")[:120]
        title = str(payload.get("window_title") or payload.get("title") or payload.get("path") or "")[:500]
        text = str(payload.get("text") or "")[:16000]
        uid_raw = client_uid or f"{kind}:{cap}:{app}:{title}:{hashlib.sha256(text.encode('utf-8')).hexdigest()[:12]}"
        uid = hashlib.sha256(uid_raw.encode("utf-8")).hexdigest()[:32]
        # Never put local image binaries in payload
        clean_payload = dict(payload)
        clean_payload.pop("text", None)
        raw_payload = json.dumps(clean_payload, ensure_ascii=False)
        with self.conn:
            cur = self.conn.execute(
                """
                INSERT OR IGNORE INTO events(client_uid, day, captured_at, occurred_at, kind, app, title, text, payload, uploaded)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (uid, day, cap, payload.get("occurred_at"), kind, app, title, text, raw_payload),
            )
        if cur.rowcount and kind == "screen" and payload.get("screenshot"):
            self.register_screenshot(str(payload["screenshot"]), ocr_ok=bool(text.strip()) and not payload.get("ocr_error"))
        return cur.lastrowid if cur.rowcount else None

    def register_screenshot(self, path: str, ocr_ok: bool, created_at: float | None = None) -> None:
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO local_screenshots(path, created_at, ocr_ok, deleted_at)
                VALUES(?, ?, ?, NULL)
                ON CONFLICT(path) DO UPDATE SET ocr_ok=excluded.ocr_ok
                """,
                (path, created_at if created_at is not None else time.time(), int(ocr_ok)),
            )

    def pending_count(self) -> int:
        return int(self.conn.execute("SELECT count(*) FROM events WHERE uploaded=0").fetchone()[0])

    def fetch_pending(self, limit: int = 100) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM events WHERE uploaded=0 ORDER BY id LIMIT ?",
            (limit,),
        ).fetchall()
        out = []
        for r in rows:
            payload = json.loads(r["payload"])
            # Strip raw local screenshot path before uploading to server
            if r["kind"] == "screen":
                payload.pop("screenshot", None)
            out.append(
                {
                    "local_id": r["id"],
                    "client_uid": r["client_uid"],
                    "day": r["day"],
                    "captured_at": r["captured_at"],
                    "occurred_at": r["occurred_at"],
                    "kind": r["kind"],
                    "app": r["app"],
                    "title": r["title"],
                    "text": r["text"],
                    "payload": payload,
                }
            )
        return out

    def mark_uploaded(self, local_ids: list[int]) -> None:
        if not local_ids:
            return
        placeholders = ",".join("?" for _ in local_ids)
        with self.conn:
            self.conn.execute(f"UPDATE events SET uploaded=1 WHERE id IN ({placeholders})", local_ids)

    def cleanup_screenshots(self, retention_hours: float = 24.0, now_unix: float | None = None) -> int:
        """Delete ONLY agent-owned local JPG screenshots older than retention_hours after OCR."""
        now_ts = now_unix if now_unix is not None else time.time()
        cutoff = now_ts - retention_hours * 3600.0
        rows = self.conn.execute(
            "SELECT path, created_at FROM local_screenshots WHERE deleted_at IS NULL AND ocr_ok=1 AND created_at<=?",
            (cutoff,),
        ).fetchall()
        removed = 0
        base = self.screenshots_root.resolve()
        for r in rows:
            p = Path(r["path"])
            try:
                resolved = p.resolve()
                if not resolved.is_relative_to(base) or p.is_symlink() or p.suffix.lower() != ".jpg":
                    continue
                if p.exists():
                    p.unlink()
                    removed += 1
                with self.conn:
                    self.conn.execute("UPDATE local_screenshots SET deleted_at=? WHERE path=?", (stamp(), r["path"]))
            except OSError:
                continue
        return removed

    def today_events(self, day: str) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM events WHERE day=? ORDER BY id", (day,)).fetchall()]

    def close(self) -> None:
        self.conn.close()
