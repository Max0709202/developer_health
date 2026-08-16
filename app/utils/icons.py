"""Application icon generation and loading.

Geometry lives in :mod:`app.utils.icon_render` (pure standard library) so the
icon can always be produced - including from the build script before any
dependency is installed.  When Pillow is available it is used for the
downscaling step, because Lanczos resampling gives visibly cleaner 16px and
24px variants than a box filter.
"""

from __future__ import annotations

from typing import Optional, Sequence

from app.utils.icon_render import (
    MASTER,
    build_icon_set,
    downsample,
    encode_ico,
    encode_png,
    render_master,
)
from app.utils.logging_setup import get_logger
from app.utils.paths import icon_path, icons_dir

log = get_logger("icons")

ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
PNG_SIZES = (16, 32, 64, 256)


def _build_with_pillow(sizes: Sequence[int]):
    """Return ``(ico_bytes, {size: png_bytes})`` using Pillow's resampling."""
    import io

    from PIL import Image

    master = Image.frombytes("RGBA", (MASTER, MASTER), bytes(render_master(MASTER)))
    pngs = {}
    for size in sorted(sizes):
        buffer = io.BytesIO()
        master.resize((size, size), Image.LANCZOS).save(buffer, format="PNG")
        pngs[size] = buffer.getvalue()
    return encode_ico([(size, pngs[size]) for size in sorted(sizes)]), pngs


def generate_icons(force: bool = False) -> Optional[str]:
    """Write ``app.ico`` and the PNG variants.  Returns the .ico path."""
    target = icon_path("app.ico")
    if target.exists() and not force:
        return str(target)

    try:
        try:
            ico, pngs = _build_with_pillow(sorted(set(ICO_SIZES) | set(PNG_SIZES)))
            renderer = "Pillow"
        except ImportError:
            ico, pngs = build_icon_set(sorted(set(ICO_SIZES) | set(PNG_SIZES)))
            renderer = "built-in rasteriser"

        icons_dir().mkdir(parents=True, exist_ok=True)
        target.write_bytes(ico)
        for size in PNG_SIZES:
            (icons_dir() / f"app-{size}.png").write_bytes(pngs[size])
        log.info("Generated application icons with the %s", renderer)
        return str(target)
    except Exception:
        log.exception("Icon generation failed - falling back to a drawn icon")
        return None


def ensure_icons() -> None:
    """Create the icon files if they are missing (a no-op after first run)."""
    generate_icons(force=False)


def load_icon(name: str = "app.ico"):
    """Return a ``QIcon`` for the application."""
    from PySide6.QtGui import QIcon

    for candidate in (icon_path(name), icons_dir() / "app-256.png"):
        if candidate.exists():
            icon = QIcon(str(candidate))
            if not icon.isNull():
                return icon
    return _fallback_icon()


def _fallback_icon():
    """Draw the shield directly with Qt if no icon file could be produced."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF

    pixmap = QPixmap(256, 256)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor(14, 165, 233))
    painter.setPen(Qt.NoPen)
    painter.drawPolygon(QPolygonF([
        QPointF(22, 50), QPointF(128, 22), QPointF(234, 50),
        QPointF(234, 152), QPointF(128, 234), QPointF(22, 152),
    ]))
    pen = painter.pen()
    pen.setColor(QColor(255, 255, 255))
    pen.setWidth(12)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.drawPolyline(QPolygonF([
        QPointF(48, 118), QPointF(96, 118), QPointF(110, 106),
        QPointF(124, 74), QPointF(140, 152), QPointF(154, 118),
        QPointF(170, 108), QPointF(184, 118), QPointF(208, 118),
    ]))
    painter.end()
    return QIcon(pixmap)


if __name__ == "__main__":  # pragma: no cover - manual regeneration
    print(generate_icons(force=True))
