#!/usr/bin/env python3
"""Seed fictional team demo data into a WorkPulse data directory."""
import argparse
import datetime as dt
import json
from pathlib import Path
import shutil
import sys
import time
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from server.ai_report import confirm_employee_report, generate_employee_report, generate_team_summary
from server.auth import generate_agent_token, generate_invite_code, generate_review_token, hash_password, hash_token
from server.config import ServerConfig
from server.db import Database, today_str
from server.policy import get_settings, update_settings

TZ = ZoneInfo("Asia/Shanghai")


def seed_demo(
    data_dir: Path, admin_password: str = "workpulse123", reset: bool = True, language: str = "zh-CN",
) -> dict:
    english = language == "en"
    if reset and data_dir.exists():
        shutil.rmtree(data_dir)
    cfg = ServerConfig.from_env(data_dir=str(data_dir))
    db = Database(cfg.data_dir)
    day = today_str(cfg.timezone)
    now_ts = time.time()
    base_dt = dt.datetime.now(TZ)

    def ts_ago(minutes: int) -> str:
        return (base_dt - dt.timedelta(minutes=minutes)).isoformat(timespec="seconds")

    with db.write() as conn:
        conn.execute(
            "INSERT INTO admins(username, password_hash, role, created_at) VALUES(?, ?, 'owner', ?)",
            ("admin", hash_password(admin_password), ts_ago(300)),
        )

    update_settings(
        db,
        {
            "company_name": "Northstar Studio" if english else "星火数字团队",
            "report_language": language,
            "report_mode": "employee_review",
            "auto_report_time": "18:00",
            "review_deadline_minutes": 90,
            "screenshot_ocr_enabled": True,
            "work_hours_enabled": True,
            "work_hours_start": "09:00",
            "work_hours_end": "19:00",
        },
        cfg.timezone,
    )
    settings = get_settings(db, cfg.timezone)

    employees = [
        {
            "id": "emp_linxiao",
            "name": "Maya Chen" if english else "林晓",
            "department": "Product Design" if english else "产品设计组",
            "device_name": "MAYA-MACBOOK" if english else "LinXiao-MacBookPro",
            "os_type": "macOS",
            "os_version": "macOS 15.1",
            "last_hb_unix": now_ts - 18,
            "paused": 0,
            "ax": 1,
            "scr": 1,
            "active_app": "Keynote",
        },
        {
            "id": "emp_chenyuan",
            "name": "Alex Rivera" if english else "陈远",
            "department": "Engineering" if english else "研发工程组",
            "device_name": "ALEX-PC" if english else "CHENYUAN-PC",
            "os_type": "Windows",
            "os_version": "Windows 11 23H2",
            "last_hb_unix": now_ts - 25,
            "paused": 0,
            "ax": 1,
            "scr": 1,
            "active_app": "Cursor.exe",
        },
        {
            "id": "emp_zhoumin",
            "name": "Jordan Park" if english else "周敏",
            "department": "Content Operations" if english else "内容运营组",
            "device_name": "JORDAN-PC" if english else "ZHOUMIN-WIN",
            "os_type": "Windows",
            "os_version": "Windows 11 24H2",
            "last_hb_unix": now_ts - 22,
            "paused": 1,
            "ax": 1,
            "scr": 1,
            "active_app": "",
        },
        {
            "id": "emp_zhaokai",
            "name": "Sam Lee" if english else "赵凯",
            "department": "Video Production" if english else "视频剪辑组",
            "device_name": "SAM-STUDIO" if english else "ZhaoKai-StudioMac",
            "os_type": "macOS",
            "os_version": "macOS 14.6",
            "last_hb_unix": now_ts - 31,
            "paused": 0,
            "ax": 1,
            "scr": 0,  # Missing screen recording permission
            "active_app": "JianyingPro",
        },
        {
            "id": "emp_wuhao",
            "name": "Riley Brooks" if english else "吴昊",
            "department": "Business Development" if english else "商务拓展组",
            "device_name": "RILEY-LAPTOP" if english else "WUHAO-LAPTOP",
            "os_type": "Windows",
            "os_version": "Windows 10 22H2",
            "last_hb_unix": now_ts - 2600,  # Offline
            "paused": 0,
            "ax": 1,
            "scr": 1,
            "active_app": "POWERPNT.EXE",
        },
        {
            "id": "emp_pending",
            "name": "Morgan Kim" if english else "孙悦",
            "department": "Customer Success" if english else "客户成功组",
            "device_name": "",
            "os_type": "",
            "os_version": "",
            "last_hb_unix": None,
            "paused": 0,
            "ax": 0,
            "scr": 0,
            "active_app": "",
        },
    ]

    with db.write() as conn:
        for idx, emp in enumerate(employees):
            tok = hash_token(generate_agent_token()) if emp["last_hb_unix"] is not None else ""
            enrolled = ts_ago(480) if emp["last_hb_unix"] is not None else None
            hb_iso = dt.datetime.fromtimestamp(emp["last_hb_unix"], TZ).isoformat(timespec="seconds") if emp["last_hb_unix"] else None
            conn.execute(
                """
                INSERT INTO employees(
                    id, name, department, status, device_name, os_type, os_version, agent_version,
                    agent_token_hash, review_token, created_at, enrolled_at, last_heartbeat_at,
                    last_heartbeat_unix, paused, suspended, accessibility, screen_recording, active_app, queue_backlog
                ) VALUES(?, ?, ?, 'active', ?, ?, ?, '0.1.0', ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (
                    emp["id"],
                    emp["name"],
                    emp["department"],
                    emp["device_name"],
                    emp["os_type"],
                    emp["os_version"],
                    tok,
                    generate_review_token(),
                    ts_ago(600 - idx * 10),
                    enrolled,
                    hb_iso,
                    emp["last_hb_unix"],
                    emp["paused"],
                    emp["ax"],
                    emp["scr"],
                    emp["active_app"],
                    0,
                ),
            )
            if emp["last_hb_unix"] is None:
                conn.execute(
                    "INSERT INTO invite_codes(code, employee_id, created_at, expires_at) VALUES(?, ?, ?, ?)",
                    (generate_invite_code(), emp["id"], ts_ago(60), (base_dt + dt.timedelta(days=7)).isoformat(timespec="seconds")),
                )

        demo_events = [
            # 林晓 (macOS)
            ("emp_linxiao", "lx-1", ts_ago(240), "activity", "Figma", "Q4 官网改版交互稿 v3", "", {}),
            ("emp_linxiao", "lx-2", ts_ago(190), "file_change", "Keynote", "客户年度汇报方案_v4.pptx", "封面、核心痛点对比、报价与落地排期（第12页更新）", {"path": "/Users/linxiao/Desktop/客户年度汇报方案_v4.pptx", "action": "修改", "slide_count": 22, "size_bytes": 4820000}),
            ("emp_linxiao", "lx-3", ts_ago(140), "browser_visit", "Chrome", "飞书文档 · Q4 产品上线验收清单", "", {"url": "https://feishu.cn/docx/demo-q4-checklist"}),
            ("emp_linxiao", "lx-4", ts_ago(75), "screen", "Keynote", "客户年度汇报方案_v4.pptx", "新增 3 家标杆客户交付周期对比图：平均周期从 14 天压缩至 3 天，人工核对成本下降 65%。", {"method": "screen_capture_ocr"}),
            # 陈远 (Windows)
            ("emp_chenyuan", "cy-1", ts_ago(260), "activity", "Cursor.exe", "WorkPulse - agent/windows/win_sensor.py", "", {}),
            ("emp_chenyuan", "cy-2", ts_ago(180), "file_change", "Cursor.exe", "order_sync.py", "def sync_orders(batch_size=200): 修复并发写入锁超时与重试退避", {"path": "D:\\Projects\\erp\\order_sync.py", "action": "修改", "size_bytes": 18432}),
            ("emp_chenyuan", "cy-3", ts_ago(110), "file_change", "Excel", "Q4接口压测指标对比.xlsx", "[Sheet1]\nA1: 并发数 200\nB1: P99 42ms", {"path": "D:\\Docs\\Q4接口压测指标对比.xlsx", "action": "新增", "sheet_count": 3, "size_bytes": 95200}),
            ("emp_chenyuan", "cy-4", ts_ago(40), "browser_visit", "Edge", "GitHub Pull Request #148 - Fix SQLite WAL lock", "", {"url": "https://github.com/org/erp/pull/148"}),
            # 周敏 (Windows, paused)
            ("emp_zhoumin", "zm-1", ts_ago(220), "file_change", "Word", "双十二社群转化话术SOP.docx", "一、开场破冰\n二、限时权益对比表\n三、常见问题答疑", {"path": "C:\\Users\\zhoumin\\Documents\\双十二社群转化话术SOP.docx", "action": "修改", "paragraph_count": 28, "size_bytes": 620000}),
            ("emp_zhoumin", "zm-2", ts_ago(120), "browser_visit", "Chrome", "公众号后台 · 图文素材排版", "", {"url": "https://mp.weixin.qq.com/cgi-bin/appmsg"}),
            ("emp_zhoumin", "zm-3", ts_ago(32), "pause", "WorkPulse", "员工手动暂停采集", "", {"reason": "外出午休/私人事务"}),
            # 赵凯 (macOS, missing screen recording permission)
            ("emp_zhaokai", "zk-1", ts_ago(210), "activity", "JianyingPro", "客户案例宣传片_1127工程", "", {}),
            ("emp_zhaokai", "zk-2", ts_ago(95), "permission_change", "WorkPulse", "缺少屏幕录制权限", "", {"accessibility": True, "screen_recording": False}),
            ("emp_zhaokai", "zk-3", ts_ago(55), "file_change", "JianyingPro", "双十一案例成片_终版.mp4", "", {"path": "/Users/zhaokai/Movies/双十一案例成片_终版.mp4", "action": "新增", "is_media_or_archive": True, "size_bytes": 194500000}),
            # 吴昊 (Windows, offline)
            ("emp_wuhao", "wh-1", ts_ago(290), "file_change", "PowerPoint", "华东大区渠道合作报价表.pptx", "渠道分级返点政策与首单支持包", {"path": "C:\\Users\\wuhao\\Desktop\\华东大区渠道合作报价表.pptx", "action": "修改", "slide_count": 14, "size_bytes": 2410000}),
            ("emp_wuhao", "wh-2", ts_ago(210), "gap", "WorkPulse", "设备休眠或离网超过 40 分钟", "", {"reason": "外出拜访客户合盖离线"}),
        ]

        english_events = {
            "lx-1": ("Q4 Website Redesign Prototype", "", {}),
            "lx-2": ("Client Review Deck v4.pptx", "Updated slide 12 with the rollout milestones and owner assignments.",
                     {"path": "/Users/maya/Work/Client Review Deck v4.pptx", "action": "modified"}),
            "lx-3": ("Q4 Launch Readiness Checklist", "", {"url": "https://example.com/launch-checklist"}),
            "lx-4": ("Client Review Deck v4.pptx",
                     "Review notes: update the launch checklist and confirm the owner for each rollout milestone.", {}),
            "cy-1": ("WorkPulse - agent/windows/win_sensor.py", "", {}),
            "cy-2": ("order_sync.py", "def sync_orders(batch_size=200):  # retry transient write locks",
                     {"path": r"D:\Projects\erp\order_sync.py", "action": "modified"}),
            "cy-3": ("API Load Test Results.xlsx", "[Summary]\nA1: Concurrent requests: 200\nB1: P99: 42 ms",
                     {"path": r"D:\Docs\API Load Test Results.xlsx", "action": "created"}),
            "cy-4": ("Pull Request #148 - Fix SQLite WAL lock", "", {"url": "https://example.com/engineering/pull/148"}),
            "zm-1": ("Launch Community Playbook.docx", "1. Opening message\n2. Offer comparison\n3. Common questions",
                     {"path": r"C:\Users\jordan\Documents\Launch Community Playbook.docx", "action": "modified"}),
            "zm-2": ("Newsletter Publishing Checklist", "", {"url": "https://example.com/newsletter/checklist"}),
            "zm-3": ("Member paused collection", "", {"reason": "Lunch break"}),
            "zk-1": ("Customer Story - Rough Cut", "", {}),
            "zk-2": ("Screen Recording permission missing", "", {}),
            "zk-3": ("Customer Story Final Cut.mp4", "",
                     {"path": "/Users/sam/Movies/Customer Story Final Cut.mp4", "action": "created"}),
            "wh-1": ("Regional Partner Pricing.pptx", "Partner tiers and first-order support.",
                     {"path": r"C:\Users\riley\Work\Regional Partner Pricing.pptx", "action": "modified"}),
            "wh-2": ("Device offline over 40 minutes", "", {"reason": "Laptop closed during a client visit"}),
        }
        for emp_id, uid, cap, kind, app_name, title, text, payload in demo_events:
            if english:
                title, text, metadata = english_events[uid]
                payload = {**payload, **metadata}
            conn.execute(
                """
                INSERT INTO events(employee_id, client_uid, day, captured_at, occurred_at, kind, app, title, text, payload)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (emp_id, uid, day, cap, cap, kind, app_name, title, text, json.dumps(payload, ensure_ascii=False)),
            )

    for emp_id in ("emp_linxiao", "emp_chenyuan", "emp_zhoumin", "emp_zhaokai", "emp_wuhao"):
        generate_employee_report(db, emp_id, day, settings, tz_name=cfg.timezone, force=True)

    confirm_employee_report(
        db,
        "emp_linxiao",
        day,
        employee_note=(
            "Reviewed the final deck with marketing. The client handoff is scheduled for tomorrow."
            if english else "下午 16:00-17:00 与市场部线下过了一遍方案终稿，明日上午正式发给客户。"
        ),
        tz_name=cfg.timezone,
    )
    summary = generate_team_summary(db, day, settings, tz_name=cfg.timezone, force=True)
    return {"data_dir": str(cfg.data_dir), "day": day, "employees": len(employees), "team_summary": bool(summary)}


def main() -> None:
    parser = argparse.ArgumentParser(description="写入 WorkPulse 演示团队数据")
    parser.add_argument("--data-dir", default=str(REPO_ROOT / ".local-data"))
    parser.add_argument("--admin-password", default="workpulse123")
    parser.add_argument("--language", choices=("zh-CN", "en"), default="zh-CN")
    parser.add_argument("--no-reset", action="store_true")
    args = parser.parse_args()
    res = seed_demo(Path(args.data_dir), args.admin_password, reset=not args.no_reset, language=args.language)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
