#!/usr/bin/env python3
"""Build and install WorkPulse macOS menu bar app + LaunchAgent + CLI (no paid cert required)."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.cli import confirm_disclosure
from agent.common.config import get_agent_home
from agent.common.uploader import enroll


def install_macos(server_url: str = "", invite_code: str = "", accept_disclosure: bool = False) -> dict:
    if not confirm_disclosure(accept_disclosure):
        raise SystemExit("未确认告知书，安装已取消。")

    home = Path.home()
    wp_home = get_agent_home()
    wp_home.mkdir(parents=True, exist_ok=True, mode=0o700)

    if server_url and invite_code:
        enroll(server_url, invite_code, home=wp_home, disclosure_accepted=True)

    app_dir = home / "Applications/WorkPulse.app"
    bin_path = app_dir / "Contents/MacOS/WorkPulse"
    res_dir = app_dir / "Contents/Resources"
    logs_dir = home / "Library/Logs/WorkPulse"
    agents_dir = home / "Library/LaunchAgents"
    bin_dir = home / ".local/bin"
    runtime_repo = wp_home / "runtime_repo"
    python_exe = shutil.which("python3") or sys.executable

    for p in (bin_path.parent, res_dir, logs_dir, agents_dir, bin_dir):
        p.mkdir(parents=True, exist_ok=True, mode=0o700)

    if runtime_repo.exists():
        shutil.rmtree(runtime_repo)
    shutil.copytree(REPO_ROOT / "agent", runtime_repo / "agent", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    plist = {
        "CFBundleName": "WorkPulse",
        "CFBundleDisplayName": "WorkPulse",
        "CFBundleIdentifier": "io.workpulse.agent",
        "CFBundleVersion": "1",
        "CFBundleShortVersionString": "0.1.0",
        "CFBundleExecutable": "WorkPulse",
        "CFBundlePackageType": "APPL",
        "LSUIElement": True,
        "LSMinimumSystemVersion": "14.0",
        "NSHighResolutionCapable": True,
    }

    with tempfile.TemporaryDirectory(prefix="workpulse-build-") as tmp:
        built = Path(tmp) / "WorkPulse"
        subprocess.run(["xcrun", "swiftc", "-O", "-swift-version", "5", str(HERE / "Sensor.swift"), "-o", str(built)], check=True)
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/io.workpulse.agent"], capture_output=True)
        (app_dir / "Contents/Info.plist").write_bytes(plistlib.dumps(plist))
        shutil.copy2(built, bin_path)

    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app_dir)], check=True)
    (wp_home / "runtime.json").write_text(
        json.dumps({"python": python_exe, "repo_root": str(runtime_repo)}, ensure_ascii=False),
        encoding="utf-8",
    )

    cli = bin_dir / "workpulse"
    cli.write_text(
        f"#!/bin/sh\nexport PYTHONPATH={shlex.quote(str(runtime_repo))}\nexec {shlex.quote(python_exe)} -m agent.cli \"$@\"\n",
        encoding="utf-8",
    )
    os.chmod(cli, 0o700)

    la_plist = {
        "Label": "io.workpulse.agent",
        "ProgramArguments": [str(bin_path)],
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 10,
        "ProcessType": "Background",
        "Nice": 10,
        "LimitLoadToSessionType": "Aqua",
        "EnvironmentVariables": {
            "WORKPULSE_HOME": str(wp_home),
            "PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "PYTHONUNBUFFERED": "1",
        },
        "StandardOutPath": str(logs_dir / "agent.out.log"),
        "StandardErrorPath": str(logs_dir / "agent.error.log"),
    }
    la_path = agents_dir / "io.workpulse.agent.plist"
    la_path.write_bytes(plistlib.dumps(la_plist))
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", f"{domain}/io.workpulse.agent"], capture_output=True)
    subprocess.run(["launchctl", "bootstrap", domain, str(la_path)], check=True)

    return {"app": str(app_dir), "home": str(wp_home), "cli": str(cli)}


def main() -> None:
    parser = argparse.ArgumentParser(description="安装 WorkPulse macOS 员工端")
    parser.add_argument("--server", default="")
    parser.add_argument("--code", default="")
    parser.add_argument("--accept-disclosure", action="store_true")
    args = parser.parse_args()
    result = install_macos(args.server, args.code, args.accept_disclosure)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
