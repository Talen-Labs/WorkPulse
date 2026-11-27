#!/usr/bin/env python3
"""Install WorkPulse agent on Windows with transparent disclosure and Task Scheduler startup."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.cli import confirm_disclosure
from agent.common.config import get_agent_home
from agent.common.uploader import enroll


def install_windows(server_url: str = "", invite_code: str = "", accept_disclosure: bool = False) -> dict:
    if not confirm_disclosure(accept_disclosure):
        raise SystemExit("未确认告知书，安装已取消。")

    wp_home = get_agent_home()
    wp_home.mkdir(parents=True, exist_ok=True)
    if server_url and invite_code:
        enroll(server_url, invite_code, home=wp_home, disclosure_accepted=True)

    runtime_repo = wp_home / "runtime_repo"
    if runtime_repo.exists():
        shutil.rmtree(runtime_repo)
    shutil.copytree(REPO_ROOT / "agent", runtime_repo / "agent", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    python_exe = sys.executable
    pythonw = Path(python_exe).with_name("pythonw.exe")
    runner = str(pythonw if pythonw.exists() else python_exe)

    cmd_path = wp_home / "workpulse.cmd"
    cmd_path.write_text(
        f'@echo off\nset "PYTHONPATH={runtime_repo}"\nset "WORKPULSE_HOME={wp_home}"\n"{python_exe}" -m agent.cli %*\n',
        encoding="utf-8",
    )

    vbs_path = wp_home / "launch_agent.vbs"
    vbs_path.write_text(
        f'Set WshShell = CreateObject("WScript.Shell")\n'
        f'WshShell.Environment("Process")("PYTHONPATH") = "{runtime_repo}"\n'
        f'WshShell.Environment("Process")("WORKPULSE_HOME") = "{wp_home}"\n'
        f'WshShell.Run """{runner}"" -m agent.cli run --sensor windows", 0, False\n',
        encoding="utf-8",
    )

    if os.name == "nt":
        subprocess.run(
            ["schtasks", "/Create", "/F", "/SC", "ONLOGON", "/TN", "WorkPulseAgent", "/TR", f'wscript.exe "{vbs_path}"'],
            check=False,
            capture_output=True,
        )
        subprocess.Popen(["wscript.exe", str(vbs_path)])

    return {"home": str(wp_home), "cli": str(cmd_path), "startup_script": str(vbs_path)}


def main() -> None:
    parser = argparse.ArgumentParser(description="安装 WorkPulse Windows 员工端")
    parser.add_argument("--server", default="")
    parser.add_argument("--code", default="")
    parser.add_argument("--accept-disclosure", action="store_true")
    args = parser.parse_args()
    print(json.dumps(install_windows(args.server, args.code, args.accept_disclosure), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
