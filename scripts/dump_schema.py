"""Regenerate ``app/database/schema.sql`` from the authoritative Python DDL.

    python -m scripts.dump_schema
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.schema import SCHEMA_SQL, SCHEMA_VERSION  # noqa: E402

TARGET = Path(__file__).resolve().parents[1] / "app" / "database" / "schema.sql"

HEADER = """-- Developer Health Guardian - database schema (version {version})
--
-- GENERATED FILE - do not edit.
-- The authoritative definition lives in app/database/schema.py, which is what
-- the application executes. This copy exists for inspection and tooling only.
-- Regenerate with:  python -m scripts.dump_schema
"""


def main() -> int:
    TARGET.write_text(HEADER.format(version=SCHEMA_VERSION) + SCHEMA_SQL, encoding="utf-8")
    print(f"Wrote {TARGET} ({TARGET.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
