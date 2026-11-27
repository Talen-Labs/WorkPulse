"""WorkPulse central HTTP server, API routes, installer distribution, and background scheduler."""
import collections
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import gzip
import io
import json
import mimetypes
from pathlib import Path
import tarfile
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlparse
import uuid
import zipfile

from .ai_report import (
    auto_publish_overdue_reviews,
    call_openai_compatible,
    confirm_employee_report,
    generate_employee_report,
    generate_team_summary,
)
from .auth import (
    SESSION_COOKIE_NAME,
    generate_agent_token,
    generate_invite_code,
    generate_review_token,
    hash_password,
    hash_token,
    load_or_create_secret,
    sign_session,
    verify_password,
    verify_session,
)
from .compliance import evaluate_employee_compliance
from .config import ServerConfig
from .db import Database, json_loads_safe, now_iso, today_str
from .plugins import PluginRegistry
from .policy import agent_policy_payload, get_public_settings, get_settings, update_settings
from .redact import clean_url, redact_text

MAX_REQUEST_BYTES = 2 * 1024 * 1024
MAX_DECOMPRESSED_BYTES = 8 * 1024 * 1024


class WorkPulseApp:
    def __init__(self, config: ServerConfig):
        self.config = config
        self.db = Database(config.data_dir)
        self.secret = load_or_create_secret(config.data_dir)
        self.plugins = PluginRegistry()
        self.static_dir = Path(__file__).resolve().parent / "static"
        self.scripts_dir = config.repo_root / "scripts"
        self.agent_dir = config.repo_root / "agent"
        self._last_auto_report_day = ""
        self._bootstrap_from_env()

    def _bootstrap_from_env(self) -> None:
        if self.config.admin_password:
            with self.db.read() as conn:
                count = conn.execute("SELECT count(*) FROM admins").fetchone()[0]
            if count == 0:
                with self.db.write() as conn:
                    conn.execute(
                        "INSERT INTO admins(username, password_hash, role, created_at) VALUES(?, ?, 'owner', ?)",
                        ("admin", hash_password(self.config.admin_password), now_iso(self.config.timezone)),
                    )
        if self.config.public_url:
            settings = get_settings(self.db, self.config.timezone)
            if not settings.get("server_public_url"):
                update_settings(self.db, {"server_public_url": self.config.public_url}, self.config.timezone)

    def has_admin(self) -> bool:
        with self.db.read() as conn:
            return conn.execute("SELECT count(*) FROM admins").fetchone()[0] > 0

    def authenticate_agent(self, auth_header: str) -> dict[str, Any] | None:
        if not auth_header or not auth_header.startswith("Bearer "):
            return None
        token = auth_header[7:].strip()
        if not token:
            return None
        token_hash = hash_token(token)
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM employees WHERE agent_token_hash=? AND status='active'",
                (token_hash,),
            ).fetchone()
        return dict(row) if row else None

    def resolve_base_url(self, host_header: str) -> str:
        settings = get_settings(self.db, self.config.timezone)
        if settings.get("server_public_url"):
            return settings["server_public_url"].rstrip("/")
        if self.config.public_url:
            return self.config.public_url.rstrip("/")
        host = host_header or f"{self.config.host}:{self.config.port}"
        return f"http://{host}"

    def build_onboarding_info(self, employee: dict[str, Any], invite_code: str, base_url: str) -> dict[str, str]:
        mac_cmd = f"curl -fsSL {base_url}/install.sh | bash -s -- --server {base_url} --code {invite_code}"
        win_cmd = (
            f"powershell -ExecutionPolicy Bypass -Command "
            f"\"& ([scriptblock]::Create((irm '{base_url}/install.ps1'))) -Server '{base_url}' -Code '{invite_code}'\""
        )
        review_url = f"{base_url}/employee.html?token={employee['review_token']}"
        return {
            "invite_code": invite_code,
            "mac_command": mac_cmd,
            "windows_command": win_cmd,
            "review_url": review_url,
        }

    def run_scheduler_tick(self) -> None:
        tz_name = self.config.timezone
        auto_publish_overdue_reviews(self.db, tz_name)
        settings = get_settings(self.db, tz_name)
        target_hhmm = settings.get("auto_report_time", "18:00")
        today = today_str(tz_name)
        now_hhmm = now_iso(tz_name)[11:16]
        if self._last_auto_report_day != today and now_hhmm >= target_hhmm:
            with self.db.read() as conn:
                emp_ids = [
                    r[0]
                    for r in conn.execute(
                        """
                        SELECT DISTINCT e.id FROM employees e
                        JOIN events ev ON ev.employee_id = e.id
                        WHERE e.status='active' AND ev.day=?
                          AND NOT EXISTS (
                            SELECT 1 FROM daily_reports dr WHERE dr.employee_id=e.id AND dr.day=?
                          )
                        """,
                        (today, today),
                    ).fetchall()
                ]
            for eid in emp_ids:
                generate_employee_report(self.db, eid, today, settings, tz_name=tz_name, force=False)
            if emp_ids:
                generate_team_summary(self.db, today, settings, tz_name=tz_name, force=False)
            self._last_auto_report_day = today

    def build_agent_tar_gz(self) -> bytes:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            for path in sorted(self.agent_dir.rglob("*")):
                if "__pycache__" in path.parts or path.name.endswith(".pyc") or path.name == ".DS_Store":
                    continue
                arcname = Path("agent") / path.relative_to(self.agent_dir)
                tf.add(path, arcname=str(arcname))
        return buf.getvalue()

    def build_agent_zip(self) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(self.agent_dir.rglob("*")):
                if "__pycache__" in path.parts or path.name.endswith(".pyc") or path.name == ".DS_Store":
                    continue
                if path.is_file():
                    arcname = (Path("agent") / path.relative_to(self.agent_dir)).as_posix()
                    zf.write(path, arcname=arcname)
        return buf.getvalue()


