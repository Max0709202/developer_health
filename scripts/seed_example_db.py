"""Generate an example database.

Creates two weeks of plausible history for a developer who works long days
and takes roughly two thirds of their breaks - enough to make every screen in
the app show real content without waiting a fortnight.

    python -m scripts.seed_example_db
    python main.py --seed-demo
"""

from __future__ import annotations

import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.models import ActivityKind, HealthCheck  # noqa: E402
from app.database.repository import Repository  # noqa: E402
from app.health.library import seed_builtin_reminders  # noqa: E402
from app.utils.logging_setup import setup_logging  # noqa: E402

DAYS = 14
RANDOM_SEED = 20260816  # deterministic output so the example DB is reproducible


def _insert_session(repo: Repository, day: date, start_hour: float, hours: float) -> None:
    start = datetime.combine(day, datetime.min.time()) + timedelta(hours=start_hour)
    end = start + timedelta(hours=hours)
    repo.db.execute(
        "INSERT INTO work_sessions (started_at, ended_at, active_seconds, idle_seconds, "
        "source, day) VALUES (?, ?, ?, ?, ?, ?)",
        (
            start.strftime("%Y-%m-%d %H:%M:%S"),
            end.strftime("%Y-%m-%d %H:%M:%S"),
            int(hours * 3600),
            int(hours * 3600 * 0.08),
            "logon",
            day.isoformat(),
        ),
    )


def _insert_event(repo: Repository, when: datetime, title: str, category: str,
                  priority: str, action: str) -> None:
    repo.db.execute(
        "INSERT INTO reminder_events (reminder_id, reminder_title, category, priority, "
        "fired_at, responded_at, action, escalation_level, day) "
        "VALUES (NULL, ?, ?, ?, ?, ?, ?, 0, ?)",
        (
            title, category, priority,
            when.strftime("%Y-%m-%d %H:%M:%S"),
            (when + timedelta(minutes=2)).strftime("%Y-%m-%d %H:%M:%S")
            if action != "ignored" else None,
            action,
            when.date().isoformat(),
        ),
    )


def _insert_activity(repo: Repository, when: datetime, kind: str) -> None:
    repo.db.execute(
        "INSERT INTO activity_log (logged_at, day, kind, amount, note) VALUES (?, ?, ?, 1, ?)",
        (when.strftime("%Y-%m-%d %H:%M:%S"), when.date().isoformat(), kind, "example data"),
    )


def seed(days: int = DAYS) -> Repository:
    setup_logging(console=True)
    random.seed(RANDOM_SEED)

    repo = Repository()
    seed_builtin_reminders(repo)

    today = date.today()
    # Mirrors the real built-in cadences so the generated history has the same
    # shape the app will actually produce: (title, category, priority, minutes).
    cadences = [
        ("20-20-20 Rule", "eyes", "low", 20),
        ("Stand up and stretch", "movement", "medium", 50),
        ("Drink water", "hydration", "low", 90),
        ("Posture check", "posture", "medium", 120),
        ("Wrist and hand release", "wrists", "low", 180),
    ]
    credit = {
        "movement": ActivityKind.BREAK,
        "eyes": ActivityKind.EYE_BREAK,
        "posture": ActivityKind.POSTURE_CHECK,
        "hydration": ActivityKind.WATER,
        "nutrition": ActivityKind.WALK,
        "wrists": ActivityKind.STRETCH,
        "sleep": ActivityKind.STRETCH,
    }

    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        weekend = day.weekday() >= 5

        hours = random.uniform(2.0, 5.0) if weekend else random.uniform(9.0, 13.5)
        start_hour = random.uniform(9.0, 10.5) if weekend else random.uniform(8.5, 9.5)
        _insert_session(repo, day, start_hour, hours)

        # Each reminder fires on its own cadence, and compliance drifts down as
        # the day gets longer - which is exactly what the weekly report surfaces.
        day_start = datetime.combine(day, datetime.min.time()) + timedelta(hours=start_hour)
        for title, category, priority, minutes in cadences:
            occurrences = int(hours * 60 // minutes)
            for index in range(1, occurrences + 1):
                when = day_start + timedelta(minutes=minutes * index)
                fatigue = index / max(1, occurrences)
                roll = random.random()
                if roll < 0.72 - fatigue * 0.30:
                    action = "done"
                    _insert_activity(repo, when + timedelta(minutes=2),
                                     credit.get(category, ActivityKind.BREAK))
                elif roll < 0.84:
                    action = "snooze"
                elif roll < 0.91:
                    action = "skip"
                else:
                    action = "ignored"
                _insert_event(repo, when, title, category, priority, action)

        # A few glasses of water logged by hand on top of the reminders.
        for index in range(random.randint(1, 4)):
            _insert_activity(repo, day_start + timedelta(hours=index * 2.5),
                             ActivityKind.WATER)

        medication = random.choices(["yes", "yes", "yes", "later", "no"], k=1)[0]
        repo.save_health_check(HealthCheck(
            checked_at=(datetime.combine(day, datetime.min.time())
                        + timedelta(hours=start_hour)).strftime("%Y-%m-%d %H:%M:%S"),
            day=day.isoformat(),
            trigger="startup",
            medication=medication,
            energy=random.randint(2, 5),
            stress=random.randint(1, 5),
            discomfort=random.randint(1, 4),
            note="",
        ))

    stats = repo.recompute_range(days)
    print(f"Seeded {days} days into {repo.db.path}")
    print(f"{'DAY':<12}{'SCREEN':>9}{'BREAKS':>8}{'DONE':>6}{'IGN':>5}{'WATER':>7}{'SCORE':>7}")
    for row in stats:
        print(f"{row.day:<12}{row.usage_label:>9}{row.breaks_taken:>8}"
              f"{row.reminders_completed:>6}{row.reminders_ignored:>5}"
              f"{row.water_glasses:>7}{row.health_score:>7}")
    return repo


if __name__ == "__main__":
    seed()
