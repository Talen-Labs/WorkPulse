"""Unified cross-platform CLI for the WorkPulse employee agent."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import webbrowser

from .common.config import get_agent_home, load_config, local_day, read_json
from .common.recorder import AgentRecorder
from .common.uploader import enroll

DISCLOSURE_TEXT = """
======================================================================
WorkPulse 团队 AI 自动日报助手 · 透明运行告知书
======================================================================
本程序用于在公司工作设备上自动生成每日工作日报，严格遵守以下透明原则：
1. 明示运行：屏幕顶部菜单栏（Mac）或后台状态文件始终可见，随时可暂停。
2. 绝不偷传原文件：PPT/Word/Excel/PDF 仅在本地提取文字摘要；
   视频/设计稿/压缩包仅记录导出文件名与大小，绝不上传原文件。
3. 截图不离机：开启本地识字后，仅在本机暂存截图用于免费 OCR 识字，
   24 小时后自动删除本地原图，只把纯文字和窗口线索上传汇总。
4. 自动跳过密码框与隐私应用（如 1Password、钥匙串、系统设置等）。
======================================================================
""".strip()


def confirm_disclosure(auto_accept: bool) -> bool:
    print(DISCLOSURE_TEXT)
    if auto_accept:
        print("[已通过参数确认告知书]")
        return True
    ans = input("我已阅读并同意启用 WorkPulse（输入 yes 或 y 确认）：").strip().lower()
    return ans in {"y", "yes", "是"}


def main() -> None:
    parser = argparse.ArgumentParser(description="WorkPulse 员工端命令行工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_enroll = sub.add_parser("enroll", help="使用邀请码绑定服务器")
    p_enroll.add_argument("--server", required=True)
    p_enroll.add_argument("--code", required=True)
    p_enroll.add_argument("--accept-disclosure", action="store_true")

    p_run = sub.add_parser("run", help="启动采集与同步主循环")
    p_run.add_argument("--sensor", default="windows" if platform.system() == "Windows" else "embedded")

    sub.add_parser("status", help="查看当前状态")
    sub.add_parser("pause", help="手动暂停采集")
    sub.add_parser("resume", help="恢复采集")
    sub.add_parser("today", help="查看今日记录摘要")
    sub.add_parser("review-link", help="查看或打开员工日报核对页")
    sub.add_parser("uninstall", help="停止并卸载本机后台服务")

    args = parser.parse_args()
    home = get_agent_home()
    home.mkdir(parents=True, exist_ok=True)

    if args.command == "enroll":
        if not confirm_disclosure(args.accept_disclosure):
            print("未确认告知书，已取消绑定。")
            sys.exit(1)
        cfg = enroll(args.server, args.code, home=home, disclosure_accepted=True)
        print(json.dumps({"ok": True, "employee": cfg["employee_name"], "review_url": cfg["review_url"]}, ensure_ascii=False, indent=2))
        return

    if args.command == "run":
        recorder = AgentRecorder(args.sensor, home=home)
        recorder.run()
        return

    if args.command == "pause":
        (home / "PAUSED").write_text("paused\n", encoding="utf-8")
        print("已暂停采集（状态将在 30 秒内同步到老板后台）")
        return

    if args.command == "resume":
        (home / "PAUSED").unlink(missing_ok=True)
        print("已恢复采集")
        return

    if args.command == "status":
        status = read_json(home / "status.json", {"running": False, "home": str(home)})
        status["home"] = str(home)
        status["paused_marker"] = (home / "PAUSED").exists()
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return

    if args.command == "today":
        today_file = home / "today.md"
        if today_file.exists():
            print(today_file.read_text(encoding="utf-8"))
        else:
            print(f"{local_day()} 暂无本地记录。")
        return

    if args.command == "review-link":
        cfg = load_config(home)
        url = cfg.get("review_url", "")
        if not url:
            print("尚未绑定服务器，请先执行 enroll。")
            sys.exit(1)
        print(url)
        try:
            webbrowser.open(url)
        except Exception:
            pass
        return

    if args.command == "uninstall":
        if platform.system() == "Darwin":
            subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/io.workpulse.agent"], capture_output=True)
            plist = Path.home() / "Library/LaunchAgents/io.workpulse.agent.plist"
            plist.unlink(missing_ok=True)
            app = Path.home() / "Applications/WorkPulse.app"
            if app.exists():
                shutil.rmtree(app, ignore_errors=True)
        elif platform.system() == "Windows":
            subprocess.run(["schtasks", "/Delete", "/TN", "WorkPulseAgent", "/F"], capture_output=True)
        print("已停止并清理后台服务（本地数据保留在：" + str(home) + "）")


if __name__ == "__main__":
    main()
