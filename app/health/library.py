"""Built-in health reminder library.

These are the reminders shipped with the product.  They are seeded into the
database on first run as ``builtin`` rows, which means the user can edit,
disable or delete any of them - upgrades never overwrite those choices
(see :meth:`Repository.upsert_builtin`).

Priority is the *initial* urgency of a reminder, not its importance:

``LOW``
    A normal nudge.  Almost everything starts here.
``MEDIUM``
    Reached automatically when a LOW reminder is ignored - the notification
    manager re-sends it with firmer wording.
``HIGH``
    An important health warning.  HIGH pierces quiet hours and is exempt from
    the hourly notification budget, so only medication starts here.
"""

from __future__ import annotations

from typing import List

from app.database.models import Category, Kind, Priority, Reminder, RepeatType
from app.utils.logging_setup import get_logger

log = get_logger("library")


def _interval(
    slug: str,
    title: str,
    description: str,
    body: str,
    minutes: int,
    category: str,
    priority: str = Priority.LOW,
    enabled: bool = True,
    escalate: bool = True,
    sort_order: int = 100,
) -> Reminder:
    return Reminder(
        slug=slug,
        title=title,
        description=description,
        body=body.strip(),
        category=category,
        kind=Kind.INTERVAL,
        interval_minutes=minutes,
        repeat_type=RepeatType.INTERVAL,
        priority=priority,
        escalate=escalate,
        builtin=True,
        enabled=enabled,
        sort_order=sort_order,
    )


def _fixed(
    slug: str,
    title: str,
    description: str,
    body: str,
    time: str,
    category: str,
    priority: str = Priority.LOW,
    repeat_type: str = RepeatType.DAILY,
    enabled: bool = True,
    escalate: bool = False,
    sort_order: int = 200,
) -> Reminder:
    return Reminder(
        slug=slug,
        title=title,
        description=description,
        body=body.strip(),
        category=category,
        kind=Kind.FIXED,
        time=time,
        repeat_type=repeat_type,
        priority=priority,
        escalate=escalate,
        builtin=True,
        enabled=enabled,
        sort_order=sort_order,
    )


# ---------------------------------------------------------------------------
# Interval reminders
# ---------------------------------------------------------------------------
INTERVAL_REMINDERS: List[Reminder] = [
    _interval(
        slug="eye-20-20-20",
        title="20-20-20 Rule",
        description="Eye protection",
        body="""20-20-20 Rule

Every 20 minutes:

Look at something 20 feet (6 metres) away
for at least 20 seconds.

Blink slowly a few times to re-wet your eyes.""",
        minutes=20,
        category=Category.EYES,
        priority=Priority.LOW,
        escalate=False,
        sort_order=10,
    ),
    _interval(
        slug="movement-50",
        title="Stand up and stretch",
        description="Movement break",
        body="""You have been sitting for 50 minutes.

Please:

- Stand up
- Walk 2-3 minutes
- Rotate shoulders
- Stretch neck
- Relax hands
- Drink water""",
        minutes=50,
        category=Category.MOVEMENT,
        priority=Priority.LOW,
        sort_order=20,
    ),
    _interval(
        slug="hydration-90",
        title="Drink water",
        description="Hydration",
        body="""Hydration check.

Drink a glass of water.

Warm or room-temperature water is gentler on
digestion than cold water during long work blocks.""",
        minutes=90,
        category=Category.HYDRATION,
        priority=Priority.LOW,
        escalate=False,
        sort_order=30,
    ),
    _interval(
        slug="posture-120",
        title="Posture check",
        description="Posture and spine",
        body="""Posture check:

Are you:

- Sitting upright?
- Monitor at eye level?
- Shoulders relaxed?
- Feet flat on the floor?
- Wrists neutral?

Reset your position before continuing.""",
        minutes=120,
        category=Category.POSTURE,
        priority=Priority.LOW,
        sort_order=40,
    ),
    _interval(
        slug="wrist-180",
        title="Wrist and hand release",
        description="Carpal tunnel prevention",
        body="""Wrist protection break.

- Shake out both hands for 10 seconds
- Open and close your fists 10 times
- Gently extend each wrist for 15 seconds
- Check that your wrists rest straight, not bent up

Prolonged bent-wrist typing is the main
controllable risk factor for carpal tunnel strain.""",
        minutes=180,
        category=Category.WRISTS,
        priority=Priority.LOW,
        sort_order=50,
    ),
    _interval(
        slug="circulation-60",
        title="Move your legs",
        description="Circulation",
        body="""Circulation break.

Prolonged sitting slows blood flow in the legs.

- Stand and walk for 2 minutes
- 10 calf raises
- Rotate each ankle 10 times

If you have a standing desk, switch position now.""",
        minutes=60,
        category=Category.CIRCULATION,
        priority=Priority.LOW,
        enabled=False,  # overlaps the 50-minute break; opt-in
        sort_order=60,
    ),
]

