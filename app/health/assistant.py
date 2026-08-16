"""Optional local health assistant.

Fully offline and rule based: it matches the question against the knowledge
base, blends in what the app has actually observed today, and answers with
general ergonomic guidance.  There is no network call and no model download,
which is what keeps the privacy promise absolute.

It never diagnoses.  Anything that looks like a red-flag symptom is answered
with "see a doctor" first and guidance second.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from app.health.knowledge import DISCLAIMER, TOPICS, Topic, search_topics
from app.utils.logging_setup import get_logger

log = get_logger("assistant")

# Phrases that should never be answered with self-care tips alone.
RED_FLAGS = [
    ("chest pain", "chest pain or pressure"),
    ("chest pressure", "chest pain or pressure"),
    ("shortness of breath", "breathing difficulty"),
    ("can't breathe", "breathing difficulty"),
    ("cant breathe", "breathing difficulty"),
    ("faint", "fainting"),
    ("fainted", "fainting"),
    ("vision loss", "sudden vision change"),
    ("lost vision", "sudden vision change"),
    ("double vision", "sudden vision change"),
    ("slurred", "speech or facial weakness"),
    ("weakness in my arm", "limb weakness"),
    ("arm weakness", "limb weakness"),
    ("leg swelling", "one-sided leg swelling with pain"),
    ("calf pain", "one-sided leg swelling with pain"),
    ("blood", "bleeding"),
    ("severe pain", "severe or worsening pain"),
    ("worst headache", "sudden severe headache"),
]

GREETINGS = ("hi", "hello", "hey", "yo", "good morning", "good evening")

STATUS_TRIGGERS = (
    "how am i doing", "my stats", "my score", "today", "how was my day",
    "am i ok", "summary", "how have i been",
)

WHAT_NOW_TRIGGERS = (
    "what should i do", "what now", "help me now", "quick", "right now",
    "break idea", "what can i do",
)


@dataclass
class Answer:
    text: str
    topic_keys: List[str] = field(default_factory=list)
    quick_actions: List[str] = field(default_factory=list)
    urgent: bool = False

    @property
    def topic(self) -> str:
        return self.topic_keys[0] if self.topic_keys else "general"


class HealthAssistant:
    """Rule-based assistant over the local knowledge base and local stats."""

    def __init__(self, repo=None, tracker=None) -> None:
        self.repo = repo
        self.tracker = tracker

    # -- public API ---------------------------------------------------------
    def ask(self, question: str) -> Answer:
        text = (question or "").strip()
        if not text:
            return Answer(text="Ask me about eyes, neck, wrists, sitting, sleep, "
                               "digestion or stress and I'll suggest what usually helps.")

        answer = self._build_answer(text)
        if self.repo is not None:
            try:
                self.repo.log_assistant(text, answer.text, answer.topic)
            except Exception:  # pragma: no cover - logging must never break the reply
                log.exception("Could not store assistant history")
        return answer

    # -- answer construction ------------------------------------------------
    def _build_answer(self, text: str) -> Answer:
        lowered = text.lower()

        red_flag = self._red_flag(lowered)
        if red_flag:
            return Answer(
                text=(
                    f"You mentioned {red_flag}. That is outside anything this app "
                    "should advise on.\n\n"
                    "Please contact a doctor or your local emergency number now, "
                    "especially if it started suddenly or is getting worse.\n\n"
                    "I can help with desk ergonomics once you are safe."
                ),
                urgent=True,
                topic_keys=["urgent"],
            )

        if any(lowered.startswith(greet) for greet in GREETINGS) and len(lowered) < 24:
            return Answer(text=self._greeting(), topic_keys=["general"])

        if any(trigger in lowered for trigger in STATUS_TRIGGERS):
            return Answer(text=self._status_report(), topic_keys=["general"])

        matches = search_topics(lowered)
        if matches:
            return self._topic_answer(matches[:2])

        if any(trigger in lowered for trigger in WHAT_NOW_TRIGGERS):
            return Answer(text=self._what_now(), topic_keys=["general"],
                          quick_actions=["Stand up and walk for two minutes"])

        return Answer(
            text=(
                "I could not match that to a topic I know.\n\n"
                "Try naming the body part or the problem, for example:\n"
                "  - \"I have neck pain\"\n"
                "  - \"my wrist tingles\"\n"
                "  - \"my eyes burn in the evening\"\n"
                "  - \"I can't sleep after coding late\"\n\n"
                "You can also ask \"how am I doing today?\" for your own numbers."
            ),
            topic_keys=["general"],
        )

    def _red_flag(self, lowered: str) -> Optional[str]:
        for phrase, label in RED_FLAGS:
            if phrase in lowered:
                return label
        return None

    def _topic_answer(self, topics: List[Topic]) -> Answer:
        primary = topics[0]
        lines = [f"{primary.icon}  {primary.title}", "", primary.summary, ""]

        lines.append("Possible causes:")
        for warning in primary.warnings[:4]:
            lines.append(f"  - {warning}")
        lines.append("")

        lines.append("Suggestions:")
        for recommendation in primary.recommendations[:5]:
            lines.append(f"  - {recommendation}")

        context = self._context_note(primary)
        if context:
            lines += ["", context]

        if len(topics) > 1:
            lines += ["", f"Related: {topics[1].title} - {topics[1].summary}"]

        lines += ["", DISCLAIMER]
        return Answer(
            text="\n".join(lines),
            topic_keys=[topic.key for topic in topics],
            quick_actions=list(primary.quick_actions),
        )

    def _context_note(self, topic: Topic) -> str:
        """Add a line grounded in what the app has actually measured today."""
        notes: List[str] = []
        if self.tracker is not None:
            state = self.tracker.snapshot()
            if state.continuous_seconds >= 45 * 60:
                notes.append(
                    f"You have been at the keyboard for {state.continuous_label} "
                    "without a logged break - that alone could explain a lot of this."
                )
        if self.repo is not None:
            try:
                stats = self.repo.get_daily_stats()
            except Exception:
                stats = None
            if stats is not None:
                if topic.key == "hydration" and stats.water_glasses < 4:
                    notes.append(f"You have logged {stats.water_glasses} glasses of water today.")
                if topic.key == "eyes" and stats.eye_breaks < 5:
                    notes.append(
                        f"Only {stats.eye_breaks} eye breaks logged today - "
                        "the 20-20-20 reminder is the cheapest fix here."
                    )
                if topic.key in ("neck_spine", "circulation") and stats.usage_seconds > 6 * 3600:
                    notes.append(f"Screen time today is already {stats.usage_label}.")
        return "\n".join(f"Your data: {note}" for note in notes)

    def _greeting(self) -> str:
        return (
            "Hello. I can help with the usual developer complaints:\n"
            "eyes, neck and shoulders, wrists, circulation, digestion, sleep and stress.\n\n"
            "Describe what you feel, or ask \"how am I doing today?\""
        )

    def _status_report(self) -> str:
        if self.repo is None:
            return "No data available yet."
        from app.health.scoring import grade, score_breakdown

        stats = self.repo.get_daily_stats()
        lines = [
            "Today so far",
            "",
            f"  Screen time      {stats.usage_label}",
            f"  Breaks           {stats.breaks_taken}",
            f"  Eye breaks       {stats.eye_breaks}",
            f"  Water            {stats.water_glasses} glasses",
            f"  Posture checks   {stats.posture_checks}",
            f"  Medication       {stats.medication_status}",
            f"  Health score     {stats.health_score}/100 ({grade(stats.health_score)})",
            "",
        ]
        weakest = sorted(
            [c for c in score_breakdown(stats) if c.applicable], key=lambda c: c.value
        )
        if weakest and weakest[0].value < 0.7:
            component = weakest[0]
            lines.append(
                f"Weakest area: {component.label} ({component.detail}). "
                "That is where one small change would help most."
            )
        else:
            lines.append("Nothing is standing out as a problem right now. Keep going.")
        return "\n".join(lines)

    def _what_now(self) -> str:
        actions = []
        for topic in TOPICS:
            actions.extend(topic.quick_actions[:1])
        chosen = actions[:5]
        return "Quick things you can do in under two minutes:\n\n" + "\n".join(
            f"  {index}. {action}" for index, action in enumerate(chosen, start=1)
        )

    # -- suggestions shown in the UI ---------------------------------------
    @staticmethod
    def suggested_questions() -> List[str]:
        return [
            "I have neck pain",
            "My wrist tingles when I use the mouse",
            "My eyes burn in the evening",
            "I can't sleep after coding late",
            "My legs feel heavy after sitting all day",
            "How am I doing today?",
        ]
