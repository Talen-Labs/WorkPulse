"""End-to-end integration test: enroll -> heartbeat -> gzip upload -> timeline -> direct/review AI reports + LLM mock."""
from http import cookies
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.common.local_store import LocalStore
from agent.common.uploader import enroll, flush_events, send_heartbeat
from server.app import create_server
from server.config import ServerConfig
from server.db import today_str


class _AdminClient:
    def __init__(self, base_url: str):
        self.base_url = base_url
        self.cookie = ""

    def json(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        hdrs = {}
        if self.cookie:
            hdrs["Cookie"] = self.cookie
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
                    self.cookie = "; ".join(f"{k}={v.value}" for k, v in jar.items())
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))


class EndToEndTestCase(unittest.TestCase):
    def setUp(self):
        self.srv_tmp = tempfile.TemporaryDirectory(prefix="wp-e2e-srv-")
        self.agt_tmp = tempfile.TemporaryDirectory(prefix="wp-e2e-agt-")
        cfg = ServerConfig.from_env(host="127.0.0.1", port=0, data_dir=self.srv_tmp.name)
        self.httpd, self.app, self.stop_ev = create_server(cfg)
        self.base_url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.admin = _AdminClient(self.base_url)

    def tearDown(self):
        self.stop_ev.set()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.srv_tmp.cleanup()
        self.agt_tmp.cleanup()

    def test_full_agent_to_boss_and_employee_review_flow(self):
        # 1. Admin setup & create employee
        self.admin.json("POST", "/api/auth/setup", {"username": "admin", "password": "password123"})
        _, emp_res = self.admin.json("POST", "/api/employees", {"name": "李明", "department": "市场组"})
        emp_id = emp_res["employee"]["id"]
        invite = emp_res["onboarding"]["invite_code"]
        review_token = emp_res["employee"]["review_token"]

        # 2. Employee enrolls via agent uploader
        agt_home = Path(self.agt_tmp.name)
        cfg = enroll(self.base_url, invite, home=agt_home, disclosure_accepted=True)
        self.assertEqual(cfg["employee_id"], emp_id)

        # 3. Agent sends heartbeat & checks default screenshot_ocr_enabled=True
        hb = send_heartbeat(
            cfg,
            {"accessibility": True, "screen_recording": True, "paused": False, "active_app": "Keynote"},
            home=agt_home,
        )
        self.assertTrue(hb["policy"]["screenshot_ocr_enabled"])

        # 4. Agent buffers events locally & flushes gzip batch to server
        store = LocalStore(agt_home)
        store.add_event("file_change", {"path": "/tmp/Q4报价.pptx", "title": "Q4报价.pptx", "action": "修改", "slide_count": 16, "text": "客户报价单更新"})
        store.add_event("activity", {"app": "Keynote", "window_title": "Q4报价.pptx"})
        sent = flush_events(cfg, store)
        self.assertEqual(sent, 2)
        self.assertEqual(store.pending_count(), 0)
        store.close()

        # 5. Boss checks overview & timeline
        day = today_str()
        _, ov = self.admin.json("GET", f"/api/dashboard/overview?date={day}")
        self.assertEqual(ov["summary_counts"]["active"], 1)
        _, tl = self.admin.json("GET", f"/api/employees/{emp_id}/timeline?date={day}")
        self.assertEqual(len(tl["events"]), 2)

        # 6. Direct mode report generation
        _, gen1 = self.admin.json("POST", "/api/reports/generate", {"date": day, "force": True})
        self.assertEqual(gen1["count"], 1)
        _, reps1 = self.admin.json("GET", f"/api/reports?date={day}")
        self.assertEqual(reps1["reports"][0]["status"], "published")
        self.assertIn("Q4报价.pptx", reps1["reports"][0]["final_markdown"])

        # 7. Switch to employee_review mode + mock OpenAI LLM server
        class MockLLM(BaseHTTPRequestHandler):
            def log_message(self, *args): return
            def do_POST(self):
                _ = self.rfile.read(int(self.headers.get("Content-Length") or "0"))
                body = json.dumps({
                    "choices": [{"message": {"content": "### AI 汇总日报\n- 完成 `Q4报价.pptx`（16 页）核心报价调整。"}}]
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        llm_srv = HTTPServer(("127.0.0.1", 0), MockLLM)
        threading.Thread(target=llm_srv.serve_forever, daemon=True).start()
        try:
            llm_url = f"http://127.0.0.1:{llm_srv.server_address[1]}/v1"
            self.admin.json("PUT", "/api/settings", {
                "report_mode": "employee_review",
                "llm_base_url": llm_url,
                "llm_model": "mock-deepseek",
                "llm_api_key": "sk-mock-1234567890",
            })
            code_test, test_res = self.admin.json("POST", "/api/settings/test-llm", {})
            self.assertEqual(code_test, 200)
            self.assertTrue(test_res["ok"])

            self.admin.json("POST", "/api/reports/generate", {"date": day, "force": True})
            _, rev = self.admin.json("GET", f"/api/review/daily?token={review_token}&date={day}")
            self.assertEqual(rev["report"]["status"], "draft_pending_review")
            self.assertIn("AI 汇总日报", rev["report"]["final_markdown"])

            # Employee confirms with supplementary note
            _, conf = self.admin.json("POST", "/api/review/confirm", {
                "token": review_token,
                "day": day,
                "employee_note": "下午已和李总电话确认交付周期。",
            })
            self.assertEqual(conf["report"]["status"], "confirmed")
            self.assertIn("电话确认交付周期", conf["report"]["final_markdown"])
        finally:
            llm_srv.shutdown()
            llm_srv.server_close()


if __name__ == "__main__":
    unittest.main()
