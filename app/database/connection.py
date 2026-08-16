"""Database connection management.

Design notes
------------
* One shared connection guarded by a re-entrant lock.  The guardian only ever
  performs small writes from two threads (Qt UI + APScheduler), so a lock is
  cheaper and simpler than a pool.
* WAL journaling keeps readers from blocking the scheduler.
* Optional transparent encryption via SQLCipher (``sqlcipher3`` /
  ``pysqlcipher3``).  The 256-bit key is generated once and stored on disk
  wrapped with Windows DPAPI, so only the current Windows account can unwrap
  it.  If SQLCipher is not installed the database is plain SQLite and the
  application logs a clear warning - health data never leaves the machine
  either way.
"""

from __future__ import annotations

import os
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

from app.database.schema import MIGRATIONS, SCHEMA_SQL, SCHEMA_VERSION
from app.utils.logging_setup import get_logger
from app.utils.paths import data_dir, database_path
from app.utils.win_integration import dpapi_available, dpapi_protect, dpapi_unprotect

log = get_logger("db")

KEY_FILENAME = "db.key"


def _load_sqlcipher():
    """Return a SQLCipher DB-API module, or None when unavailable."""
    for module_name in ("sqlcipher3.dbapi2", "pysqlcipher3.dbapi2"):
        try:
            module = __import__(module_name, fromlist=["connect"])
            return module
        except ImportError:
            continue
    return None


def _read_or_create_key() -> str:
    """Return the hex encryption key, creating and protecting it on first run."""
    key_file = data_dir() / KEY_FILENAME
    if key_file.exists():
        raw = key_file.read_bytes()
        if raw.startswith(b"DPAPI:"):
            unwrapped = dpapi_unprotect(raw[len(b"DPAPI:") :])
            if unwrapped is None:
                raise RuntimeError(
                    "The database key could not be unwrapped. It belongs to a "
                    "different Windows account or the profile was rebuilt."
                )
            return unwrapped.decode("ascii")
        return raw.decode("ascii").strip()

    key = secrets.token_hex(32)
    wrapped = dpapi_protect(key.encode("ascii"), "DeveloperHealthGuardian DB key")
    if wrapped is not None:
        key_file.write_bytes(b"DPAPI:" + wrapped)
    else:
        key_file.write_bytes(key.encode("ascii"))
        log.warning("DPAPI unavailable - the database key is stored unwrapped")
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return key


class Database:
    """Thin, thread-safe wrapper around a SQLite/SQLCipher connection."""

    def __init__(self, path: Optional[Path] = None, encrypt: bool = True) -> None:
        self.path = Path(path) if path else database_path()
        self.encrypt_requested = encrypt
        self.encrypted = False
        self._lock = threading.RLock()
        self._conn: Optional[sqlite3.Connection] = None

    # -- lifecycle ----------------------------------------------------------
    def connect(self) -> "Database":
        if self._conn is not None:
            return self

        self.path.parent.mkdir(parents=True, exist_ok=True)
        driver = _load_sqlcipher() if self.encrypt_requested else None

        if driver is not None:
            try:
                conn = driver.connect(str(self.path), check_same_thread=False)
                conn.execute(f"PRAGMA key = \"x'{_read_or_create_key()}'\"")
                conn.execute("PRAGMA cipher_memory_security = ON")
                conn.execute("SELECT count(*) FROM sqlite_master")  # validates the key
                self.encrypted = True
                log.info("Opened encrypted database at %s", self.path)
            except Exception:
                log.exception("SQLCipher open failed - falling back to plain SQLite")
                driver = None

        if driver is None:
            conn = sqlite3.connect(str(self.path), check_same_thread=False)
            if self.encrypt_requested and not dpapi_available():
                log.info("Database encryption unavailable on this platform")
            elif self.encrypt_requested:
                log.warning(
                    "SQLCipher is not installed - the database is unencrypted. "
                    "Install 'sqlcipher3-binary' to enable at-rest encryption."
                )

        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        self._conn = conn

        self._apply_schema()
        return self

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.commit()
                    self._conn.close()
                finally:
                    self._conn = None

    @property
    def connection(self) -> sqlite3.Connection:
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        return self._conn

    # -- schema -------------------------------------------------------------
    def _apply_schema(self) -> None:
        with self._lock:
            conn = self.connection
            conn.executescript(SCHEMA_SQL)
            current = conn.execute("PRAGMA user_version").fetchone()[0]
            if current < SCHEMA_VERSION:
                for version in sorted(v for v in MIGRATIONS if current < v <= SCHEMA_VERSION):
                    log.info("Applying migration to schema version %s", version)
                    for statement in MIGRATIONS[version]:
                        conn.execute(statement)
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.commit()

    # -- query helpers ------------------------------------------------------
    @contextmanager
    def cursor(self) -> Iterator[sqlite3.Cursor]:
        """Transactional cursor: commits on success, rolls back on error."""
        with self._lock:
            conn = self.connection
            cur = conn.cursor()
            try:
                yield cur
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                cur.close()

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        """Run a write statement and return ``lastrowid``."""
        with self.cursor() as cur:
            cur.execute(sql, params)
            return cur.lastrowid or 0

    def executemany(self, sql: str, seq: Sequence[Sequence[Any]]) -> None:
        with self.cursor() as cur:
            cur.executemany(sql, seq)

    def query(self, sql: str, params: Sequence[Any] = ()) -> list:
        with self._lock:
            cur = self.connection.execute(sql, params)
            try:
                return cur.fetchall()
            finally:
                cur.close()

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> Optional[sqlite3.Row]:
        with self._lock:
            cur = self.connection.execute(sql, params)
            try:
                return cur.fetchone()
            finally:
                cur.close()

    def scalar(self, sql: str, params: Sequence[Any] = (), default: Any = 0) -> Any:
        row = self.query_one(sql, params)
        if row is None or row[0] is None:
            return default
        return row[0]

    def vacuum(self) -> None:
        with self._lock:
            self.connection.execute("VACUUM")


_DB: Optional[Database] = None
_DB_LOCK = threading.Lock()


def get_database(path: Optional[Path] = None, encrypt: bool = True) -> Database:
    """Return the process-wide database, connecting on first use."""
    global _DB
    with _DB_LOCK:
        if _DB is None:
            _DB = Database(path=path, encrypt=encrypt).connect()
        return _DB


def reset_database_singleton() -> None:
    """Drop the cached connection - used by the test-suite and by re-seeding."""
    global _DB
    with _DB_LOCK:
        if _DB is not None:
            _DB.close()
        _DB = None
