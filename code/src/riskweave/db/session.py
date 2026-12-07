"""SQLAlchemy engine, WAL configuration, in-memory fallback (EC-50), and transaction scope."""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.pool import StaticPool

logger = logging.getLogger(__name__)

_LOCAL = threading.local()


def _configure_sqlite_pragmas(dbapi_conn, _connection_record) -> None:
    cursor = dbapi_conn.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
    except Exception:  # noqa: BLE001
        pass
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def get_engine(db_path: str | Path) -> Engine:
    """Create a SQLite SQLAlchemy engine with WAL mode, falling back to :memory: if unwritable (EC-50)."""
    db_str = str(db_path)
    if db_str == ":memory:":
        eng = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        event.listen(eng, "connect", _configure_sqlite_pragmas)
        return eng

    target = Path(db_str)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        eng = create_engine(
            f"sqlite:///{target}",
            connect_args={"check_same_thread": False, "timeout": 30.0},
        )
        event.listen(eng, "connect", _configure_sqlite_pragmas)
        with eng.begin() as conn:
            conn.execute(text("SELECT 1"))
        return eng
    except Exception as exc:  # noqa: BLE001
        logger.warning("DB path %s is not writable (%s); falling back to in-memory SQLite", db_str, exc)
        eng = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        event.listen(eng, "connect", _configure_sqlite_pragmas)
        return eng


def _get_tx_map() -> dict[int, Connection]:
    tx_map = getattr(_LOCAL, "tx_map", None)
    if tx_map is None:
        tx_map = {}
        _LOCAL.tx_map = tx_map
    return tx_map


@contextmanager
def transaction(engine: Engine) -> Iterator[Connection]:
    """Run operations in a single shared SQLite transaction on the current thread."""
    tx_map = _get_tx_map()
    key = id(engine)
    existing = tx_map.get(key)
    if existing is not None:
        yield existing
        return
    with engine.begin() as conn:
        tx_map[key] = conn
        try:
            yield conn
        finally:
            tx_map.pop(key, None)


@contextmanager
def get_connection(engine: Engine, *, write: bool = False) -> Iterator[Connection]:
    """Yield the active transaction connection if inside transaction(), else open a scoped one."""
    tx_map = _get_tx_map()
    existing = tx_map.get(id(engine))
    if existing is not None:
        yield existing
        return
    if write:
        with engine.begin() as conn:
            yield conn
    else:
        with engine.connect() as conn:
            yield conn
