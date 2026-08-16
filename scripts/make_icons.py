"""Regenerate the application icons.

    python -m scripts.make_icons

Writes ``resources/icons/app.ico`` plus PNG variants.  Run this after changing
the artwork geometry in :mod:`app.utils.icon_render`.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.utils.icons import generate_icons  # noqa: E402
from app.utils.logging_setup import setup_logging  # noqa: E402
from app.utils.paths import icons_dir  # noqa: E402


def main() -> int:
    setup_logging()
    path = generate_icons(force=True)
    if path is None:
        print("Icon generation failed - see the log.")
        return 1
    print(f"Wrote icons to {icons_dir()}:")
    for file in sorted(icons_dir().iterdir()):
        print(f"  {file.name:<16} {file.stat().st_size:>7} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