# ---------------------------------------------------------------------------
# Fixed clock-time reminders
# ---------------------------------------------------------------------------
FIXED_REMINDERS: List[Reminder] = [
    _fixed(
        slug="morning-prep",
        title="Morning preparation",
        description="Start of day routine",
        body="""Morning preparation:

- Drink warm water
- Take medication
- Check posture
- Set your monitor so the top edge is at eye level""",
        time="07:00",
        category=Category.MEDICATION,
        priority=Priority.HIGH,
        escalate=True,
        sort_order=210,
    ),
    _fixed(
        slug="lunch",
        title="Lunch reminder",
        description="Midday meal",
        body="""Lunch reminder:

- Stop coding
- Eat slowly
- Chew properly
- Avoid eating while looking at code
- Avoid carbonated drinks and excessive caffeine""",
        time="12:30",
        category=Category.NUTRITION,
        priority=Priority.LOW,
        sort_order=220,
    ),
    _fixed(
        slug="post-lunch-walk",
        title="Post-meal walk",
        description="10 minutes after eating",
        body="""Post-meal activity:

Take a 10-minute walk.

Benefits:

- Better digestion
- Lower glucose spike
- Improved circulation""",
        time="13:10",
        category=Category.NUTRITION,
        priority=Priority.LOW,
        sort_order=230,
    ),
    _fixed(
        slug="dinner",
        title="Dinner reminder",
        description="Evening meal",
        body="""Healthy eating reminder:

- Stop coding while eating
- Eat slowly
- Chew properly
- Avoid carbonated drinks
- Avoid excessive caffeine

Keep late-night meals light.""",
        time="19:00",
        category=Category.NUTRITION,
        priority=Priority.LOW,
        sort_order=240,
    ),
    _fixed(
        slug="post-dinner-walk",
        title="Post-dinner walk",
        description="10 minutes after eating",
        body="""Post-meal activity:

Take a 10-minute walk.

Benefits:

- Better digestion
- Lower glucose spike
- Improved circulation""",
        time="19:40",
        category=Category.NUTRITION,
        priority=Priority.LOW,
        enabled=False,
        sort_order=250,
    ),
    _fixed(
        slug="night-mode",
        title="Night mode",
        description="Blue light and intensity",
        body="""Night mode:

- Enable Windows night light
- Reduce screen brightness
- Avoid intense programming
- No more caffeine tonight

Deep debugging after this hour costs you
tomorrow's focus.""",
        time="20:00",
        category=Category.SLEEP,
        priority=Priority.LOW,
        sort_order=260,
    ),
    _fixed(
        slug="sleep-prep",
        title="Wind down for sleep",
        description="Sleep protection",
        body="""Sleep protection:

- Close the editor and commit what you have
- Reduce blue light
- Write tomorrow's first task down, then stop thinking about it
- Stretch your neck and shoulders

Sleep is the only recovery mechanism your
eyes, spine and brain actually have.""",
        time="22:30",
        category=Category.SLEEP,
        priority=Priority.LOW,
        sort_order=270,
    ),
]

BUILTIN_REMINDERS: List[Reminder] = INTERVAL_REMINDERS + FIXED_REMINDERS


def seed_builtin_reminders(repo) -> int:
    """Insert any built-in reminder that is not present yet.

    Returns the number of newly created rows.
    """
    created = 0
    for template in BUILTIN_REMINDERS:
        if repo.get_reminder_by_slug(template.slug or "") is None:
            # Copy so the module-level template is never mutated with an id.
            from dataclasses import replace

            repo.create_reminder(replace(template))
            created += 1
        else:
            repo.upsert_builtin(template)
    if created:
        log.info("Seeded %s built-in reminders", created)
    return created


def escalation_messages(reminder: Reminder) -> List[str]:
    """Follow-up wording used when a reminder is ignored.

    Level 0 is the reminder itself; level 1 and 2 get progressively firmer.
    """
    by_category = {
        Category.MOVEMENT: [
            "Please stand up. Your body needs movement.",
            "Continuous sitting increases physical strain. Stand up now, even for one minute.",
        ],
        Category.POSTURE: [
            "Posture check is still open. Reset your position.",
            "Sustained forward-head posture is what turns into chronic neck pain.",
        ],
        Category.EYES: [
            "Your eyes are still on the screen. Look away for 20 seconds.",
            "Continuous screen focus dries the eyes and strains focus muscles.",
        ],
        Category.HYDRATION: [
            "Still no water. Take a glass now.",
            "Mild dehydration shows up as headache and lost focus before thirst does.",
        ],
        Category.MEDICATION: [
            "Medication is still unconfirmed for today.",
            "Please confirm your medication - this is the one reminder worth interrupting for.",
        ],
    }
    default = [
        f"Reminder still open: {reminder.title}.",
        f"{reminder.title} has been pending for a while. Please take a moment.",
    ]
    return by_category.get(reminder.category, default)
