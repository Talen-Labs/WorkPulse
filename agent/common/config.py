"""Cross-platform agent configuration, paths, and work-hours helpers."""
import datetime as dt
import json
import os
from pathlib import Path
import platform
import socket
from typing import Any
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")

DEFAULT_POLICY: dict[str, Any] = {
    "screenshot_ocr_enabled": True,
    "screenshot_interval_seconds": 45,
    "work_hours_enabled": False,
    "work_hours_start": "09:00",
    "work_hours_end": "19:00",
    "exclude_apps": [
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
    ],
    "heartbeat_interval_seconds": 30,
    "upload_interval_seconds": 60,
    "screenshot_retention_hours": 24,
}


def get_agent_home() -> Path:
    override = os.environ.get("WORKPULSE_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if platform.system() == "Windows":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData/Local")
        return (Path(base) / "WorkPulse").resolve()
    return (Path.home() / ".workpulse").resolve()


def default_watch_roots() -> list[str]:
    home = Path.home()
    roots = []
    for name in ("Desktop", "Documents", "Downloads"):
        p = home / name
        if p.is_dir():
            roots.append(str(p.resolve()))
    return roots


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load_config(home: Path | None = None) -> dict[str, Any]:
    root = home or get_agent_home()
    cfg = read_json(root / "config.json", {})
    if "watch_roots" not in cfg:
        cfg["watch_roots"] = default_watch_roots()
    if "device_name" not in cfg:
        cfg["device_name"] = socket.gethostname()
    return cfg


def save_config(cfg: dict[str, Any], home: Path | None = None) -> None:
    root = home or get_agent_home()
    atomic_write_text(root / "config.json", json.dumps(cfg, ensure_ascii=False, indent=2))


def load_policy(home: Path | None = None) -> dict[str, Any]:
    root = home or get_agent_home()
    merged = dict(DEFAULT_POLICY)
    saved = read_json(root / "policy.json", {})
    if isinstance(saved, dict):
        merged.update(saved)
    return merged


def save_policy(policy: dict[str, Any], home: Path | None = None) -> None:
    root = home or get_agent_home()
    merged = dict(DEFAULT_POLICY)
    merged.update(policy or {})
    atomic_write_text(root / "policy.json", json.dumps(merged, ensure_ascii=False, indent=2))


def is_within_work_hours(policy: dict[str, Any], now: dt.datetime | None = None) -> bool:
    if not policy.get("work_hours_enabled"):
        return True
    current = now or dt.datetime.now(TZ)
    hhmm = current.strftime("%H:%M")
    start = str(policy.get("work_hours_start") or "09:00")
    end = str(policy.get("work_hours_end") or "19:00")
    if start <= end:
        return start <= hhmm <= end
    return hhmm >= start or hhmm <= end


def stamp() -> str:
    return dt.datetime.now(TZ).isoformat(timespec="seconds")


def local_day(ts: str | None = None) -> str:
    if not ts:
        return dt.datetime.now(TZ).strftime("%Y-%m-%d")
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(TZ).strftime("%Y-%m-%d")
