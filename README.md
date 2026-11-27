# WorkPulse (脉) — Open-Source Transparent Team AI Daily Report Assistant

[English](README.md) | [简体中文](README_ZH.md) | [Official Website](https://jjr.youbanghulian.com.cn/workpulse/)

WorkPulse is an open-source, self-hosted, privacy-first **cross-platform (macOS + Windows) work log & AI daily report system**.

Instead of covert screenshots or noisy time-tracking charts, WorkPulse records high-signal work context on-device, drafts a structured daily report before sign-off, and lets each employee **review, edit, and confirm** their report before publishing it to the team dashboard.

> **Official Website & Editions Overview:** [https://jjr.youbanghulian.com.cn/workpulse/](https://jjr.youbanghulian.com.cn/workpulse/)

---

## Core Design Principles

1. **Transparent & Employee-First**: Employees can pause tracking at any time, inspect their timeline, and review/edit their AI-generated draft before publishing.
2. **Zero Surveillance / Zero Screenshots by Default**: No remote screen capture or silent screenshot uploads.
3. **Facts Before AI Polish**: Built-in coverage & gap diagnostics (`offline`, `paused`, `missing_permissions`, `low-signal windows`) prevent fabricated claims.
4. **Zero-Dependency Self-Hosting**: The server runs on Python >= 3.10 standard library + SQLite (`http.server`, `sqlite3`, `urllib`) with no external runtime dependencies required.
5. **Bring Your Own LLM**: Supports any OpenAI-compatible chat completions endpoint (DeepSeek, Volcengine Ark, OpenAI, local Ollama/vLLM), with an automatic extractive fallback if no API key is set.

---

## Screenshots

### Team Overview Dashboard
![Team Overview](docs/images/overview.png)

### Focused Single-Employee Structured AI Daily Report
![Focused AI Report](docs/images/report.png)

---

## Quick Start (3 Minutes Local Demo)

Requires Python 3.10+ (macOS, Linux, or Windows):

```bash
git clone https://github.com/t963891881-cell/WorkPulse.git
cd WorkPulse

# 1. Seed a realistic demo workspace (team members, events, artifacts, reports)
python3 scripts/seed_demo.py --data-dir ./.local-data

# 2. Start the server (zero external Python dependencies)
python3 -m server --host 127.0.0.1 --port 8787 --data-dir ./.local-data
```

Open `http://127.0.0.1:8787` and sign in with the seeded demo admin (`admin` / `workpulse123`).

### Docker Compose

```bash
git clone https://github.com/t963891881-cell/WorkPulse.git
cd WorkPulse
docker compose up -d
```

---

## Cross-Platform Agent Onboarding (macOS & Windows)

1. Sign in to the web dashboard and create an employee profile under **Settings / Team Members** (generates an `ingest_token` and `review_token`).
2. Or install via one-line CLI on the employee workstation:

```bash
python3 -m agent install \
  --server http://YOUR_SERVER:8787 \
  --token YOUR_INGEST_TOKEN \
  --employee-name "Alice" \
  --work-dirs ~/Projects
```

- **macOS (`agent/macos/Sensor.swift`)**: Uses Accessibility / CGWindow / filesystem sensors and registers a `LaunchAgent` background service.
- **Windows (`agent/windows/win_sensor.py`)**: Uses native `ctypes` (`user32`/`psapi`) for active window metadata + filesystem watchers and registers a Scheduled Task.
- **Employee Self-Review**: Each employee receives a personal link (`/review?token=...`) to review, trim, and confirm their daily report.

---

## Repository Structure

```text
WorkPulse/
├── server/          # Zero-dependency HTTP API, SQLite store, report & AI generator, web UI
│   └── static/      # Manager dashboard, employee self-review UI, structured report renderer
├── agent/           # Cross-platform workstation agent & macOS/Windows sensors
├── scripts/         # Demo seed script & packaging helpers
├── tests/           # Unit & integration test suite
└── docs/            # Architecture notes & documentation assets
```

---

## Testing

```bash
python3 -m compileall -q server agent scripts tests
python3 -m unittest discover -s tests -v
```

---

## License

This repository is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)**. See [LICENSE](LICENSE) for full terms.
