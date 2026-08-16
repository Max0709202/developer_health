"""Reusable UI building blocks.

Small, dependency-free widgets shared by the dashboard, the health check and
the reminder card.  Keeping them here avoids the usual drift where three
pages each grow their own slightly different "stat box".
"""

from __future__ import annotations

from typing import Callable, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.gui.theme import current_palette


class Card(QFrame):
    """Rounded surface used as the base for every panel."""

    def __init__(self, parent: Optional[QWidget] = None, spacing: int = 12,
                 margins: tuple = (18, 18, 18, 18)) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(*margins)
        self.layout.setSpacing(spacing)

    def add(self, widget: QWidget) -> QWidget:
        self.layout.addWidget(widget)
        return widget


class SectionTitle(QWidget):
    """A heading with an optional muted subtitle and right-hand action."""

    def __init__(self, title: str, subtitle: str = "", action: Optional[QWidget] = None) -> None:
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)

        text_column = QVBoxLayout()
        text_column.setSpacing(2)
        heading = QLabel(title)
        heading.setObjectName("H2")
        text_column.addWidget(heading)
        if subtitle:
            caption = QLabel(subtitle)
            caption.setObjectName("Muted")
            caption.setWordWrap(True)
            text_column.addWidget(caption)
        row.addLayout(text_column, 1)
        if action is not None:
            row.addWidget(action, 0, Qt.AlignRight | Qt.AlignVCenter)


class StatTile(Card):
    """Dashboard metric: big value, label, optional target progress."""

    clicked = Signal()

    def __init__(
        self,
        label: str,
        value: str = "-",
        caption: str = "",
        accent: Optional[str] = None,
        target: Optional[int] = None,
    ) -> None:
        super().__init__(spacing=6, margins=(16, 14, 16, 14))
        self.setObjectName("StatTile")
        self.setMinimumWidth(150)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._accent = accent

        self.label_widget = QLabel(label.upper())
        self.label_widget.setObjectName("TileLabel")

        self.value_widget = QLabel(value)
        self.value_widget.setObjectName("TileValue")
        if accent:
            self.value_widget.setStyleSheet(f"color: {accent};")

        self.caption_widget = QLabel(caption)
        self.caption_widget.setObjectName("Faint")
        self.caption_widget.setVisible(bool(caption))

        self.layout.addWidget(self.label_widget)
        self.layout.addWidget(self.value_widget)
        self.layout.addWidget(self.caption_widget)

        self.progress: Optional[QProgressBar] = None
        if target:
            self.progress = QProgressBar()
            self.progress.setMaximum(max(1, target))
            self.progress.setTextVisible(False)
            self.progress.setFixedHeight(6)
            self.layout.addWidget(self.progress)

    def set_value(self, value: str, caption: str = "", progress: Optional[int] = None) -> None:
        self.value_widget.setText(value)
        if caption:
            self.caption_widget.setText(caption)
            self.caption_widget.setVisible(True)
        if self.progress is not None and progress is not None:
            self.progress.setValue(min(progress, self.progress.maximum()))

    def set_accent(self, color: str) -> None:
        self._accent = color
        self.value_widget.setStyleSheet(f"color: {color};")

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class RatingSelector(QWidget):
    """A 1-5 selector used by the health check for energy/stress/discomfort."""

    changed = Signal(int)

    def __init__(self, label: str, low_hint: str = "", high_hint: str = "",
                 maximum: int = 5) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        caption = QLabel(label)
        caption.setObjectName("H3")
        layout.addWidget(caption)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for number in range(1, maximum + 1):
            button = QPushButton(str(number))
            button.setObjectName("Rating")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            self.group.addButton(button, number)
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)

        if low_hint or high_hint:
            hints = QHBoxLayout()
            left = QLabel(low_hint)
            left.setObjectName("Faint")
            right = QLabel(high_hint)
            right.setObjectName("Faint")
            hints.addWidget(left)
            hints.addStretch(1)
            hints.addWidget(right)
            layout.addLayout(hints)

        self.group.idClicked.connect(self.changed.emit)

    def value(self) -> Optional[int]:
        checked = self.group.checkedId()
        return checked if checked > 0 else None

    def set_value(self, value: Optional[int]) -> None:
        if value is None:
            return
        button = self.group.button(int(value))
        if button is not None:
            button.setChecked(True)


