"""Compute employee cooperation / health status ('配合状态') from heartbeats & events."""
import datetime as dt
import time
from typing import Any
from zoneinfo import ZoneInfo

from .db import json_loads_safe

OFFLINE_THRESHOLD_SECONDS = 180


def _parse_iso(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def compute_paused_minutes(events: list[dict[str, Any]], now_unix: float, currently_paused: bool, tz_name: str) -> int:
    total_seconds = 0.0
    pause_start: float | None = None
    tz = ZoneInfo(tz_name)
    day_start = dt.datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()

    for ev in events:
        kind = ev["kind"]
        ts = _parse_iso(ev["captured_at"])
        if ts is None:
            continue
        if kind == "pause" and pause_start is None:
            pause_start = ts
        elif kind == "resume" and pause_start is not None:
            total_seconds += max(0.0, ts - pause_start)
            pause_start = None

    if pause_start is not None:
        total_seconds += max(0.0, now_unix - pause_start)
    elif currently_paused and not events:
        # Unknown exact start if no pause event uploaded yet; count conservatively from day_start? No, report >=1 min.
        total_seconds = max(total_seconds, 60.0)
        _ = day_start
    return int(round(total_seconds / 60.0))


def evaluate_employee_compliance(
    employee: dict[str, Any],
    day_events: list[dict[str, Any]],
    policy: dict[str, Any],
    now_unix: float | None = None,
    tz_name: str = "Asia/Shanghai",
) -> dict[str, Any]:
    now_ts = now_unix if now_unix is not None else time.time()
    last_hb = employee.get("last_heartbeat_unix")
    enrolled_at = employee.get("enrolled_at")
    hb_age = None if last_hb is None else max(0, int(round(now_ts - float(last_hb))))

    paused = bool(employee.get("paused"))
    outside_hours = bool(employee.get("outside_work_hours"))
    accessibility = bool(employee.get("accessibility"))
    screen_recording = bool(employee.get("screen_recording"))
    ocr_required = bool(policy.get("screenshot_ocr_enabled", True))
    source_errors = json_loads_safe(employee.get("source_errors"), {})

    missing_permissions: list[str] = []
    if not accessibility:
        missing_permissions.append("窗口文字权限")
    if ocr_required and not screen_recording:
        missing_permissions.append("屏幕录制权限")

    if last_hb is None and not enrolled_at:
        code = "never_seen"
        label = "待接入"
        severity = "muted"
        hint = "尚未运行安装接入命令"
    elif last_hb is None:
        code = "never_seen"
        label = "已绑定待心跳"
        severity = "muted"
        hint = "已认领绑定码，等待首次心跳"
    elif hb_age is not None and hb_age > OFFLINE_THRESHOLD_SECONDS:
        code = "offline"
        label = "离线或关机"
        severity = "muted"
        mins = max(1, hb_age // 60)
        hint = f"已超过 {mins} 分钟未收到心跳"
    elif paused:
        code = "paused"
        label = "主动暂停中"
        severity = "warn"
        hint = "员工手动暂停了采集"
    elif outside_hours:
        code = "outside_work_hours"
        label = "非工作时段（已停采）"
        severity = "muted"
        hint = "当前处于后台设定的非工作时间"
    elif missing_permissions:
        code = "permission_missing"
        label = "权限缺失"
        severity = "danger"
        hint = "缺少：" + "、".join(missing_permissions)
    else:
        code = "active"
        label = "正常采集中"
        severity = "ok"
        hint = "心跳和权限均正常"

    paused_minutes = compute_paused_minutes(day_events, now_ts, paused, tz_name)
    non_control_count = sum(
        1
        for e in day_events
        if e["kind"] in {"activity", "visible_text", "screen", "file_change", "browser_visit", "ai_message"}
    )
    output_count = sum(1 for e in day_events if e["kind"] == "file_change")

    return {
        "code": code,
        "label": label,
        "severity": severity,
        "hint": hint,
        "heartbeat_age_seconds": hb_age,
        "missing_permissions": missing_permissions,
        "paused_minutes_today": paused_minutes,
        "today_event_count": len(day_events),
        "today_work_signals": non_control_count,
        "today_file_outputs": output_count,
        "source_error_count": len(source_errors) if isinstance(source_errors, dict) else 0,
    }
