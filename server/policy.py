"""Organization settings, collection policy defaults, and LLM key masking."""
import json
from typing import Any

from .db import Database, now_iso

DEFAULT_EXCLUDE_APPS = [
    "com.apple.systempreferences",
    "com.apple.keychainaccess",
    "com.apple.loginwindow",
    "com.1password.1password",
    "com.agilebits.onepassword7",
    "com.bitwarden.desktop",
    "io.workpulse.agent",
    "1Password.exe",
    "Bitwarden.exe",
    "KeePass.exe",
    "KeePassXC.exe",
    "CredentialUIBroker.exe",
    "LockApp.exe",
]

DEFAULT_SETTINGS: dict[str, Any] = {
    "company_name": "我的团队",
    "report_mode": "direct",  # "direct" | "employee_review"
    "report_language": "zh-CN",
    "auto_report_time": "18:00",
    "review_deadline_minutes": 90,
    "screenshot_ocr_enabled": True,  # Default ON for newly enrolled employees
    "screenshot_interval_seconds": 45,
    "work_hours_enabled": False,
    "work_hours_start": "09:00",
    "work_hours_end": "19:00",
    "exclude_apps": list(DEFAULT_EXCLUDE_APPS),
    "llm_base_url": "",
    "llm_model": "deepseek-chat",
    "llm_api_key": "",
    "server_public_url": "",
}

MASKED_PREFIX = "****"


def mask_api_key(key: str) -> str:
    key = (key or "").strip()
    if not key:
        return ""
    if len(key) <= 8:
        return MASKED_PREFIX + key[-2:]
    return f"{key[:3]}{MASKED_PREFIX}{key[-4:]}"


def get_settings(db: Database, tz_name: str = "Asia/Shanghai") -> dict[str, Any]:
    result = dict(DEFAULT_SETTINGS)
    with db.read() as conn:
        rows = conn.execute("SELECT key, value FROM org_settings").fetchall()
    for row in rows:
        try:
            result[row["key"]] = json.loads(row["value"])
        except (ValueError, TypeError):
            pass
    if not isinstance(result.get("exclude_apps"), list):
        result["exclude_apps"] = list(DEFAULT_EXCLUDE_APPS)
    return result


def get_public_settings(db: Database, tz_name: str = "Asia/Shanghai") -> dict[str, Any]:
    raw = get_settings(db, tz_name)
    key = raw.get("llm_api_key", "")
    out = dict(raw)
    out["has_llm_api_key"] = bool(key)
    out["llm_api_key"] = mask_api_key(key) if key else ""
    return out


def update_settings(db: Database, updates: dict[str, Any], tz_name: str = "Asia/Shanghai") -> dict[str, Any]:
    current = get_settings(db, tz_name)
    now = now_iso(tz_name)

    allowed_keys = set(DEFAULT_SETTINGS.keys())
    to_save: dict[str, Any] = {}
    for key, val in updates.items():
        if key not in allowed_keys:
            continue
        if key == "report_mode":
            if val not in ("direct", "employee_review"):
                raise ValueError("report_mode must be 'direct' or 'employee_review'")
            to_save[key] = val
        elif key == "report_language":
            if val not in ("zh-CN", "en"):
                raise ValueError("report_language must be 'zh-CN' or 'en'")
            to_save[key] = val
        elif key == "screenshot_ocr_enabled" or key == "work_hours_enabled":
            to_save[key] = bool(val)
        elif key == "screenshot_interval_seconds":
            to_save[key] = max(15, min(300, int(val)))
        elif key == "review_deadline_minutes":
            to_save[key] = max(10, min(720, int(val)))
        elif key == "exclude_apps":
            if isinstance(val, str):
                items = [x.strip() for x in val.replace("\n", ",").split(",") if x.strip()]
            elif isinstance(val, list):
                items = [str(x).strip() for x in val if str(x).strip()]
            else:
                items = list(DEFAULT_EXCLUDE_APPS)
            to_save[key] = items
        elif key == "llm_api_key":
            sval = str(val or "").strip()
            # Keep existing key if frontend echoes back the masked placeholder
            if MASKED_PREFIX in sval and current.get("llm_api_key"):
                continue
            to_save[key] = sval
        elif key == "clear_llm_api_key":
            continue
        else:
            to_save[key] = str(val or "").strip()

    if updates.get("clear_llm_api_key"):
        to_save["llm_api_key"] = ""

    with db.write() as conn:
        for key, val in to_save.items():
            conn.execute(
                """
                INSERT INTO org_settings(key, value, updated_at)
                VALUES(?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key, json.dumps(val, ensure_ascii=False), now),
            )
    return get_public_settings(db, tz_name)


def agent_policy_payload(settings: dict[str, Any]) -> dict[str, Any]:
    return {
        "screenshot_ocr_enabled": bool(settings.get("screenshot_ocr_enabled", True)),
        "screenshot_interval_seconds": int(settings.get("screenshot_interval_seconds", 45)),
        "work_hours_enabled": bool(settings.get("work_hours_enabled", False)),
        "work_hours_start": settings.get("work_hours_start", "09:00"),
        "work_hours_end": settings.get("work_hours_end", "19:00"),
        "exclude_apps": list(settings.get("exclude_apps", DEFAULT_EXCLUDE_APPS)),
        "report_mode": settings.get("report_mode", "direct"),
        "heartbeat_interval_seconds": 30,
        "upload_interval_seconds": 60,
        "screenshot_retention_hours": 24,
    }
