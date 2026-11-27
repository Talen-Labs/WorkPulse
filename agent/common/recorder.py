"""Cross-platform agent recorder loop consuming platform sensor JSONL stream."""
import json
import os
from pathlib import Path
import platform
import queue
import subprocess
import sys
import threading
import time

from .browsers import poll_browser_visits
from .config import (
    atomic_write_text,
    get_agent_home,
    is_within_work_hours,
    load_config,
    load_policy,
    local_day,
    read_json,
    stamp,
)
from .doc_extract import inspect_file, is_trackable_file
from .local_store import LocalStore
from .redaction import redact_text
from .uploader import flush_events, send_heartbeat
from .. import __version__


class AgentRecorder:
    def __init__(self, sensor_mode: str, home: Path | None = None):
        self.home = Path(home or get_agent_home())
        self.home.mkdir(parents=True, exist_ok=True)
        self.sensor_mode = sensor_mode
        self.config = load_config(self.home)
        self.policy = load_policy(self.home)
        self.state = read_json(self.home / "state.json", {})
        self.since = self.state.setdefault("installed_at", time.time())
        self.state.setdefault("browser", {})
        self.state.setdefault("files", {})
        self.store = LocalStore(self.home)
        self.inbox: queue.Queue = queue.Queue(maxsize=3000)
        self.pending_files: dict[str, float] = {}
        self.errors: dict[str, str] = {}
        self.health: dict = {
            "accessibility": False,
            "screen_recording": False,
            "paused": (self.home / "PAUSED").exists(),
            "suspended": False,
            "active_app": "",
            "os_version": platform.platform()[:64],
            "agent_version": __version__,
        }
        self.paused = bool(self.health["paused"])
        self.stopping = False
        self.sensor_proc: subprocess.Popen | None = None
        self.last_sensor_monotonic = time.monotonic()

    def _enqueue(self, line: str) -> None:
        try:
            row = json.loads(line)
            if isinstance(row, dict):
                self.inbox.put(row, timeout=0.5)
        except (ValueError, queue.Full):
            pass

    def start_sensor(self) -> None:
        if self.sensor_mode == "embedded":
            def reader():
                for line in sys.stdin:
                    self._enqueue(line)
            threading.Thread(target=reader, daemon=True).start()
            return
        if self.sensor_mode == "windows":
            cmd = [sys.executable, "-m", "agent.windows.win_sensor"]
        elif self.sensor_mode == "none":
            return
        else:
            cmd = [self.sensor_mode, "--sensor"]
        env = {**os.environ, "WORKPULSE_HOME": str(self.home), "PYTHONUNBUFFERED": "1"}
        self.sensor_proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, env=env, bufsize=1)
        proc = self.sensor_proc

        def reader():
            assert proc.stdout is not None
            for line in proc.stdout:
                self._enqueue(line)

        threading.Thread(target=reader, daemon=True).start()

    def handle_sensor_row(self, row: dict) -> None:
        kind = row.pop("type", "activity")
        if kind == "sensor_health":
            self.last_sensor_monotonic = time.monotonic()
            changed = any(
                self.health.get(k) != row.get(k)
                for k in ("accessibility", "screen_recording")
            )
            self.health.update(row)
            if changed:
                self.store.add_event("permission_change", dict(row))
            return
        if kind == "file_change":
            path = row.get("path", "")
            if path:
                self.pending_files[path] = time.monotonic() + 2.0
            return
        if kind in {"sleep", "wake", "locked", "unlocked", "excluded_app"}:
            self.store.add_event(kind, row)
            return
        if self.paused or not is_within_work_hours(self.policy):
            return
        if kind == "activity":
            self.health["active_app"] = str(row.get("app") or "")[:120]
        if "text" in row:
            row["text"] = redact_text(str(row["text"]))[:16000]
        if "window_title" in row:
            row["window_title"] = redact_text(str(row["window_title"]))[:400]
        self.store.add_event(kind, row)

    def check_file(self, path_str: str) -> None:
        p = Path(path_str)
        if not is_trackable_file(p):
            return
        prev = self.state["files"].get(path_str)
        if not p.exists():
            if prev:
                self.store.add_event("file_change", {"path": path_str, "action": "删除或移动", "title": p.name})
                del self.state["files"][path_str]
            return
        if not p.is_file():
            return
        info = inspect_file(p)
        sig = [info["mtime_ns"], info["size_bytes"]]
        if prev and prev.get("signature") == sig:
            return
        payload = {
            "path": path_str,
            "title": p.name,
            "action": "新增" if not prev else "修改",
            "size_bytes": info["size_bytes"],
            "is_media_or_archive": info["is_media_or_archive"],
            "extracted_ok": info["extracted_ok"],
            "text": info["text"],
        }
        for k in ("slide_count", "sheet_count", "paragraph_count"):
            if k in info:
                payload[k] = info[k]
        self.store.add_event("file_change", payload)
        self.state["files"][path_str] = {"signature": sig}

    def scan_watch_roots(self) -> None:
        for root_str in self.config.get("watch_roots", []):
            root_path = Path(root_str)
            if not root_path.is_dir():
                continue
            for current, dirs, files in os.walk(root_path, followlinks=False):
                dirs[:] = [
                    d for d in dirs
                    if not d.startswith(".")
                    and d not in {"node_modules", "__pycache__", ".git", ".venv", "venv", "95 历史归档"}
                    and not d.endswith((".app", ".photoslibrary"))
                ]
                for name in files:
                    fp = Path(current) / name
                    if not is_trackable_file(fp):
                        continue
                    try:
                        st = fp.stat()
                    except OSError:
                        continue
                    if max(st.st_mtime, getattr(st, "st_birthtime", 0)) < self.since:
                        continue
                    prev = self.state["files"].get(str(fp))
                    if not prev or prev.get("signature") != [st.st_mtime_ns, st.st_size]:
                        self.check_file(str(fp))

    def save_local_status(self) -> None:
        outside = not is_within_work_hours(self.policy)
        self.health["paused"] = self.paused
        self.health["outside_work_hours"] = outside
        self.health["queue_backlog"] = self.store.pending_count()
        self.health["source_errors"] = self.errors
        self.health["heartbeat"] = stamp()
        atomic_write_text(self.home / "state.json", json.dumps(self.state, ensure_ascii=False))
        atomic_write_text(self.home / "status.json", json.dumps(self.health, ensure_ascii=False, indent=2))
        lines = [
            f"心跳时间：{self.health['heartbeat']}",
            f"采集状态：{'暂停' if self.paused else ('非工作时段停采' if outside else '运行中')}",
            f"窗口文字权限：{'已授权' if self.health.get('accessibility') else '未授权'}",
            f"屏幕识字权限：{'已授权' if self.health.get('screen_recording') else '未授权'}",
            f"待上传队列：{self.health['queue_backlog']} 条",
        ]
        atomic_write_text(self.home / "状态说明.txt", "\n".join(lines) + "\n")

    def render_today_md(self) -> None:
        day = local_day()
        rows = self.store.today_events(day)
        out = [f"# {day} 本机采集流水（WorkPulse 透明副本）", "", f"共 {len(rows)} 条，仅纯文字与文件摘要，原图和原文件不上传。", ""]
        for r in rows[-120:]:
            when = r["captured_at"][11:19]
            out.append(f"- `{when}` [{r['kind']}] **{r['app']}** {r['title']}")
            if r["text"]:
                out.append(f"  > {r['text'][:200].replace(chr(10), ' ')}")
        atomic_write_text(self.home / "today.md", "\n".join(out) + "\n")

    def run(self) -> None:
        self.start_sensor()
        self.store.add_event("recorder_start", {"device": self.config.get("device_name", ""), "started_at": stamp()})
        parent_pid = os.getppid()
        timers = {"browser": 0.0, "scan": 0.0, "hb": 0.0, "upload": 0.0, "cleanup": 0.0, "status": 0.0}

        while not self.stopping:
            if self.sensor_mode == "embedded" and os.getppid() != parent_pid:
                break
            now_mono = time.monotonic()
            self.policy = load_policy(self.home)
            self.config = load_config(self.home)

            paused = (self.home / "PAUSED").exists()
            if paused != self.paused:
                self.paused = paused
                self.store.add_event("pause" if paused else "resume", {})
                if not paused:
                    self.since = time.time()
                    self.state["installed_at"] = self.since

            for _ in range(200):
                try:
                    self.handle_sensor_row(self.inbox.get_nowait())
                except queue.Empty:
                    break

            if not self.paused and is_within_work_hours(self.policy):
                for path_str, due in list(self.pending_files.items())[:40]:
                    if due <= now_mono:
                        del self.pending_files[path_str]
                        try:
                            self.check_file(path_str)
                        except OSError as exc:
                            self.errors[path_str] = str(exc)[:200]
                if now_mono - timers["browser"] > 45:
                    evs, errs = poll_browser_visits(self.state["browser"], self.since)
                    for e in evs:
                        self.store.add_event(e["kind"], e["payload"], client_uid=e["uid"], captured_at=e["occurred_at"])
                    self.errors.update(errs)
                    timers["browser"] = now_mono
                if now_mono - timers["scan"] > 60:
                    self.scan_watch_roots()
                    timers["scan"] = now_mono

            if now_mono - timers["status"] > 10:
                self.save_local_status()
                self.render_today_md()
                timers["status"] = now_mono

            if now_mono - timers["hb"] > int(self.policy.get("heartbeat_interval_seconds", 30)):
                try:
                    send_heartbeat(self.config, self.health, self.home)
                    self.errors.pop("heartbeat", None)
                except Exception as exc:
                    self.errors["heartbeat"] = str(exc)[:200]
                timers["hb"] = now_mono

            if now_mono - timers["upload"] > int(self.policy.get("upload_interval_seconds", 60)):
                try:
                    flush_events(self.config, self.store)
                    self.errors.pop("upload", None)
                except Exception as exc:
                    self.errors["upload"] = str(exc)[:200]
                timers["upload"] = now_mono

            if now_mono - timers["cleanup"] > 1800:
                self.store.cleanup_screenshots(float(self.policy.get("screenshot_retention_hours", 24)))
                timers["cleanup"] = now_mono

            time.sleep(1)

        if self.sensor_proc and self.sensor_proc.poll() is None:
            self.sensor_proc.terminate()
        self.save_local_status()
        self.store.close()