def make_handler(app: WorkPulseApp):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args) -> None:
            return

        def _read_body(self) -> bytes:
            length = int(self.headers.get("Content-Length") or "0")
            if length > MAX_REQUEST_BYTES:
                raise ValueError("Payload exceeds 2MB limit")
            raw = self.rfile.read(length) if length > 0 else b""
            if self.headers.get("Content-Encoding", "").lower() == "gzip" and raw:
                with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
                    raw = gz.read(MAX_DECOMPRESSED_BYTES + 1)
                if len(raw) > MAX_DECOMPRESSED_BYTES:
                    raise ValueError("Decompressed payload too large")
            return raw

        def _read_json(self) -> dict[str, Any]:
            raw = self._read_body()
            if not raw:
                return {}
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Expected JSON object")
            return data

        def _send_json(self, status: int, payload: Any, extra_headers: dict[str, str] | None = None) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, status: int, body: bytes, content_type: str, filename: str | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(body)

        def _current_admin(self) -> dict[str, Any] | None:
            raw_cookie = self.headers.get("Cookie", "")
            jar = cookies.SimpleCookie()
            try:
                jar.load(raw_cookie)
            except cookies.CookieError:
                return None
            morsel = jar.get(SESSION_COOKIE_NAME)
            if not morsel:
                return None
            return verify_session(app.secret, morsel.value)

        def _require_admin(self) -> dict[str, Any] | None:
            admin = self._current_admin()
            if not admin:
                self._send_json(401, {"error": "请先登录管理员账号"})
                return None
            return admin

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)
            tz_name = app.config.timezone

            try:
                if path == "/api/health":
                    self._send_json(200, {"ok": True, "version": "0.1.0", "time": now_iso(tz_name)})
                    return

                if path == "/api/auth/status":
                    admin = self._current_admin()
                    self._send_json(
                        200,
                        {
                            "initialized": app.has_admin(),
                            "authenticated": admin is not None,
                            "username": admin["username"] if admin else None,
                            "edition": "oss-single-admin",
                        },
                    )
                    return

                if path == "/api/agent/policy":
                    emp = app.authenticate_agent(self.headers.get("Authorization", ""))
                    if not emp:
                        self._send_json(401, {"error": "invalid_agent_token"})
                        return
                    settings = get_settings(app.db, tz_name)
                    self._send_json(200, {"policy": agent_policy_payload(settings)})
                    return

                if path == "/api/review/daily":
                    token = (qs.get("token") or [""])[0].strip()
                    day = (qs.get("date") or [today_str(tz_name)])[0].strip()
                    if not token:
                        self._send_json(400, {"error": "缺少访问凭证"})
                        return
                    with app.db.read() as conn:
                        emp = conn.execute("SELECT * FROM employees WHERE review_token=?", (token,)).fetchone()
                        if not emp:
                            self._send_json(404, {"error": "链接无效或已过期"})
                            return
                        employee = dict(emp)
                        rep = conn.execute(
                            "SELECT * FROM daily_reports WHERE employee_id=? AND day=?",
                            (employee["id"], day),
                        ).fetchone()
                        events = [
                            dict(r)
                            for r in conn.execute(
                                "SELECT id, kind, app, title, captured_at FROM events WHERE employee_id=? AND day=? ORDER BY id DESC LIMIT 50",
                                (employee["id"], day),
                            ).fetchall()
                        ]
                    settings = get_settings(app.db, tz_name)
                    self._send_json(
                        200,
                        {
                            "employee": {
                                "id": employee["id"],
                                "name": employee["name"],
                                "department": employee["department"],
                                "device_name": employee["device_name"],
                            },
                            "day": day,
                            "report_mode": settings.get("report_mode", "direct"),
                            "report": dict(rep) if rep else None,
                            "recent_events": events,
                        },
                    )
                    return

                if path == "/install.sh":
                    file_path = app.scripts_dir / "install.sh"
                    self._send_bytes(200, file_path.read_bytes(), "text/x-shellscript; charset=utf-8")
                    return

                if path == "/install.ps1":
                    file_path = app.scripts_dir / "install.ps1"
                    self._send_bytes(200, file_path.read_bytes(), "text/plain; charset=utf-8")
                    return

                if path == "/download/agent.tar.gz":
                    self._send_bytes(200, app.build_agent_tar_gz(), "application/gzip", "workpulse-agent.tar.gz")
                    return

                if path == "/download/agent.zip":
                    self._send_bytes(200, app.build_agent_zip(), "application/zip", "workpulse-agent.zip")
                    return

                # Admin authenticated GET endpoints
                if path == "/api/dashboard/overview":
                    if not self._require_admin():
                        return
                    day = (qs.get("date") or [today_str(tz_name)])[0]
                    settings = get_settings(app.db, tz_name)
                    with app.db.read() as conn:
                        emps = [dict(r) for r in conn.execute("SELECT * FROM employees WHERE status='active' ORDER BY created_at").fetchall()]
                        ev_rows = [dict(r) for r in conn.execute("SELECT * FROM events WHERE day=? ORDER BY id", (day,)).fetchall()]
                        reports = {
                            r["employee_id"]: dict(r)
                            for r in conn.execute("SELECT * FROM daily_reports WHERE day=?", (day,)).fetchall()
                        }
                        team_row = conn.execute("SELECT * FROM team_summaries WHERE day=?", (day,)).fetchone()
                    ev_map: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
                    for ev in ev_rows:
                        ev_map[ev["employee_id"]].append(ev)

                    counts = collections.Counter()
                    cards = []
                    base_url = app.resolve_base_url(self.headers.get("Host", ""))
                    for emp in emps:
                        comp = evaluate_employee_compliance(emp, ev_map.get(emp["id"], []), settings, tz_name=tz_name)
                        counts[comp["code"]] += 1
                        rep = reports.get(emp["id"])
                        cards.append(
                            {
                                "id": emp["id"],
                                "name": emp["name"],
                                "department": emp["department"],
                                "device_name": emp["device_name"],
                                "os_type": emp["os_type"],
                                "os_version": emp["os_version"],
                                "agent_version": emp["agent_version"],
                                "enrolled_at": emp["enrolled_at"],
                                "last_heartbeat_at": emp["last_heartbeat_at"],
                                "active_app": emp["active_app"],
                                "accessibility": bool(emp["accessibility"]),
                                "screen_recording": bool(emp["screen_recording"]),
                                "paused": bool(emp["paused"]),
                                "queue_backlog": emp["queue_backlog"],
                                "review_url": f"{base_url}/employee.html?token={emp['review_token']}&date={day}",
                                "compliance": comp,
                                "report": (
                                    {
                                        "status": rep["status"],
                                        "mode": rep["mode"],
                                        "generated_at": rep["generated_at"],
                                        "confirmed_at": rep["confirmed_at"],
                                        "generator": rep["generator"],
                                    }
                                    if rep
                                    else None
                                ),
                            }
                        )
                    self._send_json(
                        200,
                        {
                            "day": day,
                            "settings": {
                                "report_mode": settings["report_mode"],
                                "screenshot_ocr_enabled": settings["screenshot_ocr_enabled"],
                                "auto_report_time": settings["auto_report_time"],
                                "work_hours_enabled": settings["work_hours_enabled"],
                                "work_hours_start": settings["work_hours_start"],
                                "work_hours_end": settings["work_hours_end"],
                                "has_llm_api_key": bool(settings.get("llm_api_key")),
                            },
                            "summary_counts": {
                                "total": len(emps),
                                "active": counts["active"],
                                "paused": counts["paused"],
                                "permission_missing": counts["permission_missing"],
                                "offline": counts["offline"],
                                "never_seen": counts["never_seen"],
                                "outside_work_hours": counts["outside_work_hours"],
                            },
                            "employees": cards,
                            "team_summary": dict(team_row) if team_row else None,
                        },
                    )
                    return

                if path == "/api/employees":
                    if not self._require_admin():
                        return
                    base_url = app.resolve_base_url(self.headers.get("Host", ""))
                    with app.db.read() as conn:
                        emps = [dict(r) for r in conn.execute("SELECT * FROM employees ORDER BY created_at DESC").fetchall()]
                        codes = {}
                        for c in conn.execute("SELECT * FROM invite_codes WHERE used_at IS NULL ORDER BY created_at DESC").fetchall():
                            codes.setdefault(c["employee_id"], c["code"])
                    result = []
                    for e in emps:
                        code = codes.get(e["id"], "")
                        item = {
                            k: e[k]
                            for k in (
                                "id",
                                "name",
                                "department",
                                "status",
                                "device_name",
                                "os_type",
                                "os_version",
                                "agent_version",
                                "created_at",
                                "enrolled_at",
                                "last_heartbeat_at",
                                "paused",
                                "accessibility",
                                "screen_recording",
                            )
                        }
                        item["review_url"] = f"{base_url}/employee.html?token={e['review_token']}"
                        if code:
                            item["pending_onboarding"] = app.build_onboarding_info(e, code, base_url)
                        result.append(item)
                    self._send_json(200, {"employees": result})
                    return

                if path.startswith("/api/employees/") and path.endswith("/timeline"):
                    if not self._require_admin():
                        return
                    parts = path.strip("/").split("/")
                    if len(parts) != 4:
                        self._send_json(404, {"error": "not_found"})
                        return
                    emp_id = parts[2]
                    day = (qs.get("date") or [today_str(tz_name)])[0]
                    kind_filter = (qs.get("kind") or [""])[0].strip()
                    query_text = (qs.get("q") or [""])[0].strip().lower()
                    limit = min(500, max(1, int((qs.get("limit") or ["200"])[0])))

                    sql = "SELECT * FROM events WHERE employee_id=? AND day=?"
                    params: list[Any] = [emp_id, day]
                    if kind_filter:
                        if kind_filter == "control":
                            sql += " AND kind IN ('pause','resume','permission_change','gap','source_error','locked','unlocked')"
                        else:
                            sql += " AND kind=?"
                            params.append(kind_filter)
                    if query_text:
                        sql += " AND (lower(title) LIKE ? OR lower(text) LIKE ? OR lower(app) LIKE ?)"
                        like = f"%{query_text}%"
                        params.extend([like, like, like])
                    sql += " ORDER BY id DESC LIMIT ?"
                    params.append(limit)
                    with app.db.read() as conn:
                        emp = conn.execute("SELECT id, name, department, os_type, device_name FROM employees WHERE id=?", (emp_id,)).fetchone()
                        if not emp:
                            self._send_json(404, {"error": "员工不存在"})
                            return
                        rows = []
                        for r in conn.execute(sql, params).fetchall():
                            item = dict(r)
                            item["payload"] = json_loads_safe(item.pop("payload", "{}"), {})
                            rows.append(item)
                    self._send_json(200, {"employee": dict(emp), "day": day, "events": rows})
                    return

                if path == "/api/reports":
                    if not self._require_admin():
                        return
                    day = (qs.get("date") or [today_str(tz_name)])[0]
                    with app.db.read() as conn:
                        rows = [
                            dict(r)
                            for r in conn.execute(
                                """
                                SELECT dr.*, e.name AS employee_name, e.department, e.os_type, e.review_token
                                FROM daily_reports dr
                                JOIN employees e ON e.id = dr.employee_id
                                WHERE dr.day=?
                                ORDER BY e.name
                                """,
                                (day,),
                            ).fetchall()
                        ]
                        team = conn.execute("SELECT * FROM team_summaries WHERE day=?", (day,)).fetchone()
                    for r in rows:
                        r["metadata"] = json_loads_safe(r.get("metadata"), {})
                    self._send_json(200, {"day": day, "reports": rows, "team_summary": dict(team) if team else None})
                    return

                if path == "/api/reports/team":
                    if not self._require_admin():
                        return
                    day = (qs.get("date") or [today_str(tz_name)])[0]
                    with app.db.read() as conn:
                        row = conn.execute("SELECT * FROM team_summaries WHERE day=?", (day,)).fetchone()
                    self._send_json(200, {"day": day, "summary": dict(row) if row else None})
                    return

                if path == "/api/settings":
                    if not self._require_admin():
                        return
                    self._send_json(200, {"settings": get_public_settings(app.db, tz_name)})
                    return

                # Static web UI
                if path == "/" or path == "":
                    rel = "index.html"
                else:
                    rel = path.lstrip("/")
                target = (app.static_dir / rel).resolve()
                if not target.is_relative_to(app.static_dir.resolve()) or not target.is_file():
                    self._send_json(404, {"error": "not_found"})
                    return
                ctype, _ = mimetypes.guess_type(str(target))
                self._send_bytes(200, target.read_bytes(), ctype or "application/octet-stream")

            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"error": f"服务器内部错误: {exc}"})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            tz_name = app.config.timezone

            try:
                data = self._read_json()

                if path == "/api/auth/setup":
                    if app.has_admin() and not app.plugins.auth.allow_multi_admin:
                        self._send_json(403, {"error": "开源单管理员版仅允许初始化 1 个管理员账号"})
                        return
                    username = str(data.get("username") or "admin").strip()
                    password = str(data.get("password") or "")
                    if len(username) < 2 or len(password) < 6:
                        self._send_json(400, {"error": "用户名至少 2 位，密码至少 6 位"})
                        return
                    with app.db.write() as conn:
                        conn.execute(
                            "INSERT INTO admins(username, password_hash, role, created_at) VALUES(?, ?, 'owner', ?)",
                            (username, hash_password(password), now_iso(tz_name)),
                        )
                        row = conn.execute("SELECT id, username FROM admins WHERE username=?", (username,)).fetchone()
                    token = sign_session(app.secret, row["id"], row["username"])
                    self._send_json(
                        200,
                        {"ok": True, "username": row["username"]},
                        {"Set-Cookie": f"{SESSION_COOKIE_NAME}={token}; HttpOnly; SameSite=Lax; Path=/"},
                    )
                    return

                if path == "/api/auth/login":
                    username = str(data.get("username") or "").strip()
                    password = str(data.get("password") or "")
                    with app.db.read() as conn:
                        row = conn.execute("SELECT id, username, password_hash FROM admins WHERE username=?", (username,)).fetchone()
                    if not row or not verify_password(password, row["password_hash"]):
                        self._send_json(401, {"error": "用户名或密码错误"})
                        return
                    token = sign_session(app.secret, row["id"], row["username"])
                    self._send_json(
                        200,
                        {"ok": True, "username": row["username"]},
                        {"Set-Cookie": f"{SESSION_COOKIE_NAME}={token}; HttpOnly; SameSite=Lax; Path=/"},
                    )
                    return

                if path == "/api/auth/logout":
                    self._send_json(
                        200,
                        {"ok": True},
                        {"Set-Cookie": f"{SESSION_COOKIE_NAME}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"},
                    )
                    return

                # Agent enrollment & ingestion
                if path == "/api/agent/enroll":
                    code = str(data.get("invite_code") or "").strip().upper()
                    if not code:
                        self._send_json(400, {"error": "缺少绑定码 invite_code"})
                        return
                    if not data.get("disclosure_accepted", False):
                        self._send_json(400, {"error": "必须确认透明运行与隐私告知书"})
                        return
                    now = now_iso(tz_name)
                    with app.db.write() as conn:
                        inv = conn.execute("SELECT * FROM invite_codes WHERE code=?", (code,)).fetchone()
                        if not inv:
                            self._send_json(404, {"error": "绑定码不存在"})
                            return
                        if inv["used_at"]:
                            self._send_json(409, {"error": "该绑定码已被使用，请在后台重新生成"})
                            return
                        if inv["expires_at"] < now:
                            self._send_json(410, {"error": "绑定码已过期"})
                            return
                        emp = conn.execute("SELECT * FROM employees WHERE id=?", (inv["employee_id"],)).fetchone()
                        if not emp:
                            self._send_json(404, {"error": "员工账号不存在"})
                            return
                        agent_token = generate_agent_token()
                        conn.execute(
                            """
                            UPDATE employees
                            SET device_name=?, os_type=?, os_version=?, agent_version=?,
                                agent_token_hash=?, enrolled_at=?
                            WHERE id=?
                            """,
                            (
                                str(data.get("device_name") or "未命名设备")[:120],
                                str(data.get("os_type") or "unknown")[:32],
                                str(data.get("os_version") or "")[:64],
                                str(data.get("agent_version") or "0.1.0")[:32],
                                hash_token(agent_token),
                                now,
                                emp["id"],
                            ),
                        )
                        conn.execute("UPDATE invite_codes SET used_at=? WHERE code=?", (now, code))
                    settings = get_settings(app.db, tz_name)
                    base_url = app.resolve_base_url(self.headers.get("Host", ""))
                    self._send_json(
                        200,
                        {
                            "employee_id": emp["id"],
                            "employee_name": emp["name"],
                            "agent_token": agent_token,
                            "review_url": f"{base_url}/employee.html?token={emp['review_token']}",
                            "policy": agent_policy_payload(settings),
                        },
                    )
                    return

                if path == "/api/agent/heartbeat":
                    emp = app.authenticate_agent(self.headers.get("Authorization", ""))
                    if not emp:
                        self._send_json(401, {"error": "invalid_agent_token"})
                        return
                    now = now_iso(tz_name)
                    with app.db.write() as conn:
                        conn.execute(
                            """
                            UPDATE employees
                            SET last_heartbeat_at=?, last_heartbeat_unix=?,
                                paused=?, suspended=?, accessibility=?, screen_recording=?,
                                active_app=?, queue_backlog=?, source_errors=?, outside_work_hours=?,
                                os_version=COALESCE(NULLIF(?, ''), os_version),
                                agent_version=COALESCE(NULLIF(?, ''), agent_version)
                            WHERE id=?
                            """,
                            (
                                now,
                                time.time(),
                                int(bool(data.get("paused", False))),
                                int(bool(data.get("suspended", False))),
                                int(bool(data.get("accessibility", False))),
                                int(bool(data.get("screen_recording", False))),
                                str(data.get("active_app") or "")[:120],
                                int(data.get("queue_backlog", 0)),
                                json.dumps(data.get("source_errors") or {}, ensure_ascii=False)[:4000],
                                int(bool(data.get("outside_work_hours", False))),
                                str(data.get("os_version") or "")[:64],
                                str(data.get("agent_version") or "")[:32],
                                emp["id"],
                            ),
                        )
                    settings = get_settings(app.db, tz_name)
                    self._send_json(200, {"ok": True, "server_time": now, "policy": agent_policy_payload(settings)})
                    return

                if path == "/api/agent/events":
                    emp = app.authenticate_agent(self.headers.get("Authorization", ""))
                    if not emp:
                        self._send_json(401, {"error": "invalid_agent_token"})
                        return
                    raw_events = data.get("events")
                    if not isinstance(raw_events, list):
                        self._send_json(400, {"error": "events must be a list"})
                        return
                    accepted = 0
                    duplicates = 0
                    with app.db.write() as conn:
                        for ev in raw_events[:500]:
                            if not isinstance(ev, dict):
                                continue
                            uid = str(ev.get("client_uid") or "")
                            if not uid:
                                continue
                            captured_at = str(ev.get("captured_at") or now_iso(tz_name))
                            day = str(ev.get("day") or captured_at[:10])
                            kind = str(ev.get("kind") or "activity")[:40]
                            app_name = str(ev.get("app") or "")[:120]
                            title = redact_text(str(ev.get("title") or ""))[:500]
                            text = redact_text(str(ev.get("text") or ""))[:16000]
                            payload = dict(ev.get("payload") or {})
                            if payload.get("url"):
                                payload["url"] = clean_url(str(payload["url"]))
                            # Never store raw screenshot file references or binary data on server
                            payload.pop("image_base64", None)
                            payload.pop("raw_bytes", None)
                            cur = conn.execute(
                                """
                                INSERT OR IGNORE INTO events(
                                    employee_id, client_uid, day, captured_at, occurred_at,
                                    kind, app, title, text, payload
                                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    emp["id"],
                                    uid,
                                    day,
                                    captured_at,
                                    ev.get("occurred_at"),
                                    kind,
                                    app_name,
                                    title,
                                    text,
                                    json.dumps(payload, ensure_ascii=False)[:32000],
                                ),
                            )
                            if cur.rowcount:
                                accepted += 1
                            else:
                                duplicates += 1
                    self._send_json(200, {"ok": True, "accepted": accepted, "duplicates": duplicates})
                    return

                # Employee review confirmation
                if path == "/api/review/confirm":
                    token = str(data.get("token") or "").strip()
                    day = str(data.get("day") or today_str(tz_name)).strip()
                    if not token:
                        self._send_json(400, {"error": "缺少访问凭证"})
                        return
                    with app.db.read() as conn:
                        emp = conn.execute("SELECT * FROM employees WHERE review_token=?", (token,)).fetchone()
                    if not emp:
                        self._send_json(404, {"error": "链接无效或已过期"})
                        return
                    updated = confirm_employee_report(
                        app.db,
                        emp["id"],
                        day,
                        employee_note=str(data.get("employee_note") or ""),
                        edited_markdown=str(data.get("edited_markdown") or ""),
                        tz_name=tz_name,
                    )
                    if not updated:
                        self._send_json(404, {"error": "当天日报尚未生成，请稍后再试"})
                        return
                    settings = get_settings(app.db, tz_name)
                    threading.Thread(
                        target=generate_team_summary,
                        args=(app.db, day, settings),
                        kwargs={"tz_name": tz_name, "force": True},
                        daemon=True,
                    ).start()
                    self._send_json(200, {"ok": True, "report": updated})
                    return

                # Admin POST endpoints
                if path == "/api/employees":
                    if not self._require_admin():
                        return
                    name = str(data.get("name") or "").strip()
                    dept = str(data.get("department") or "").strip()
                    if not name:
                        self._send_json(400, {"error": "请填写员工姓名"})
                        return
                    emp_id = "emp_" + uuid.uuid4().hex[:10]
                    review_token = generate_review_token()
                    now = now_iso(tz_name)
                    invite_code = generate_invite_code()
                    expires = (
                        __import__("datetime").datetime.fromisoformat(now) + __import__("datetime").timedelta(days=7)
                    ).isoformat(timespec="seconds")
                    with app.db.write() as conn:
                        conn.execute(
                            """
                            INSERT INTO employees(id, name, department, status, review_token, created_at)
                            VALUES(?, ?, ?, 'active', ?, ?)
                            """,
                            (emp_id, name[:64], dept[:64], review_token, now),
                        )
                        conn.execute(
                            "INSERT INTO invite_codes(code, employee_id, created_at, expires_at) VALUES(?, ?, ?, ?)",
                            (invite_code, emp_id, now, expires),
                        )
                        emp = dict(conn.execute("SELECT * FROM employees WHERE id=?", (emp_id,)).fetchone())
                    base_url = app.resolve_base_url(self.headers.get("Host", ""))
                    self._send_json(
                        200,
                        {
                            "employee": emp,
                            "onboarding": app.build_onboarding_info(emp, invite_code, base_url),
                        },
                    )
                    return

                if path.startswith("/api/employees/") and path.endswith("/invite"):
                    if not self._require_admin():
                        return
                    emp_id = path.strip("/").split("/")[2]
                    now = now_iso(tz_name)
                    invite_code = generate_invite_code()
                    expires = (
                        __import__("datetime").datetime.fromisoformat(now) + __import__("datetime").timedelta(days=7)
                    ).isoformat(timespec="seconds")
                    with app.db.write() as conn:
                        emp = conn.execute("SELECT * FROM employees WHERE id=?", (emp_id,)).fetchone()
                        if not emp:
                            self._send_json(404, {"error": "员工不存在"})
                            return
                        conn.execute(
                            "INSERT INTO invite_codes(code, employee_id, created_at, expires_at) VALUES(?, ?, ?, ?)",
                            (invite_code, emp_id, now, expires),
                        )
                        emp_d = dict(emp)
                    base_url = app.resolve_base_url(self.headers.get("Host", ""))
                    self._send_json(200, {"onboarding": app.build_onboarding_info(emp_d, invite_code, base_url)})
                    return

                if path == "/api/reports/generate":
                    if not self._require_admin():
                        return
                    day = str(data.get("date") or today_str(tz_name))
                    target_emp = data.get("employee_id")
                    force = bool(data.get("force", False))
                    settings = get_settings(app.db, tz_name)
                    if target_emp:
                        emp_ids = [str(target_emp)]
                    else:
                        with app.db.read() as conn:
                            emp_ids = [r[0] for r in conn.execute("SELECT id FROM employees WHERE status='active'").fetchall()]
                    generated = []
                    for eid in emp_ids:
                        rep = generate_employee_report(app.db, eid, day, settings, tz_name=tz_name, force=force)
                        if rep:
                            generated.append(rep)
                    team = generate_team_summary(app.db, day, settings, tz_name=tz_name, force=force)
                    self._send_json(200, {"ok": True, "count": len(generated), "team_summary": team})
                    return

                if path == "/api/reports/team/generate":
                    if not self._require_admin():
                        return
                    day = str(data.get("date") or today_str(tz_name))
                    force = bool(data.get("force", True))
                    settings = get_settings(app.db, tz_name)
                    team = generate_team_summary(app.db, day, settings, tz_name=tz_name, force=force)
                    self._send_json(200, {"ok": True, "summary": team})
                    return

                if path == "/api/settings/test-llm":
                    if not self._require_admin():
                        return
                    saved = get_settings(app.db, tz_name)
                    base_url = str(data.get("llm_base_url") or saved.get("llm_base_url") or "").strip()
                    model = str(data.get("llm_model") or saved.get("llm_model") or "deepseek-chat").strip()
                    api_key = str(data.get("llm_api_key") or "").strip()
                    if not api_key or "****" in api_key:
                        api_key = saved.get("llm_api_key", "")
                    if not base_url or not api_key:
                        self._send_json(400, {"error": "请先填写 API 地址（Base URL）和 API Key"})
                        return
                    reply = call_openai_compatible(
                        base_url,
                        api_key,
                        model,
                        [{"role": "user", "content": "请仅回复：WorkPulse AI 接口连通正常"}],
                        timeout=25,
                    )
                    self._send_json(200, {"ok": True, "reply": reply[:200]})
                    return

                self._send_json(404, {"error": "not_found"})

            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})

        def do_PUT(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path != "/api/settings":
                self._send_json(404, {"error": "not_found"})
                return
            if not self._require_admin():
                return
            try:
                data = self._read_json()
                updated = update_settings(app.db, data, app.config.timezone)
                self._send_json(200, {"ok": True, "settings": updated})
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})

        def do_PATCH(self) -> None:
            parsed = urlparse(self.path)
            if not parsed.path.startswith("/api/employees/"):
                self._send_json(404, {"error": "not_found"})
                return
            if not self._require_admin():
                return
            emp_id = parsed.path.strip("/").split("/")[2]
            try:
                data = self._read_json()
                fields, params = [], []
                if "name" in data and str(data["name"]).strip():
                    fields.append("name=?"); params.append(str(data["name"]).strip()[:64])
                if "department" in data:
                    fields.append("department=?"); params.append(str(data["department"]).strip()[:64])
                if "status" in data and data["status"] in ("active", "archived"):
                    fields.append("status=?"); params.append(data["status"])
                if not fields:
                    self._send_json(400, {"error": "没有可更新的字段"})
                    return
                params.append(emp_id)
                with app.db.write() as conn:
                    cur = conn.execute(f"UPDATE employees SET {', '.join(fields)} WHERE id=?", params)
                    if not cur.rowcount:
                        self._send_json(404, {"error": "员工不存在"})
                        return
                    row = dict(conn.execute("SELECT * FROM employees WHERE id=?", (emp_id,)).fetchone())
                self._send_json(200, {"ok": True, "employee": row})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            if not parsed.path.startswith("/api/employees/"):
                self._send_json(404, {"error": "not_found"})
                return
            if not self._require_admin():
                return
            emp_id = parsed.path.strip("/").split("/")[2]
            with app.db.write() as conn:
                cur = conn.execute("DELETE FROM employees WHERE id=?", (emp_id,))
            if not cur.rowcount:
                self._send_json(404, {"error": "员工不存在"})
                return
            self._send_json(200, {"ok": True})

    return Handler


def create_server(config: ServerConfig) -> tuple[ThreadingHTTPServer, WorkPulseApp, threading.Event]:
    app = WorkPulseApp(config)
    httpd = ThreadingHTTPServer((config.host, config.port), make_handler(app))
    httpd.daemon_threads = True
    stop_event = threading.Event()

    def scheduler_loop():
        while not stop_event.wait(30):
            try:
                app.run_scheduler_tick()
            except Exception:
                pass

    threading.Thread(target=scheduler_loop, daemon=True, name="workpulse-scheduler").start()
    return httpd, app, stop_event
