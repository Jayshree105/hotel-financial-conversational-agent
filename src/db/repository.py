"""Query interface over the bookings DB.

This is the Postgres-swap boundary: agents talk to `run_query`, never to
sqlite3 directly. Swapping the backend later means reimplementing this module.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.db.connection import get_readonly_connection


@dataclass
class QueryResult:
    columns: list[str] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    row_count: int = 0
    truncated: bool = False

    def to_markdown(self, limit: int = 50) -> str:
        if not self.rows:
            return "_(no rows)_"
        head = self.rows[:limit]
        sep = "| " + " | ".join(self.columns) + " |"
        rule = "| " + " | ".join("---" for _ in self.columns) + " |"
        body = "\n".join(
            "| " + " | ".join(str(r.get(c, "")) for c in self.columns) + " |"
            for r in head
        )
        note = f"\n\n_…{self.row_count - limit} more rows_" if self.row_count > limit else ""
        return f"{sep}\n{rule}\n{body}{note}"


def run_query(sql: str, max_rows: int) -> QueryResult:
    """Execute a (pre-validated, read-only) SELECT and return rows.

    `max_rows` bounds memory; if more rows exist the result is marked truncated.
    SQL safety validation lives in src.guardrails.sql_guard and must run before this.
    """
    conn = get_readonly_connection()
    try:
        cur = conn.execute(sql)
        cols = [d[0] for d in cur.description] if cur.description else []
        fetched = cur.fetchmany(max_rows + 1)
        truncated = len(fetched) > max_rows
        rows = [dict(r) for r in fetched[:max_rows]]
        return QueryResult(columns=cols, rows=rows, row_count=len(rows), truncated=truncated)
    finally:
        conn.close()
