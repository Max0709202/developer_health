# Developer Health Guardian

A Windows desktop application that protects the health of developers who spend
10–14+ hours a day in front of a computer.

It starts with Windows, sits quietly in the system tray, detects when you are
actually working, and delivers intelligent, escalating health reminders — eyes,
posture, movement, circulation, wrists, hydration, meals and sleep. It tracks
what you actually did and turns it into a daily score and a weekly report.

**All health data stays on your machine. There is no cloud, no account, and no
network call anywhere in the codebase.**

---

## Contents

- [Highlights](#highlights)
- [Screens](#screens)
- [Installation](#installation)
- [Running at Windows startup](#running-at-windows-startup)
- [Building a standalone .exe](#building-a-standalone-exe)
- [How it works](#how-it-works)
- [Configuration reference](#configuration-reference)
- [Data and privacy](#data-and-privacy)
- [Project layout](#project-layout)
- [Development](#development)
- [Troubleshooting](#troubleshooting)
- [Health disclaimer](#health-disclaimer)

---

## Highlights

| Feature | What it does |
|---|---|
| **Startup health check** | On boot, logon, unlock and wake from sleep: medication confirmation plus a 1–5 read on energy, stress and body discomfort. |
| **Automatic session detection** | Starts a work session from Windows logon, screen unlock, resume, or plain keyboard/mouse activity. Interval reminders are anchored to when you actually sat down. |
| **Configurable interval reminders** | Default 50 minutes. Create, edit, enable, disable and delete freely. |
| **Fixed schedule reminders** | 07:00 morning prep, 12:30 lunch, 13:10 post-meal walk, 20:00 night mode, 22:30 wind-down — all editable. |
| **Built-in reminder library** | 20-20-20 eye rule, movement, posture, wrists, circulation, hydration, meals. |
| **Knowledge base** | Offline reference on eyes, neck and spine, wrists, circulation, digestion, sleep, hydration and mental load. |
| **Escalating notifications** | LOW → MEDIUM → HIGH with progressively firmer wording if you keep ignoring a reminder. |
| **Anti-fatigue design** | Hourly notification budget, quiet hours, full-screen suppression, snooze, and "skip today". |
| **Dashboard** | Coding time, breaks, water, eye breaks, posture checks, medication and a transparent health score. |
| **Statistics** | Daily rollups, a weekly report with concrete recommendations, and CSV export. |
| **Local AI assistant** | Rule-based, fully offline. Answers ergonomic questions using your own recorded data. Never diagnoses. |
| **Lightweight** | Idle CPU is effectively zero: one `GetLastInputInfo` call every 5 seconds and a scheduler that sleeps between jobs. |

---

## Screens

```
┌──────────────┬──────────────────────────────────────────────────────────────┐
│ Developer    │  Today's Health Summary                          [ working ] │
│ Health       │  Sunday, 16 August 2026                                      │
│ Guardian     │                                                              │
│              │  CODING TIME  BREAKS   WATER   EYE BREAKS  POSTURE   MEDICATION│
│ ◉ Dashboard  │    8h 42m      6/10      5        12/20       8      Completed│
│ ⏰ Reminders  │  ▓▓▓▓▓▓░░░░  ▓▓▓▓▓▓░░  ▓▓▓▓▓▓░░  ▓▓▓▓▓▓░░░░                  │
│ 📈 Statistics │                                                              │
│ 📚 Knowledge  │  ┌─ Health score ────────────┐ ┌─ Work session ───────────┐ │
│ 💬 Assistant  │  │      ╭───╮                │ │ Session started    09:00 │ │
│ ⚙ Settings   │  │      │ 70│  Reminder  60% │ │ Continuous         1h 12m│ │
│              │  │      ╰───╯  Movement   69% │ │ Next reminder      09:50 │ │
│              │  │       Good  Eye care   46% │ │                          │ │
│              │  └───────────────────────────┘ └──────────────────────────┘ │
│              │                                                              │
│ Today: 8h42m │  💧 Log water   👁 Log eye break   🚶 Take a break   🩺 Check │
│ score 70     │                                                              │
└──────────────┴──────────────────────────────────────────────────────────────┘
```

A reminder arrives as a card in the bottom-right corner that never steals focus:

```
┌────────────────────────────────────────────┐
│ Stand up and stretch      [movement]    ✕ │
│                                            │
│ You have been sitting for 50 minutes.      │
│                                            │
│ - Stand up          - Stretch neck         │
│ - Walk 2-3 minutes  - Relax hands          │
│ - Rotate shoulders  - Drink water          │
│                                            │
│ [ Done ]  [ Snooze 10m ]  [ Skip today ]   │
└────────────────────────────────────────────┘
```

---

## Installation

### Requirements

- Windows 10 or 11 (the app also starts on Linux/macOS for development, with
  Windows-specific features disabled)
- Python 3.12 or newer

### Steps

```powershell
git clone <your-repo-url> developer_health_guardian
cd developer_health_guardian

py -3.12 -m venv .venv
.venv\Scripts\activate

pip install -r requirements.txt
python main.py
```

The first launch creates `database/health.db`, seeds the built-in reminder
library, generates the application icon and shows the health check.

### Optional: encrypted database

```powershell
pip install sqlcipher3-binary
```

The app detects SQLCipher automatically on the next start and transparently
encrypts `health.db`. See [Data and privacy](#data-and-privacy).

### Try it with example data

A pre-built database with two weeks of realistic history ships in the repo:

```powershell
copy database\health.example.db database\health.db
python main.py
```

Or generate your own:

```powershell
python main.py --seed-demo
```

---

## Running at Windows startup

The simplest route is the **Settings → General → Start with Windows** toggle,
which writes an `HKCU\...\CurrentVersion\Run` entry.

For more control, use the bundled script:

```powershell
python -m scripts.install_startup --status                  # what is configured now
python -m scripts.install_startup                           # registry (default)
python -m scripts.install_startup --method shortcut         # Startup-folder .lnk
python -m scripts.install_startup --method task --delay 60  # Scheduled Task, 60s after logon
python -m scripts.install_startup --remove                  # undo
```

| Method | When to use |
|---|---|
| `registry` | Default. No admin rights, roams with the profile. |
| `shortcut` | When users or IT need to see and remove it by hand. |
| `task` | Best on slow machines — a delayed trigger lets Windows finish logging in first. |

When running from source the script launches `pythonw.exe`, so no console
window appears at logon. All methods pass `--minimised` to start in the tray.

---

## Building a standalone .exe

```powershell
pip install -r requirements-dev.txt
python -m scripts.build --clean
```

The result is `dist\DeveloperHealthGuardian.exe` (~45 MB, single file, no
console window). Options:

```powershell
python -m scripts.build --onedir    # folder layout, starts noticeably faster
```

The build embeds the generated `.ico`, adds Windows version metadata, and
excludes unused Qt modules. A frozen build keeps its data in
`%APPDATA%\DeveloperHealthGuardian\` rather than next to the executable.

To regenerate the icon after changing the artwork:

```powershell
python -m scripts.make_icons
```

---

## How it works

### Work session detection

```
Windows unlock / logon / resume ──┐
                                  ├──► session starts ──► interval reminders
Keyboard or mouse input ──────────┘                       anchored to now

No input for 5 minutes ───────────► session ends, time stops accruing
Away for 3+ minutes ──────────────► recorded as a real break
```

Idle time comes from `GetLastInputInfo` — one syscall every 5 seconds. Lock,
unlock, logon and power events come from a hidden message-only window
registered for `WM_WTSSESSION_CHANGE` and `WM_POWERBROADCAST` on its own
thread.

This is why *"unlocked at 09:00 → next reminder at 09:50"* is true: interval
timers are re-anchored when a session begins, and reset again when you take a
genuine break, rather than firing on a fixed wall clock.

### Notification escalation

```
   0 min   "You have been sitting for 50 minutes."            LOW
+10 min   "Please stand up. Your body needs movement."        MEDIUM
+20 min   "Continuous sitting increases physical strain."     HIGH
+30 min   recorded as ignored, and it stops nagging
```

Any of **Done**, **Snooze** or **Skip today** ends the chain immediately.
Escalation counts and wording are configurable per reminder and globally.

### Avoiding notification fatigue

A reminder is only delivered if **all** of these hold:

1. notifications are enabled and not paused from the tray;
2. it is not quiet hours (HIGH priority still gets through);
3. work-hours restriction, if enabled, is satisfied;
4. the hourly notification budget is not exhausted (default 6/hour);
5. no full-screen app is in the foreground and Windows is not in
   presentation/focus-assist mode.

Reminders held back by rule 5 are **queued, not dropped**, and delivered as
soon as the screen is free — unless they have gone stale (45 minutes), in
which case they are recorded as ignored instead of arriving late.

### Health score

The score is a weighted average of what the app can actually observe:

| Component | Weight | Target |
|---|---|---|
| Reminder compliance | 30 | acted on vs. fired |
| Movement breaks | 20 | ~1 per hour |
| Eye breaks | 15 | 3 per hour (20-20-20) |
| Hydration | 15 | up to 8 glasses, scaled to day length |
| Posture checks | 10 | 1 per 2 hours |
| Medication | 10 | confirmed |

Components that do not apply — no reminders fired, no medication answer, a
twenty-minute session — are dropped and the remaining weights renormalised, so
a short day is never punished for missing data. Days over 12 hours take a
penalty of up to 10 points. The dashboard shows this exact breakdown, because
a score you cannot interrogate is a score you stop trusting.

---

## Configuration reference

Settings live in the `settings` table and take effect immediately unless noted.

| Section | Setting | Default |
|---|---|---|
| General | Start with Windows | on |
| General | Start minimised to tray | on |
| General | Appearance / Language | Dark / English (日本語 available) |
| Reminders | Default interval | 50 minutes |
| Reminders | Snooze length | 10 minutes |
| Reminders | Escalate ignored reminders / first follow-up / max follow-ups | on / 10 min / 2 |
| Reminders | Mark as ignored after | 30 minutes |
| Notifications | Style | In-app card (or Windows toast, or both) |
| Notifications | Sound, full-screen suppression | on, on |
| Notifications | Budget | 6 per hour |
| Schedule | Quiet hours | 23:00 → 07:00 |
| Schedule | Only remind during work hours | off (09:00–19:00, Mon–Fri) |
| Health check | Enabled / cooldown | on / 180 minutes |
| Tracking | Idle after / counts as a break after | 5 min / 3 min |
| Tracking | Water, eye-break and break targets | 8 / 20 / 10 |
| Privacy | Assistant, encryption, retention | on, on, 365 days |

---

## Data and privacy

Everything is local. The application performs **no network I/O of any kind**.

| Item | Location (from source) | Location (frozen build) |
|---|---|---|
| Database | `database/health.db` | `%APPDATA%\DeveloperHealthGuardian\health.db` |
| Logs | `database/logs/guardian.log` | `%APPDATA%\DeveloperHealthGuardian\logs\` |
| Encryption key | `db.key` beside the database | same |

### Encryption

With `sqlcipher3-binary` installed, the database is encrypted with a 256-bit
key. The key is generated once and stored **wrapped with Windows DPAPI**, so it
can only be unwrapped by the same Windows user account on the same machine —
copying `health.db` and `db.key` to another PC yields nothing readable.

Without SQLCipher the database is plain SQLite and the app logs a clear warning
at startup and shows the status in **Settings → Data**. It is never silently
misreported as encrypted.

### Retention and deletion

Records older than the retention window (default 365 days) are purged nightly.
**Settings → Data → Delete all history** erases every session, event, health
check and statistic immediately.

---

## Project layout

```
developer_health_guardian/
├── main.py                     entry point, CLI, single-instance guard
├── app/
│   ├── gui/                    PySide6 only — no domain logic
│   │   ├── application.py      composition root and thread marshalling
│   │   ├── main_window.py      sidebar shell
│   │   ├── dashboard_page.py   today's summary
│   │   ├── reminders_page.py   reminder CRUD
│   │   ├── stats_page.py       statistics and weekly report
│   │   ├── settings_page.py    form generated from the settings schema
│   │   ├── knowledge_page.py   knowledge base browser
│   │   ├── assistant_page.py   offline assistant
│   │   ├── startup_check.py    the health check modal
│   │   ├── reminder_popup.py   the in-app reminder card
│   │   ├── tray.py             system tray icon
│   │   ├── widgets.py          shared widgets
│   │   ├── theme.py            light/dark palettes and stylesheet
│   │   └── context.py          shared application context
│   ├── notifications/          delivery policy, escalation, toasts, sound
│   ├── scheduler/              APScheduler service and reminder jobs
│   ├── database/               schema, connection, models, repository
│   ├── health/                 library, knowledge, scoring, session, assistant
│   ├── settings/               preference schema and typed manager
│   └── utils/                  paths, logging, Windows integration, icons, i18n
├── database/
│   ├── health.db               created on first run
│   └── health.example.db       two weeks of example data
├── resources/icons/            generated .ico and .png
├── scripts/                    build, icons, startup, example data, checks
├── tests/                      52 headless tests
├── requirements.txt
└── requirements-dev.txt
```

The dependency rule is one-directional: `gui → health/notifications/scheduler →
database/settings → utils`. Nothing below `app/gui` imports Qt, which is what
makes the whole domain layer testable without a display.

---

## Development

```bash
python -m unittest discover -s tests -t .   # 52 tests, no display needed
python -m scripts.check_imports             # static undefined-name / import check
python main.py --debug                      # verbose logging
python main.py --data-dir /tmp/dhg-test     # isolated database
python main.py --no-single-instance         # run a second copy
```

`scripts/check_imports.py` parses the AST to find names used but never imported
and `from app.x import Y` where `Y` no longer exists — the two bugs that
otherwise only surface when a particular Qt widget is constructed. It runs
without PySide6 installed, so it is CI-friendly.

### CLI

```
python main.py [--minimised] [--debug] [--data-dir PATH]
               [--no-single-instance] [--seed-demo] [--version]
```

---

## Troubleshooting

**Nothing happens when I run it.**
It starts in the tray. Look for the blue shield icon; double-click it. If
`start_minimised` is off it opens the dashboard directly.

**Reminders never fire.**
Interval reminders only fire during an active work session. If you have been
idle longer than the idle threshold the session is closed by design. Check the
dashboard's *Work session* card, and that quiet hours are not active.

**Toasts do not appear.**
Install `windows-toasts`, or switch **Settings → Notifications → Style** to
*In-app card*, which needs no external library.

**"Another instance is already running."**
A named mutex prevents duplicates. Quit from the tray menu first, or pass
`--no-single-instance` during development.

**Session lock/unlock events are not detected.**
That path needs `pywin32`. Without it the app falls back to input-activity
detection only, which still works but cannot tell a lock from idleness.

**The database key cannot be unwrapped.**
DPAPI keys are bound to the Windows account. If the profile was rebuilt or the
database came from another machine, delete `db.key` and `health.db` to start
fresh, or reinstate the original account.

Logs are the first place to look: `database/logs/guardian.log`.

---

## Health disclaimer

This application provides **general ergonomic and occupational-health guidance
for computer work**. It is not a medical device, it does not diagnose, and it
does not treat any condition. The assistant deliberately refuses to interpret
symptoms and redirects clear red flags — chest pain, sudden vision change,
limb weakness, one-sided calf pain — to a doctor.

If a symptom is severe, persistent, or worsening, see a healthcare
professional. Medication tracking is a memory aid you control; it is not
medical advice and never adjusts a dose or a schedule.
