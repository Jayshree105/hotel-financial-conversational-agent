"""SQL safety guard for the text-to-SQL agent.

Static validation (no LLM): the generated SQL must be a single read-only SELECT
over allowlisted tables, with a bounded LIMIT. This is the last line of defence
*before* execution, complementing the OS-level read-only connection.
"""
from __future__ import annotations

import re

from src import config
from src.guardrails.base import GuardResult

# Statements/keywords that must never appear (write/DDL/side-effects).
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|truncate|attach|detach|"
    r"reindex|vacuum|pragma|grant|revoke)\b",
    re.IGNORECASE,
)
# Tables/views referenced after FROM or JOIN.
_TABLE_REF = re.compile(r"\b(?:from|join)\s+([a-zA-Z_][\w]*)", re.IGNORECASE)
# Names defined by a WITH clause (CTEs) — legitimate references, not base tables.
_CTE_DEF = re.compile(r"(?:\bwith|,)\s+([a-zA-Z_]\w*)\s+as\s*\(", re.IGNORECASE)
_LIMIT_RE = re.compile(r"\blimit\s+(\d+)", re.IGNORECASE)


def _strip_comments(sql: str) -> str:
    sql = re.sub(r"--[^\n]*", " ", sql)        # line comments
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)  # block comments
    return sql


def validate_sql(sql: str) -> GuardResult:
    """Validate and (if needed) inject a LIMIT. Returns sanitized SQL in payload."""
    cleaned = _strip_comments(sql).strip().rstrip(";").strip()
    if not cleaned:
        return GuardResult.block("unsafe_sql", "Empty query.")

    # Single statement only — no stacked queries.
    if ";" in cleaned:
        return GuardResult.block("unsafe_sql", "Multiple SQL statements are not allowed.")

    lowered = cleaned.lower()
    if not (lowered.startswith("select") or lowered.startswith("with")):
        return GuardResult.block("unsafe_sql", "Only SELECT queries are permitted.")

    if _FORBIDDEN.search(cleaned):
        return GuardResult.block("unsafe_sql", "Query contains a forbidden keyword.")

    # Every referenced table must be on the allowlist (CTE names are allowed).
    referenced = {t.lower() for t in _TABLE_REF.findall(cleaned)}
    cte_names = {c.lower() for c in _CTE_DEF.findall(cleaned)}
    allowed = {t.lower() for t in config.ALLOWED_TABLES} | cte_names
    illegal = referenced - allowed
    if illegal:
        return GuardResult.block(
            "unsafe_sql", f"Query references non-allowed table(s): {', '.join(sorted(illegal))}."
        )

    # Enforce a bounded LIMIT.
    m = _LIMIT_RE.search(cleaned)
    if m:
        if int(m.group(1)) > config.MAX_ROWS:
            cleaned = _LIMIT_RE.sub(f"LIMIT {config.MAX_ROWS}", cleaned, count=1)
    else:
        cleaned = f"{cleaned} LIMIT {config.MAX_ROWS}"

    return GuardResult.ok(payload=cleaned)
