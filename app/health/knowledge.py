"""Developer health knowledge base.

Static, offline reference content shown in the Knowledge tab and used by the
local assistant to build its answers.  Everything here is general ergonomic
and occupational-health guidance - it is deliberately non-diagnostic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

DISCLAIMER = (
    "This is general ergonomic guidance for computer work, not medical advice. "
    "It cannot diagnose anything. If a symptom is severe, persistent, worsening, "
    "or comes with numbness, weakness, chest pain or visual loss, see a doctor."
)


@dataclass
class Topic:
    key: str
    title: str
    icon: str
    summary: str
    warnings: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)
    keywords: List[str] = field(default_factory=list)
    quick_actions: List[str] = field(default_factory=list)


TOPICS: List[Topic] = [
    Topic(
        key="eyes",
        title="Eye Health",
        icon="👁",
        summary=(
            "Screen work reduces your blink rate by roughly half. The result is dry, "
            "tired eyes and blurred focus by the end of the day."
        ),
        warnings=[
            "Digital eye strain from uninterrupted close focus",
            "Dry eye from a reduced blink rate",
            "Glare and harsh contrast between a dark room and a bright monitor",
        ],
        recommendations=[
            "Blink regularly, and deliberately blink fully every so often",
            "Follow the 20-20-20 rule: every 20 minutes look 20 feet away for 20 seconds",
            "Adjust monitor brightness to match the room, not to overpower it",
            "Avoid a dark room with a bright monitor - light the wall behind the screen",
            "Use night mode / reduced blue light after 8 PM",
            "Keep the monitor 50-70 cm away from your eyes",
            "Put the top of the screen at or slightly below eye level",
        ],
        keywords=[
            "eye", "eyes", "vision", "blurry", "dry eye", "strain", "screen",
            "headache", "burning eyes", "light", "brightness", "blue light",
        ],
        quick_actions=[
            "Look out of a window for 20 seconds now",
            "Lower brightness one step and see if it feels easier",
        ],
    ),
    Topic(
        key="neck_spine",
        title="Neck and Spine",
        icon="🦴",
        summary=(
            "Every 2.5 cm your head drifts forward adds roughly 4-5 kg of effective "
            "load on the neck muscles. Over a 12-hour day that is the single biggest "
            "postural cost of programming."
        ),
        warnings=[
            "Forward head posture ('tech neck')",
            "Rounded shoulders from typing on a laptop keyboard",
            "Slouching and a collapsed lower back",
            "Long static holds - staying still is as harmful as sitting badly",
        ],
        recommendations=[
            "Put the top of the monitor at eye level so you look slightly down, not forward",
            "Use an external keyboard and mouse whenever you work on a laptop",
            "Set chair height so hips are level with or slightly above the knees",
            "Support the lower back; keep both feet flat on the floor",
            "Pull the shoulder blades back and down a few times an hour",
            "Change position regularly - the best posture is the next one",
        ],
        keywords=[
            "neck", "spine", "back", "shoulder", "shoulders", "posture", "slouch",
            "hunch", "stiff", "upper back", "tech neck", "chair", "monitor height",
        ],
        quick_actions=[
            "Chin tuck: pull your chin straight back, hold 5 seconds, repeat 5 times",
            "Raise the monitor until the top edge is level with your eyes",
        ],
    ),
    Topic(
        key="wrists",
        title="Wrist and Hand Protection",
        icon="✋",
        summary=(
            "Carpal tunnel strain comes from sustained wrist extension and repetitive "
            "small movements, not from typing itself."
        ),
        warnings=[
            "Carpal tunnel syndrome risk from bent-wrist typing",
            "Tendon irritation from heavy mouse use",
            "Numbness or tingling in the thumb, index or middle finger",
        ],
        recommendations=[
            "Keep the wrist straight and neutral - never resting bent-up on the desk edge",
            "Keep the keyboard flat or slightly negatively tilted",
            "Reduce mouse dependence: learn keyboard shortcuts for your editor",
            "Stretch the fingers and extend each wrist gently every couple of hours",
            "Let the forearm, not the wrist, carry the mouse movement",
            "Take the hands off the keyboard entirely during breaks",
        ],
        keywords=[
            "wrist", "hand", "finger", "thumb", "carpal", "tingling", "numb",
            "numbness", "mouse", "typing", "rsi", "tendon", "forearm",
        ],
        quick_actions=[
            "Shake out both hands for 10 seconds",
            "Extend one arm, palm up, and gently pull the fingers down for 15 seconds",
        ],
    ),
    Topic(
        key="circulation",
        title="Circulation",
        icon="🩸",
        summary=(
            "Uninterrupted sitting slows venous return from the legs. Long-haul sitting "
            "is a recognised risk factor for deep vein thrombosis."
        ),
        warnings=[
            "Deep vein thrombosis risk from prolonged immobility",
            "Leg swelling and heaviness late in the day",
            "Reduced blood flow to the brain, which shows up as afternoon fog",
        ],
        recommendations=[
            "Walk for a few minutes every hour - frequency matters more than duration",
            "Move the legs while seated: ankle circles, calf raises, knee extensions",
            "Use a standing desk for part of the day if you have one",
            "Stand up during calls that do not need your screen",
            "Stay hydrated; dehydration thickens the blood",
        ],
        keywords=[
            "circulation", "legs", "leg", "swelling", "dvt", "thrombosis", "blood",
            "numb legs", "sitting", "standing desk", "feet", "cold feet",
        ],
        quick_actions=[
            "Stand up and walk to the far side of the room and back",
            "20 calf raises at the desk",
        ],
    ),
    Topic(
        key="digestion",
        title="Digestion",
        icon="🍽",
        summary=(
            "Eating at the keyboard combines fast chewing, a compressed abdomen and no "
            "post-meal movement - the three things digestion likes least."
        ),
        warnings=[
            "Eating while coding leads to swallowing air and eating too fast",
            "Slouching compresses the abdomen and worsens reflux",
            "Large late-night meals disturb sleep",
            "Excessive caffeine irritates the stomach lining",
        ],
        recommendations=[
            "Do not eat in front of code - step away from the desk",
            "Eat slowly and chew properly",
            "Walk for 10 minutes after meals",
            "Drink warm water rather than carbonated drinks",
            "Keep the evening meal light and at least 3 hours before sleep",
            "Cap caffeine in the afternoon",
        ],
        keywords=[
            "stomach", "digestion", "reflux", "bloat", "bloating", "heartburn",
            "eat", "eating", "meal", "food", "nausea", "gut", "caffeine", "coffee",
        ],
        quick_actions=[
            "Take a 10-minute walk if you have just eaten",
            "Swap the next coffee for warm water",
        ],
    ),
    Topic(
        key="sleep",
        title="Sleep Protection",
        icon="🌙",
        summary=(
            "Late intense programming keeps the brain in problem-solving mode long "
            "after you close the laptop. Blue light delays melatonin on top of that."
        ),
        warnings=[
            "Blue light after dark delays sleep onset",
            "Intense debugging late at night keeps cognitive arousal high",
            "Caffeine has a half-life of roughly 5-6 hours",
        ],
        recommendations=[
            "After 20:00: reduce blue light, enable Windows night light",
            "Reduce coding intensity in the last hour - review, do not architect",
            "Avoid caffeine after mid-afternoon",
            "Write down the next task so your mind can release it",
            "Keep a consistent sleep and wake time, including weekends",
        ],
        keywords=[
            "sleep", "insomnia", "tired", "fatigue", "night", "melatonin",
            "cant sleep", "can't sleep", "awake", "exhausted", "energy",
        ],
        quick_actions=[
            "Enable Windows night light now (Settings > System > Display)",
            "Write tomorrow's first task on paper and close the editor",
        ],
    ),
    Topic(
        key="stress",
        title="Mental Load",
        icon="🧠",
        summary=(
            "Long solo debugging sessions raise sustained tension: shallow breathing, "
            "clenched jaw, raised shoulders - all of which feed back into physical pain."
        ),
        warnings=[
            "Sustained tension in jaw, shoulders and breathing",
            "Skipping meals and breaks during a deadline sprint",
            "Isolation during long remote work stretches",
        ],
        recommendations=[
            "Take a real break away from all screens, not a browser tab break",
            "Breathe out longer than you breathe in for one minute (4 in, 6 out)",
            "Unclench the jaw and drop the shoulders - check this hourly",
            "Timebox hard problems; step away and let background processing work",
            "Talk to someone once a day if you work remotely",
        ],
        keywords=[
            "stress", "anxiety", "burnout", "overwhelm", "focus", "concentration",
            "jaw", "tense", "tension", "pressure", "deadline", "mental",
        ],
        quick_actions=[
            "One minute of 4-in / 6-out breathing",
            "Stand up, unclench your jaw, drop your shoulders",
        ],
    ),
    Topic(
        key="hydration",
        title="Hydration",
        icon="💧",
        summary=(
            "Losing even 1-2% of body water measurably reduces concentration and "
            "raises perceived effort - and thirst arrives after that point."
        ),
        warnings=[
            "Coffee-only mornings",
            "Headache and fog that get blamed on the problem, not on dehydration",
        ],
        recommendations=[
            "Keep a filled glass or bottle within arm's reach",
            "Aim for 6-8 glasses across the working day",
            "Prefer warm or room-temperature water during long work blocks",
            "Match every coffee with a glass of water",
        ],
        keywords=["water", "hydration", "thirsty", "dehydrated", "drink", "headache"],
        quick_actions=["Fill a glass now and log it on the dashboard"],
    ),
]

TOPICS_BY_KEY: Dict[str, Topic] = {topic.key: topic for topic in TOPICS}

# Reminder categories map onto knowledge topics for "learn more" links.
CATEGORY_TO_TOPIC = {
    "eyes": "eyes",
    "posture": "neck_spine",
    "movement": "circulation",
    "circulation": "circulation",
    "wrists": "wrists",
    "nutrition": "digestion",
    "hydration": "hydration",
    "sleep": "sleep",
    "medication": "stress",
    "general": "stress",
}


def get_topic(key: str) -> Optional[Topic]:
    return TOPICS_BY_KEY.get(key)


def topic_for_category(category: str) -> Optional[Topic]:
    return TOPICS_BY_KEY.get(CATEGORY_TO_TOPIC.get(category, ""), None)


def search_topics(query: str) -> List[Topic]:
    """Rank topics by keyword and text overlap with ``query``."""
    text = (query or "").lower()
    if not text.strip():
        return []
    scored = []
    for topic in TOPICS:
        score = 0
        for keyword in topic.keywords:
            if keyword in text:
                # Longer keyword matches are far more specific than 'eye' in 'eyes'.
                score += 2 + len(keyword.split())
        if topic.title.lower() in text:
            score += 3
        if score:
            scored.append((score, topic))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [topic for _, topic in scored]
