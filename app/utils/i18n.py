"""Minimal interface translation.

A gettext-style lookup keyed on the English source string: ``tr("Dashboard")``
returns the translation when one exists and the English text otherwise.  That
means an incomplete catalogue degrades to English rather than to a blank
label, and adding a language is a pure data change.

User-authored content (reminder titles and bodies) is deliberately never
translated - it is the user's own text.
"""

from __future__ import annotations

from typing import Dict

CATALOGS: Dict[str, Dict[str, str]] = {
    "en": {},
    "ja": {
        # Navigation
        "Dashboard": "ダッシュボード",
        "Reminders": "リマインダー",
        "Statistics": "統計",
        "Knowledge": "健康知識",
        "Assistant": "アシスタント",
        "Settings": "設定",
        # Dashboard
        "Today's Health Summary": "今日の健康サマリー",
        "Coding Time": "作業時間",
        "Breaks": "休憩",
        "Water": "水分",
        "Eye Breaks": "目の休憩",
        "Posture Checks": "姿勢チェック",
        "Medication": "服薬",
        "Health Score": "健康スコア",
        "Work session": "作業セッション",
        "Next reminder": "次のリマインダー",
        "Completed": "完了",
        "Not answered": "未回答",
        "Log water": "水分を記録",
        "Log eye break": "目の休憩を記録",
        "Take a break": "休憩する",
        "Posture check": "姿勢チェック",
        # Reminder actions
        "Done": "完了",
        "Snooze 10 minutes": "10分後に再通知",
        "Skip today": "今日はスキップ",
        "Snooze": "スヌーズ",
        "Remind me later": "後で通知",
        "Yes": "はい",
        "No": "いいえ",
        "Save": "保存",
        "Cancel": "キャンセル",
        "Close": "閉じる",
        "Add reminder": "リマインダーを追加",
        "Edit": "編集",
        "Delete": "削除",
        "Enabled": "有効",
        # Health check
        "Developer Health Check": "開発者ヘルスチェック",
        "Welcome back.": "おかえりなさい。",
        "Before starting development:": "開発を始める前に：",
        "Are you taking your essential health medications normally?":
            "必要な薬をきちんと飲んでいますか？",
        "How is your current condition?": "今の体調はいかがですか？",
        "Energy": "体力",
        "Stress": "ストレス",
        "Body discomfort": "体の不調",
        # Statistics
        "Weekly Health Report": "週間健康レポート",
        "Average coding": "平均作業時間",
        "Break compliance": "休憩実施率",
        "Most ignored reminder": "最も無視されたリマインダー",
        "Recommendation": "アドバイス",
        # Tray
        "Open dashboard": "ダッシュボードを開く",
        "Pause reminders": "リマインダーを一時停止",
        "Resume reminders": "リマインダーを再開",
        "Quit": "終了",
    },
}

_current = "en"


def set_language(code: str) -> None:
    global _current
    _current = code if code in CATALOGS else "en"


def get_language() -> str:
    return _current


def tr(text: str) -> str:
    return CATALOGS.get(_current, {}).get(text, text)
