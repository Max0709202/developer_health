"""Daily health score.

The score is a weighted average of the behaviours the app can actually
observe.  Components that do not apply to a given day (no reminders fired, no
medication answer, a two-minute session) are dropped and the remaining weights
are renormalised, so a short day is never punished for missing data.

The rubric is deliberately transparent - the dashboard shows the same
breakdown that produces the number, because an opaque score is a score users
stop trusting.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

# Behavioural targets, expressed per hour of measured computer use.
BREAKS_PER_HOUR = 1.0
EYE_BREAKS_PER_HOUR = 3.0  # the 20-20-20 rule
POSTURE_CHECKS_PER_HOUR = 0.5  # every two hours
WATER_GLASSES_PER_HOUR = 0.75
WATER_DAILY_TARGET = 8

# Sitting beyond this many hours starts costing points.
OVERWORK_THRESHOLD_HOURS = 12.0
OVERWORK_MAX_PENALTY = 10


@dataclass
class ScoreComponent:
    key: str
    label: str
    weight: int
    value: float          # 0.0 - 1.0
    detail: str = ""
    applicable: bool = True

    @property
    def points(self) -> float:
        return self.weight * self.value


def _ratio(actual: float, target: float) -> float:
    if target <= 0:
        return 1.0
    return max(0.0, min(1.0, actual / target))


def score_breakdown(stats) -> List[ScoreComponent]:
    """Return the per-component detail behind :func:`compute_health_score`."""
    hours = max(0.0, stats.usage_seconds / 3600.0)
    components: List[ScoreComponent] = []

    # 1. Did the user act on the reminders they received?
    components.append(
        ScoreComponent(
            key="compliance",
            label="Reminder compliance",
            weight=30,
            value=_ratio(stats.reminders_completed, stats.reminders_fired),
            detail=f"{stats.reminders_completed}/{stats.reminders_fired} completed",
            applicable=stats.reminders_fired > 0,
        )
    )

    # 2. Movement: roughly one real break per hour at the keyboard.
    break_target = max(1.0, hours * BREAKS_PER_HOUR)
    components.append(
        ScoreComponent(
            key="movement",
            label="Movement breaks",
            weight=20,
            value=_ratio(stats.breaks_taken, break_target),
            detail=f"{stats.breaks_taken}/{break_target:.0f} breaks",
            applicable=hours >= 1.0,
        )
    )

    # 3. Eyes: three 20-20-20 pauses per hour.
    eye_target = max(1.0, hours * EYE_BREAKS_PER_HOUR)
    components.append(
        ScoreComponent(
            key="eyes",
            label="Eye breaks",
            weight=15,
            value=_ratio(stats.eye_breaks, eye_target),
            detail=f"{stats.eye_breaks}/{eye_target:.0f} eye breaks",
            applicable=hours >= 1.0,
        )
    )

    # 4. Hydration, scaled to the length of the day and capped at 8 glasses.
    water_target = max(2.0, min(float(WATER_DAILY_TARGET), hours * WATER_GLASSES_PER_HOUR))
    components.append(
        ScoreComponent(
            key="hydration",
            label="Hydration",
            weight=15,
            value=_ratio(stats.water_glasses, water_target),
            detail=f"{stats.water_glasses}/{water_target:.0f} glasses",
            applicable=hours >= 0.5,
        )
    )

    # 5. Posture checks every couple of hours.
    posture_target = max(1.0, hours * POSTURE_CHECKS_PER_HOUR)
    components.append(
        ScoreComponent(
            key="posture",
            label="Posture checks",
            weight=10,
            value=_ratio(stats.posture_checks, posture_target),
            detail=f"{stats.posture_checks}/{posture_target:.0f} checks",
            applicable=hours >= 2.0,
        )
    )

    # 6. Medication, when the user answered the startup check.
    medication_value = {"yes": 1.0, "later": 0.5, "no": 0.0}.get(stats.medication_status, 0.0)
    components.append(
        ScoreComponent(
            key="medication",
            label="Medication",
            weight=10,
            value=medication_value,
            detail=stats.medication_status.replace("unknown", "not answered"),
            applicable=stats.medication_status != "unknown",
        )
    )

    return components


def overwork_penalty(usage_seconds: int) -> int:
    """Points deducted for very long uninterrupted computer days."""
    hours = usage_seconds / 3600.0
    if hours <= OVERWORK_THRESHOLD_HOURS:
        return 0
    excess = hours - OVERWORK_THRESHOLD_HOURS
    return int(min(OVERWORK_MAX_PENALTY, round(excess * 3)))


def compute_health_score(stats) -> int:
    """Score the day from 0 to 100."""
    components = [c for c in score_breakdown(stats) if c.applicable]
    if not components:
        return 0
    total_weight = sum(c.weight for c in components)
    earned = sum(c.points for c in components)
    score = (earned / total_weight) * 100.0 if total_weight else 0.0
    score -= overwork_penalty(stats.usage_seconds)
    return int(max(0, min(100, round(score))))


def grade(score: int) -> str:
    if score >= 85:
        return "Excellent"
    if score >= 70:
        return "Good"
    if score >= 55:
        return "Fair"
    if score >= 35:
        return "Needs attention"
    return "At risk"


def grade_color(score: int) -> str:
    if score >= 85:
        return "#22c55e"
    if score >= 70:
        return "#84cc16"
    if score >= 55:
        return "#eab308"
    if score >= 35:
        return "#f97316"
    return "#ef4444"


def weekly_recommendations(stats_list: List, most_ignored: Optional[tuple] = None) -> List[str]:
    """Turn a week of rollups into a short list of concrete suggestions."""
    active = [s for s in stats_list if s.usage_seconds > 0]
    if not active:
        return ["Not enough data yet - keep the guardian running for a few days."]

    tips: List[str] = []
    avg_hours = sum(s.usage_seconds for s in active) / len(active) / 3600.0
    avg_breaks = sum(s.breaks_taken for s in active) / len(active)
    fired = sum(s.reminders_fired for s in active)
    completed = sum(s.reminders_completed for s in active)
    compliance = completed / fired if fired else 0.0

    if avg_hours >= 11:
        tips.append(
            f"You averaged {avg_hours:.1f} hours per day at the computer. "
            "Try to close one hour at the end of the day rather than the start."
        )
    elif avg_hours >= 9:
        tips.append(
            f"{avg_hours:.1f} hours per day is a long stretch - protect at least "
            "one screen-free hour in the evening."
        )

    if compliance < 0.5 and fired:
        tips.append(
            f"Break compliance is {compliance * 100:.0f}%. Consider lengthening the "
            "reminder interval so each reminder gets taken seriously."
        )
    elif compliance >= 0.8:
        tips.append(f"Break compliance is {compliance * 100:.0f}% - keep it up.")

    if avg_breaks < max(1.0, avg_hours * 0.6):
        tips.append("Increase movement frequency: aim for a short walk every hour.")

    avg_water = sum(s.water_glasses for s in active) / len(active)
    if avg_water < 5:
        tips.append(f"Water intake averaged {avg_water:.1f} glasses/day - target 6 to 8.")

    if most_ignored and most_ignored[1] >= 3:
        tips.append(
            f"'{most_ignored[0]}' was ignored {most_ignored[1]} times. "
            "Either act on it or disable it - a reminder you always dismiss trains "
            "you to dismiss all of them."
        )

    missed_medication = sum(1 for s in active if s.medication_status in ("no", "later"))
    if missed_medication >= 2:
        tips.append(
            f"Medication was not confirmed on {missed_medication} days. "
            "Consider an earlier morning reminder."
        )

    if not tips:
        tips.append("Balanced week. Maintain your current routine.")
    return tips
