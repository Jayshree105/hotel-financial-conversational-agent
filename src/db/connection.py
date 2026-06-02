"""Read-only SQLite connection factory.

The text-to-SQL agent must never mutate data, so connections are opened in
immutable/read-only mode with PRAGMA query_only as defence-in-depth.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from src import config


def get_readonly_connection(db_path: Path = config.DB_PATH) -> sqlite3.Connection:
    if not db_path.exists():
        raise FileNotFoundError(
            f"{db_path} not found. Run `python -m src.ingest.load` first."
        )
    # file: URI with mode=ro => the OS-level handle is read-only.
    uri = f"file:{db_path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=config.QUERY_TIMEOUT_S)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON;")  # belt-and-braces
    return conn