class Badge(QLabel):
    """Small coloured pill used for categories and priorities."""

    def __init__(self, text: str, color: str = "#38bdf8") -> None:
        super().__init__(text)
        self.set_color(color)
        self.setAlignment(Qt.AlignCenter)

    def set_color(self, color: str) -> None:
        self.setStyleSheet(
            f"color: {color};"
            f"border: 1px solid {color};"
            "border-radius: 9px;"
            "padding: 2px 9px;"
            "font-size: 11px;"
            "font-weight: 600;"
            "background: transparent;"
        )


class ScoreRing(QWidget):
    """Circular health-score gauge drawn with QPainter (no extra deps)."""

    def __init__(self, size: int = 132) -> None:
        super().__init__()
        self._score = 0
        self._color = "#38bdf8"
        self._caption = ""
        self.setFixedSize(size, size)

    def set_score(self, score: int, color: str, caption: str = "") -> None:
        self._score = max(0, min(100, int(score)))
        self._color = color
        self._caption = caption
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        colors = current_palette()

        thickness = 11
        rect = self.rect().adjusted(thickness, thickness, -thickness, -thickness)

        track = QPen(QColor(colors["border"]), thickness, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(track)
        painter.drawArc(rect, 0, 360 * 16)

        if self._score > 0:
            arc = QPen(QColor(self._color), thickness, Qt.SolidLine, Qt.RoundCap)
            painter.setPen(arc)
            # Start at 12 o'clock and sweep clockwise.
            painter.drawArc(rect, 90 * 16, -int(360 * 16 * self._score / 100))

        painter.setPen(QColor(colors["text"]))
        font = QFont()
        font.setPointSize(24)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(self.rect().adjusted(0, -8, 0, -8), Qt.AlignCenter, str(self._score))

        painter.setPen(QColor(colors["text_muted"]))
        small = QFont()
        small.setPointSize(9)
        painter.setFont(small)
        painter.drawText(
            self.rect().adjusted(0, 44, 0, 0), Qt.AlignHCenter | Qt.AlignTop, self._caption
        )
        painter.end()


class BarChart(QWidget):
    """Compact weekly bar chart - values are 0-100."""

    def __init__(self, height: int = 150) -> None:
        super().__init__()
        self._bars: List[tuple] = []
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_data(self, bars: List[tuple]) -> None:
        """``bars`` is a list of ``(label, value, color)``."""
        self._bars = bars
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if not self._bars:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        colors = current_palette()

        label_height = 22
        top_padding = 18
        width = self.width()
        height = self.height() - label_height
        slot = width / len(self._bars)
        bar_width = min(46.0, slot * 0.55)

        font = QFont()
        font.setPointSize(8)
        painter.setFont(font)

        for index, (label, value, color) in enumerate(self._bars):
            value = max(0, min(100, value))
            bar_height = (height - top_padding) * value / 100.0
            x = index * slot + (slot - bar_width) / 2
            y = height - bar_height

            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(colors["surface_alt"]))
            painter.drawRoundedRect(int(x), top_padding, int(bar_width),
                                    int(height - top_padding), 5, 5)

            if value > 0:
                painter.setBrush(QColor(color))
                painter.drawRoundedRect(int(x), int(y), int(bar_width), int(bar_height), 5, 5)

            painter.setPen(QColor(colors["text_muted"]))
            painter.drawText(
                int(index * slot), height + 4, int(slot), label_height,
                Qt.AlignCenter, label,
            )
            painter.setPen(QColor(colors["text_faint"]))
            painter.drawText(int(index * slot), 0, int(slot), top_padding,
                             Qt.AlignCenter, str(value))
        painter.end()


def add_shadow(widget: QWidget, blur: int = 32, alpha: int = 90, y_offset: int = 6) -> None:
    """Soft drop shadow used on floating cards."""
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, y_offset)
    effect.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(effect)


def divider() -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    line.setFrameShape(QFrame.HLine)
    line.setFixedHeight(1)
    return line


def button(text: str, on_click: Optional[Callable] = None, primary: bool = False,
           object_name: Optional[str] = None) -> QPushButton:
    widget = QPushButton(text)
    widget.setObjectName(object_name or ("Primary" if primary else ""))
    widget.setCursor(Qt.PointingHandCursor)
    if on_click is not None:
        widget.clicked.connect(on_click)
    return widget


def body_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Body")
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label
