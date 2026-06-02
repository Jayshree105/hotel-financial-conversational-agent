"""Text-to-SQL agent.

NL question -> SQL (grounded in the semantic layer) -> SQL guard -> execute.
One self-repair retry on a guard rejection or an execution error.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from src import config
from src.db.repository import QueryResult, run_query
from src.guardrails.sql_guard import validate_sql
from src.semantic.schema_docs import render_schema_context

LLMFn = Callable[[str, str], str]

_SYSTEM = f"""You are a senior analytics engineer writing SQLite SQL for a hotel's
booking database. Translate the user's question into ONE valid SQLite SELECT query.

{render_schema_context()}

Output rules:
- Return ONLY the SQL. No prose, no markdown fences, no trailing semicolon.
- The `bookings` fact table holds *_id foreign keys — JOIN the dimension tables
  (hotels, countries, room_types, market_segments) to return readable names.
- Use the metric expressions and the JOIN patterns from the examples above.
- Round monetary results to 2 decimals and alias columns with clear names.
"""


@dataclass
class SqlAnswer:
    question: str
    sql: str = ""
    result: QueryResult | None = None
    error: str = ""

    @property
    def ok(self) -> bool:
        return self.result is not None and not self.error


def _clean_sql(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```\w*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    return text.strip().rstrip(";").strip()


def _llm() -> LLMFn:
    from src.llm import complete

    return lambda system, user: complete(system, user, model=config.AGENT_MODEL)


def generate_sql(question: str, *, hint: str = "", llm: LLMFn | None = None) -> str:
    llm = llm or _llm()
    user = question if not hint else f"{question}\n\n[Correction needed] {hint}"
    return _clean_sql(llm(_SYSTEM, user))


def answer(question: str, *, llm: LLMFn | None = None) -> SqlAnswer:
    """Generate, guard, execute — with a single self-repair attempt."""
    llm = llm or _llm()
    hint = ""
    for attempt in range(2):
        sql = generate_sql(question, hint=hint, llm=llm)
        guard = validate_sql(sql)
        if not guard.allowed:
            hint = f"The previous SQL was rejected by the safety check: {guard.reason} " \
                   f"Produce a single read-only SELECT over the `bookings` view."
            continue
        try:
            result = run_query(guard.payload, config.MAX_ROWS)
            return SqlAnswer(question=question, sql=guard.payload, result=result)
        except Exception as e:  # SQL executed but errored (bad column, syntax, …)
            hint = f"The previous SQL failed with: {e}. Fix it. SQL was: {sql}"
    return SqlAnswer(question=question, sql=sql, error=f"Could not produce a valid query. {hint}")
