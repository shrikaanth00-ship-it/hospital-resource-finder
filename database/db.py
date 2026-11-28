"""SQLite connection management and schema initialization."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from flask import current_app, g


def get_connection(db_path: str | Path) -> sqlite3.Connection:
    """Create a configured SQLite connection with Row factory and foreign keys."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def get_db() -> sqlite3.Connection:
    """Return request-scoped SQLite connection."""
    if "db" not in g:
        g.db = get_connection(current_app.config["DATABASE_PATH"])
    return g.db


def close_db(_exc: Optional[BaseException] = None) -> None:
    """Close request-scoped SQLite connection if open."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_schema(conn: sqlite3.Connection, schema_path: Optional[Path] = None) -> None:
    """Execute schema.sql against the given SQLite connection."""
    if schema_path is None:
        schema_path = Path(__file__).resolve().parent / "schema.sql"
    sql = schema_path.read_text(encoding="utf-8")
    conn.executescript(sql)
    conn.commit()
