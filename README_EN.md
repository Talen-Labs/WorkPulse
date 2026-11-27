# WorkPulse — Open-Source Transparent AI Daily Report Assistant

[简体中文](README.md) | English

**WorkPulse** is a lightweight, self-hosted, cross-platform (**macOS & Windows**) team daily report system. Instead of forcing employees to spend 20 minutes manually writing daily standup reports, WorkPulse captures work signals locally (zero raw screenshots or confidential files ever leave the endpoint), lets AI summarize real outputs vs. activity, and gives managers a clear view of device cooperation health and daily progress.

## Key Highlights

- **Zero-Dependency Python Core (`>=3.10`)**: Runs directly with Python standard library or via Docker (`docker compose up -d`).
- **Cheap Server Footprint**: Local Apple Vision (macOS) and Windows WinRT OCR run on the employee machine for free. Only compact redacted text and metadata (~1–2 MB/day per user) are uploaded via gzip.
- **Compliance-First & Transparent**: Explicit onboarding disclosure, visible menu bar / status files, instant manual pause button, automatic password-field & sensitive-app exclusion, and optional work-hours enforcement.
- **Manager "Cooperation Status" Dashboard**: Live view of `Active`, `Paused`, `Missing Permissions`, `Outside Work Hours`, and `Offline` states.
- **Switchable Daily Report Modes**:
  - `Direct`: AI generates individual + executive team summary directly.
  - `Employee Review`: Employee reviews/adds offline context first, with automatic overdue submission.
- **Open-Core (AGPL-3.0)**: Free self-hosted single-admin edition with unlimited employees; clean plugin hooks for future multi-department RBAC, IM bot push, and managed SaaS.

## Quick Start

```bash
python3 scripts/seed_demo.py --data-dir ./.local-data --admin-password workpulse123
python3 -m server --host 127.0.0.1 --port 8787 --data-dir ./.local-data
```

Open `http://127.0.0.1:8787` and sign in with `admin` / `workpulse123`.
