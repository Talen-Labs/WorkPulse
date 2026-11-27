"""Cross-platform Chromium browser history reader (Chrome / Edge / Brave)."""
import datetime as dt
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import tempfile
import time
from urllib.parse import urlsplit

from .config import TZ
from .redaction import clean_url, redact_text

CHROME_EPOCH = 11644473600


def browser_roots() -> list[tuple[Path, str]]:
    sysname = platform.system()
    if sysname == "Windows":
        local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData/Local"))
        return [
            (local / "Google/Chrome/User Data", "Chrome"),
            (local / "Microsoft/Edge/User Data", "Edge"),
            (local / "BraveSoftware/Brave-Browser/User Data", "Brave"),
        ]
    if sysname == "Darwin":
        app_sup = Path.home() / "Library/Application Support"
        return [
            (app_sup / "Google/Chrome", "Chrome"),
            (app_sup / "Microsoft Edge", "Edge"),
            (app_sup / "BraveSoftware/Brave-Browser", "Brave"),
        ]
    cfg = Path.home() / ".config"
    return [
        (cfg / "google-chrome", "Chrome"),
        (cfg / "microsoft-edge", "Edge"),
        (cfg / "BraveSoftware/Brave-Browser", "Brave"),
    ]


def poll_browser_visits(watermarks: dict[str, list[int]], since_unix: float) -> tuple[list[dict], dict[str, str]]:
    """Read new browser visits safely via temp copy so browser DB locks never block."""
    events: list[dict] = []
    errors: dict[str, str] = {}
    chrome_now = int((time.time() + CHROME_EPOCH) * 1_000_000)

    for base, app_name in browser_roots():
        if not base.is_dir():
            continue
        for profile in base.iterdir():
            if profile.name != "Default" and not profile.name.startswith("Profile "):
                continue
            history = profile / "History"
            if not history.is_file():
                continue
            key = str(history)
            mark = watermarks.get(key, [int((since_unix + CHROME_EPOCH) * 1_000_000), 0])
            try:
                with tempfile.TemporaryDirectory(prefix="wp-browser-") as tmpdir:
                    copy_path = Path(tmpdir) / "History"
                    shutil.copy2(history, copy_path)
                    conn = sqlite3.connect(str(copy_path), timeout=1.0)
                    try:
                        rows = conn.execute(
                            """
                            SELECT v.id, v.visit_time, u.url, u.title
                            FROM visits v JOIN urls u ON u.id = v.url
                            WHERE (v.visit_time > ? OR (v.visit_time = ? AND v.id > ?))
                              AND v.visit_time <= ?
                            ORDER BY v.visit_time, v.id
                            LIMIT 300
                            """,
                            (mark[0], mark[0], mark[1], chrome_now),
                        ).fetchall()
                    finally:
                        conn.close()
                for vid, when, url, title in rows:
                    if urlsplit(url).scheme in {"http", "https"}:
                        occurred = dt.datetime.fromtimestamp(when / 1_000_000 - CHROME_EPOCH, TZ).isoformat(timespec="seconds")
                        events.append(
                            {
                                "uid": f"browser:{key}:{vid}:{when}",
                                "kind": "browser_visit",
                                "app": app_name,
                                "title": redact_text(title or "")[:400],
                                "occurred_at": occurred,
                                "payload": {
                                    "app": app_name,
                                    "profile": profile.name,
                                    "url": clean_url(url),
                                    "title": redact_text(title or "")[:400],
                                    "occurred_at": occurred,
                                },
                            }
                        )
                    watermarks[key] = [when, vid]
            except (OSError, sqlite3.Error) as exc:
                errors[f"browser:{app_name}/{profile.name}"] = str(exc)[:200]
    return events, errors
