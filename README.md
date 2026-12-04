# WorkPulse — Free, Open-Source Work Logs & AI Daily Reports

**English** | [简体中文](README_ZH.md) | [Issues](https://github.com/t963891881-cell/WorkPulse/issues)

**Worked all day, then forgot what to put in your daily report?** WorkPulse turns desktop work signals into timelines and daily reports for individuals and small teams.

The Python server and macOS / Windows agent source are free to self-host. **No activation key, trial expiry, paid unlocks, or code-enforced employee cap.** The current architecture supports one administrator; large-team capacity has not been benchmarked.

> Software is free; your hosting and external model usage are your responsibility. No model key is required for rule-based reports. Licensed under **AGPL-3.0-or-later**, including source-sharing obligations; see [LICENSE](LICENSE).

## See it

The screenshots show the English interface with fictional demo data.

![Team overview with status, work events and report links](docs/images/overview.png)

![An individual report with file changes, activity and coverage notes](docs/images/report.png)

## Available today

- Switch between English and Simplified Chinese in the dashboard and member review page. Set the language for new reports separately under **Policy & AI Settings**.
- Collect window metadata, accessible text, browser activity and changes in configured work directories.
- Generate rule-based reports without an API key, or connect an OpenAI-compatible Chat Completions endpoint for model-assisted summaries.
- Choose direct publishing or employee review. Review mode automatically publishes overdue drafts; the default deadline is 90 minutes.
- Show offline, paused and missing-permission states to help assess coverage.
- Self-host a Python standard-library + SQLite server, or use Docker.

Multi-admin RBAC, SSO, built-in IM bot delivery, officially signed installers and auto-updates are not implemented. They are not paid unlocks.

## Local demo

Requires Git and Python 3.10+. Use `python` instead of `python3` on most Windows setups.

```bash
git clone https://github.com/t963891881-cell/WorkPulse.git
cd WorkPulse
python3 scripts/seed_demo.py --language en --data-dir ./.demo-data
python3 -m server --host 127.0.0.1 --port 8787 --data-dir ./.demo-data
```

Open <http://127.0.0.1:8787> and sign in as `admin` / `workpulse123`. The seed script resets its target directory: **never point it at production data**. The demo starts only the server, without installing a desktop agent.

If Windows reports missing `Asia/Shanghai` timezone data, run `python -m pip install tzdata`.

## Real use and agent installation

Skip demo seeding and use a separate directory:

```bash
python3 -m server --host 127.0.0.1 --port 8787 --data-dir ./data
```

Create the administrator on first visit. Alternatively run `docker compose up -d` and open port 8787 on the host to initialize it. Configure HTTPS and the server public URL before onboarding remote devices. See the [deployment and data guide (Chinese)](docs/DEPLOYMENT_ZH.md).

Create an employee in the dashboard, copy the generated invite code, and run the matching installer from a checkout **on the employee's computer**:

macOS (macOS 14+ and Xcode Command Line Tools):

```bash
python3 agent/macos/install_mac.py --server https://YOUR_SERVER --code YOUR_INVITE_CODE
```

Windows (PowerShell):

```powershell
python agent/windows/install_win.py --server https://YOUR_SERVER --code YOUR_INVITE_CODE
```

Installers show a collection disclosure and configure background startup. macOS also requires Accessibility / Screen Recording permissions. Dashboard-generated download scripts are another supported route.

## Where data goes

- Raw OCR screenshots stay on the employee computer under a 24-hour retention policy; original work files are not uploaded.
- Extracted text, window titles, file paths and other work signals sync to your server and are visible to its administrator. Redaction cannot guarantee removal of every sensitive detail.
- If configured, the model endpoint receives compacted text evidence. Use a local endpoint if that text must remain on your network.
- **Current defaults:** screenshot OCR enabled, work-hours restriction disabled, direct report publishing enabled. Review these settings with your team before collection.
- Employee review governs report submission, not evidence upload. Administrators can still see timelines and report drafts; overdue reviews are automatically published.

## Test and contribute

```bash
python3 -m unittest discover -s tests -v
```

Share use cases, OS versions and sanitized errors through [Issues](https://github.com/t963891881-cell/WorkPulse/issues). Do not post actual reports, employee tokens or API keys.

Thanks to the [LINUX DO community](https://linux.do/) for providing a place to share and discuss open-source projects.

## About the author

Building practical tools with AI, sharing them, and improving them with the community.

---

### About the Author · Talen-Labs (工具怪 Talen)

Built & maintained by **Talen (工具怪 Talen)** — practical AI tools, coding-agent skills, and business automation systems.

- **Website & Services（官网与服务）**: https://jjr.youbanghulian.com.cn/
- **LiveRadar（直播雷达）**: https://jjr.youbanghulian.com.cn/liveradar/
- **AI Podcast（工具怪播客）**: https://jjr.youbanghulian.com.cn/podcast/
- **Douyin（抖音）**: 搜索「工具怪 Talen」
