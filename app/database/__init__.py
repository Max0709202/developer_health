"""SQLite persistence layer.

All health data stays on the machine; nothing is ever sent off-box.
"""

from app.database.connection import Database, get_database

__all__ = ["Database", "get_database"]
