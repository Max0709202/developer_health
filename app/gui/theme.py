"""Application theming.

A single palette dictionary drives one Qt style sheet template, so light and
dark mode differ only by their colour table.  Widgets opt into semantic roles
via ``objectName`` / dynamic properties rather than inline colours, which
keeps the styling in one place.
"""

from __future__ import annotations

from typing import Dict

DARK: Dict[str, str] = {
    "bg": "#0f1720",
    "surface": "#161f2b",
    "surface_alt": "#1d2836",
    "surface_hover": "#243244",
    "border": "#2a3746",
    "text": "#e6edf5",
    "text_muted": "#8fa3b8",
    "text_faint": "#64778c",
    "accent": "#38bdf8",
    "accent_hover": "#7dd3fc",
    "accent_text": "#04202e",
    "success": "#22c55e",
    "warning": "#f59e0b",
    "danger": "#ef4444",
    "shadow": "rgba(0, 0, 0, 160)",
}

LIGHT: Dict[str, str] = {
    "bg": "#f2f5f9",
    "surface": "#ffffff",
    "surface_alt": "#f7f9fc",
    "surface_hover": "#e9eef5",
    "border": "#dbe3ec",
    "text": "#16202b",
    "text_muted": "#5b6b7c",
    "text_faint": "#8b9aab",
    "accent": "#0284c7",
    "accent_hover": "#0369a1",
    "accent_text": "#ffffff",
    "success": "#16a34a",
    "warning": "#d97706",
    "danger": "#dc2626",
    "shadow": "rgba(15, 23, 32, 40)",
}

CATEGORY_COLORS = {
    "eyes": "#38bdf8",
    "movement": "#22c55e",
    "posture": "#a78bfa",
    "hydration": "#06b6d4",
    "nutrition": "#f59e0b",
    "wrists": "#f472b6",
    "circulation": "#fb7185",
    "sleep": "#818cf8",
    "medication": "#34d399",
    "general": "#94a3b8",
}

PRIORITY_COLORS = {"low": "#38bdf8", "medium": "#f59e0b", "high": "#ef4444"}

FONT_STACK = '"Segoe UI Variable Display", "Segoe UI", "Yu Gothic UI", Inter, sans-serif'

