"""Unit tests for WorkPulse central server: auth, compliance states, redaction, reports, installers."""
from http import cookies
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from server.app import create_server
from server.compliance import evaluate_employee_compliance
from server.config import ServerConfig
from server.db import today_str
from server.redact import clean_url, redact_text


class _CookieClient:
    def __init__(self, base_url: str):
        self.base_url = base_url
        self.cookie_header = ""

    def request(self, method: str, path: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, bytes]:
        hdrs = dict(headers or {})
        if self.cookie_header:
            hdrs["Cookie"] = self.cookie_header
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                sc = resp.headers.get("Set-Cookie")
                if sc:
                    jar = cookies.SimpleCookie()
                    jar.load(sc)
                    self.cookie_header = "; ".join(f"{k}={v.value}" for k, v in jar.items())
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def json(self, method: str, path: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, dict]:
        code, raw = self.request(method, path, body, headers)
        return code, json.loads(raw.decode("utf-8"))


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wp-test-srv-")
        cfg = ServerConfig.from_env(host="127.0.0.1", port=0, data_dir=self.tmp.name)
        self.httpd, self.app, self.stop_ev = create_server(cfg)
        port = self.httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.client = _CookieClient(self.base_url)

    def tearDown(self):
        self.stop_ev.set()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def test_single_admin_setup_and_auth(self):
        code, status = self.client.json("GET", "/api/auth/status")
        self.assertEqual(code, 200)
        self.assertFalse(status["initialized"])

        code, res = self.client.json("POST", "/api/auth/setup", {"username": "admin", "password": "secret123"})
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])

        # OSS single admin enforcement: second setup call must fail with 403
        code2, _ = self.client.json("POST", "/api/auth/setup", {"username": "boss2", "password": "secret123"})
        self.assertEqual(code2, 403)

        # Unauthenticated dashboard access fails
        anon = _CookieClient(self.base_url)
        c, _ = anon.json("GET", "/api/dashboard/overview")
        self.assertEqual(c, 401)

    def test_redaction_rules(self):
        raw = "sk-AbCdEf1234567890XYZ password=mysecret 手机 13812345678 验证码：482910"
        cleaned = redact_text(raw)
        self.assertNotIn("sk-AbCdEf1234567890XYZ", cleaned)
        self.assertNotIn("mysecret", cleaned)
        self.assertNotIn("13812345678", cleaned)
        self.assertNotIn("482910", cleaned)
        self.assertIn("[密钥已遮去]", cleaned)
        self.assertIn("[手机号已遮去]", cleaned)

        url = clean_url("https://example.com/auth?token=abc123&page=2")
        self.assertIn("page=2", url)
        self.assertNotIn("abc123", url)

    def test_compliance_all_states(self):
        now = time.time()
        policy = {"screenshot_ocr_enabled": True}

        self.assertEqual(
            evaluate_employee_compliance({"enrolled_at": None, "last_heartbeat_unix": None}, [], policy, now)["code"],
            "never_seen",
        )
        self.assertEqual(
            evaluate_employee_compliance({"enrolled_at": "2026-11-27", "last_heartbeat_unix": now - 500}, [], policy, now)["code"],
            "offline",
        )
        self.assertEqual(
            evaluate_employee_compliance({"last_heartbeat_unix": now - 5, "paused": 1, "accessibility": 1, "screen_recording": 1}, [], policy, now)["code"],
            "paused",
        )
        self.assertEqual(
            evaluate_employee_compliance({"last_heartbeat_unix": now - 5, "outside_work_hours": 1, "accessibility": 1, "screen_recording": 1}, [], policy, now)["code"],
            "outside_work_hours",
        )
        missing = evaluate_employee_compliance(
            {"last_heartbeat_unix": now - 5, "accessibility": 1, "screen_recording": 0}, [], policy, now
        )
        self.assertEqual(missing["code"], "permission_missing")
        self.assertIn("屏幕录制权限", missing["missing_permissions"])
        self.assertEqual(
            evaluate_employee_compliance({"last_heartbeat_unix": now - 5, "accessibility": 1, "screen_recording": 1}, [], policy, now)["code"],
            "active",
        )

    def test_settings_key_masking_and_install_endpoints(self):
        self.client.json("POST", "/api/auth/setup", {"username": "admin", "password": "secret123"})
        code, s = self.client.json("GET", "/api/settings")
        self.assertEqual(code, 200)
        self.assertTrue(s["settings"]["screenshot_ocr_enabled"])  # Default ON for new employees

        # Save secret key, confirm GET masks it, and masked PUT preserves original key
        self.client.json("PUT", "/api/settings", {"llm_api_key": "sk-real-secret-99887766", "report_mode": "employee_review"})
        _, s2 = self.client.json("GET", "/api/settings")
        self.assertIn("****", s2["settings"]["llm_api_key"])
        self.assertNotIn("998877", s2["settings"]["llm_api_key"][3:-4])

        # Re-save with masked value from UI
        self.client.json("PUT", "/api/settings", {"llm_api_key": s2["settings"]["llm_api_key"], "report_mode": "direct"})
        from server.policy import get_settings
        raw_settings = get_settings(self.app.db)
        self.assertEqual(raw_settings["llm_api_key"], "sk-real-secret-99887766")
        self.assertEqual(raw_settings["report_mode"], "direct")

        # Installer distribution routes
        for route in ("/install.sh", "/install.ps1", "/download/agent.tar.gz", "/download/agent.zip"):
            c, body = self.client.request("GET", route)
            self.assertEqual(c, 200, route)
            self.assertGreater(len(body), 100, route)

    def test_overdue_review_auto_publish(self):
        self.client.json("POST", "/api/auth/setup", {"username": "admin", "password": "secret123"})
        self.client.json("PUT", "/api/settings", {"report_mode": "employee_review", "review_deadline_minutes": 10})
        _, emp_res = self.client.json("POST", "/api/employees", {"name": "测试员", "department": "研发"})
        emp_id = emp_res["employee"]["id"]
        day = today_str()
        self.client.json("POST", "/api/reports/generate", {"date": day, "employee_id": emp_id})

        # Force deadline into the past and verify scheduler auto-publishes
        with self.app.db.write() as conn:
            conn.execute(
                "UPDATE daily_reports SET review_deadline_at='2020-01-01T00:00:00+08:00' WHERE employee_id=? AND day=?",
                (emp_id, day),
            )
        self.app.run_scheduler_tick()
        _, reps = self.client.json("GET", f"/api/reports?date={day}")
        self.assertEqual(reps["reports"][0]["status"], "auto_published")

    def test_reconfirm_note_and_force_regen_reset(self):
        from server.ai_report import confirm_employee_report, generate_employee_report
        from server.policy import get_settings

        self.client.json("POST", "/api/auth/setup", {"username": "admin", "password": "secret123"})
        self.client.json("PUT", "/api/settings", {"report_mode": "employee_review"})
        _, emp_res = self.client.json("POST", "/api/employees", {"name": "林测试", "department": "设计"})
        emp_id = emp_res["employee"]["id"]
        day = today_str()
        settings = get_settings(self.app.db)

        generate_employee_report(self.app.db, emp_id, day, settings, force=True)
        first = confirm_employee_report(self.app.db, emp_id, day, employee_note="第一版补充说明")
        self.assertIn("第一版补充说明", first["final_markdown"])
        self.assertIsNotNone(first["confirmed_at"])

        # Re-submitting with edited note cleanly replaces old note without duplicating or dropping
        second = confirm_employee_report(
            self.app.db,
            emp_id,
            day,
            employee_note="第二版更新说明",
            edited_markdown=first["final_markdown"],
        )
        self.assertNotIn("第一版补充说明", second["final_markdown"])
        self.assertIn("第二版更新说明", second["final_markdown"])
        self.assertEqual(second["final_markdown"].count("员工补充说明"), 1)

        # Force regen resets employee_note and confirmed_at
        regen = generate_employee_report(self.app.db, emp_id, day, settings, force=True)
        self.assertEqual(regen["employee_note"], "")
        self.assertIsNone(regen["confirmed_at"])


if __name__ == "__main__":
    unittest.main()