STYLESHEET = """
* {{
    font-family: {font};
}}

QWidget {{
    background-color: {bg};
    color: {text};
    font-size: 13px;
}}

QToolTip {{
    background-color: {surface_alt};
    color: {text};
    border: 1px solid {border};
    padding: 6px 8px;
    border-radius: 6px;
}}

/* ---------------------------------------------------------------- cards */
QFrame#Card, QFrame#StatTile {{
    background-color: {surface};
    border: 1px solid {border};
    border-radius: 14px;
}}

QFrame#StatTile:hover {{
    border: 1px solid {accent};
}}

QFrame#Divider {{
    background-color: {border};
    max-height: 1px;
    border: none;
}}

/* -------------------------------------------------------------- labels */
QLabel#H1 {{ font-size: 26px; font-weight: 600; }}
QLabel#H2 {{ font-size: 19px; font-weight: 600; }}
QLabel#H3 {{ font-size: 15px; font-weight: 600; }}
QLabel#Muted  {{ color: {text_muted}; }}
QLabel#Faint  {{ color: {text_faint}; font-size: 12px; }}
QLabel#TileValue {{ font-size: 28px; font-weight: 600; }}
QLabel#TileLabel {{ color: {text_muted}; font-size: 12px;
                    letter-spacing: 0.6px; text-transform: uppercase; }}
QLabel#Body {{ font-size: 14px; line-height: 150%; }}

/* ------------------------------------------------------------- sidebar */
QFrame#Sidebar {{
    background-color: {surface};
    border-right: 1px solid {border};
}}

QPushButton#NavButton {{
    background: transparent;
    border: none;
    border-radius: 9px;
    padding: 11px 14px;
    text-align: left;
    font-size: 14px;
    color: {text_muted};
}}
QPushButton#NavButton:hover  {{ background-color: {surface_hover}; color: {text}; }}
QPushButton#NavButton:checked {{ background-color: {accent}; color: {accent_text}; font-weight: 600; }}

/* ------------------------------------------------------------- buttons */
QPushButton {{
    background-color: {surface_alt};
    color: {text};
    border: 1px solid {border};
    border-radius: 9px;
    padding: 9px 16px;
    font-size: 13px;
}}
QPushButton:hover    {{ background-color: {surface_hover}; }}
QPushButton:pressed  {{ background-color: {border}; }}
QPushButton:disabled {{ color: {text_faint}; background-color: {surface}; }}

QPushButton#Primary {{
    background-color: {accent};
    color: {accent_text};
    border: none;
    font-weight: 600;
}}
QPushButton#Primary:hover {{ background-color: {accent_hover}; }}

QPushButton#Danger {{ color: {danger}; border-color: {danger}; background: transparent; }}
QPushButton#Danger:hover {{ background-color: {danger}; color: #ffffff; }}

QPushButton#Ghost {{ background: transparent; border: none; color: {text_muted}; }}
QPushButton#Ghost:hover {{ color: {text}; background-color: {surface_hover}; }}

QPushButton#Rating {{
    background-color: {surface_alt};
    border: 1px solid {border};
    border-radius: 10px;
    min-width: 44px;
    min-height: 40px;
    font-size: 15px;
    font-weight: 600;
}}
QPushButton#Rating:hover {{ border-color: {accent}; }}
QPushButton#Rating:checked {{ background-color: {accent}; color: {accent_text}; border-color: {accent}; }}

/* --------------------------------------------------------------- input */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QComboBox, QTimeEdit {{
    background-color: {surface_alt};
    border: 1px solid {border};
    border-radius: 9px;
    padding: 8px 10px;
    selection-background-color: {accent};
    selection-color: {accent_text};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
QSpinBox:focus, QComboBox:focus, QTimeEdit:focus {{
    border: 1px solid {accent};
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background-color: {surface_alt};
    border: 1px solid {border};
    selection-background-color: {accent};
    selection-color: {accent_text};
    outline: none;
}}
QSpinBox::up-button, QSpinBox::down-button,
QTimeEdit::up-button, QTimeEdit::down-button {{ width: 18px; background: {surface_hover}; border: none; }}

/* ------------------------------------------------------------- toggles */
QCheckBox {{ spacing: 9px; }}
QCheckBox::indicator {{
    width: 18px; height: 18px;
    border-radius: 5px;
    border: 1px solid {border};
    background-color: {surface_alt};
}}
QCheckBox::indicator:checked {{ background-color: {accent}; border-color: {accent}; }}

/* --------------------------------------------------------------- lists */
QListWidget, QTableWidget, QTreeWidget {{
    background-color: {surface};
    border: 1px solid {border};
    border-radius: 12px;
    outline: none;
    padding: 4px;
}}
QListWidget::item {{ padding: 4px; border-radius: 9px; }}
QListWidget::item:selected {{ background-color: {surface_hover}; }}

QHeaderView::section {{
    background-color: {surface_alt};
    color: {text_muted};
    border: none;
    border-bottom: 1px solid {border};
    padding: 8px;
    font-weight: 600;
}}
QTableWidget {{ gridline-color: {border}; }}
QTableWidget::item {{ padding: 6px; }}

/* ------------------------------------------------------------ progress */
QProgressBar {{
    background-color: {surface_alt};
    border: none;
    border-radius: 6px;
    height: 8px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{ background-color: {accent}; border-radius: 6px; }}

/* ------------------------------------------------------------ scrolling */
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {border}; border-radius: 5px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: {text_faint}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {border}; border-radius: 5px; min-width: 32px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---------------------------------------------------------------- tabs */
QTabWidget::pane {{ border: 1px solid {border}; border-radius: 12px; top: -1px; }}
QTabBar::tab {{
    background: transparent;
    color: {text_muted};
    padding: 9px 16px;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{ color: {text}; border-bottom: 2px solid {accent}; }}

/* -------------------------------------------------------------- dialog */
QFrame#ModalCard {{
    background-color: {surface};
    border: 1px solid {border};
    border-radius: 18px;
}}

QFrame#ToastCard {{
    background-color: {surface};
    border: 1px solid {border};
    border-left: 4px solid {accent};
    border-radius: 14px;
}}

QMenu {{
    background-color: {surface};
    border: 1px solid {border};
    border-radius: 10px;
    padding: 6px;
}}
QMenu::item {{ padding: 8px 22px 8px 14px; border-radius: 7px; }}
QMenu::item:selected {{ background-color: {surface_hover}; }}
QMenu::separator {{ height: 1px; background: {border}; margin: 5px 8px; }}
"""


_ACTIVE_DARK = True


def palette(dark: bool = True) -> Dict[str, str]:
    return dict(DARK if dark else LIGHT)


def current_palette() -> Dict[str, str]:
    """Palette of the theme currently applied to the application.

    Custom-painted widgets (the score ring, the bar chart) cannot read colours
    from the style sheet, so they read them from here instead.
    """
    return palette(_ACTIVE_DARK)


def is_dark_theme() -> bool:
    return _ACTIVE_DARK


def build_stylesheet(dark: bool = True) -> str:
    colors = palette(dark)
    colors["font"] = FONT_STACK
    return STYLESHEET.format(**colors)


def apply_theme(app, dark: bool = True) -> None:
    """Apply the stylesheet to a ``QApplication`` and record the active theme."""
    global _ACTIVE_DARK
    _ACTIVE_DARK = dark
    app.setStyleSheet(build_stylesheet(dark))


def category_color(category: str) -> str:
    return CATEGORY_COLORS.get(category, CATEGORY_COLORS["general"])


def priority_color(priority: str) -> str:
    return PRIORITY_COLORS.get(priority, PRIORITY_COLORS["low"])
