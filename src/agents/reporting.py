"""Reporting agent.

Turns a query result into a structured Report (KPIs + narrative + chart) and
writes it to a Word (.docx) document. The narrative comes from the LLM; the KPI
figures and chart are computed deterministically from the data so the numbers in
the document are never hallucinated.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from src import config
from src.db.repository import QueryResult
from src.reporting.report import ChartSpec, KPI, Report
from src.reporting.docx_writer import write_docx

LLMFn = Callable[[str, str], str]

_NARRATIVE_SYSTEM = """You are a hotel revenue analyst. Given a user's question and the
exact query results, write a concise, factual narrative (3-6 sentences) explaining what
the numbers show. Reference ONLY values present in the data — never invent figures.
Mention notable comparisons, trends, or outliers. Plain professional prose, no markdown."""


def _fmt_money(v: float) -> str:
    return f"{config.CURRENCY} {v:,.2f}"


def _is_money_col(name: str) -> bool:
    n = name.lower()
    return any(k in n for k in ("revenue", "value", "adr", "rate", "nbv", "gbv"))


def _derive_kpis(result: QueryResult) -> list[KPI]:
    """Headline KPIs from numeric columns of the result (deterministic)."""
    if not result.rows:
        return []
    kpis: list[KPI] = []
    numeric_cols = [
        c for c in result.columns
        if all(isinstance(r.get(c), (int, float)) for r in result.rows if r.get(c) is not None)
    ]
    single_row = len(result.rows) == 1
    for c in numeric_cols[:4]:
        vals = [r[c] for r in result.rows if isinstance(r.get(c), (int, float))]
        if not vals:
            continue
        if single_row:
            v = vals[0]
            kpis.append(KPI(c, _fmt_money(v) if _is_money_col(c) else f"{v:,.2f}"))
        else:
            total = sum(vals)
            label = f"Total {c}" if _is_money_col(c) else f"{c} (sum)"
            kpis.append(KPI(label, _fmt_money(total) if _is_money_col(c) else f"{total:,.2f}",
                            detail=f"across {len(vals)} rows"))
    return kpis


def compute_revpar(net_revenue: float, hotel: str, room_nights_available: int) -> float | None:
    """RevPAR = net revenue / available room-nights. Uses configured inventory."""
    if room_nights_available <= 0:
        return None
    return round(net_revenue / room_nights_available, 2)


def _infer_chart(question: str, result: QueryResult) -> ChartSpec | None:
    """Build a chart when the result is one label column + one numeric column."""
    if not result.rows or len(result.columns) < 2 or len(result.rows) < 2:
        return None
    label_col = result.columns[0]
    numeric = next(
        (c for c in result.columns[1:]
         if all(isinstance(r.get(c), (int, float)) for r in result.rows if r.get(c) is not None)),
        None,
    )
    if numeric is None:
        return None
    cats = [str(r.get(label_col, "")) for r in result.rows[:25]]
    vals = [float(r.get(numeric) or 0) for r in result.rows[:25]]
    kind = "line" if "date" in label_col.lower() or "year" in label_col.lower() else "bar"
    return ChartSpec(
        title=f"{numeric} by {label_col}", x_label=label_col, y_label=numeric,
        categories=cats, values=vals, kind=kind,
    )


def _narrative(question: str, result: QueryResult, llm: LLMFn) -> str:
    payload = json.dumps({"columns": result.columns, "rows": result.rows[:50]}, default=str)
    return llm(_NARRATIVE_SYSTEM, f"Question: {question}\n\nResults (JSON):\n{payload}")


def _llm() -> LLMFn:
    from src.llm import complete

    return lambda system, user: complete(system, user, model=config.AGENT_MODEL)


def build_report(
    question: str,
    result: QueryResult,
    *,
    generated_at: str,
    sql: str = "",
    llm: LLMFn | None = None,
    title: str | None = None,
) -> Report:
    llm = llm or _llm()
    narrative = _narrative(question, result, llm) if result.rows else "The query returned no rows."
    return Report(
        title=title or "Hotel Financial Report",
        question=question,
        narrative=narrative,
        generated_at=generated_at,
        kpis=_derive_kpis(result),
        table_columns=result.columns,
        table_rows=result.rows,
        chart=_infer_chart(question, result),
        sql=sql,
    )


def generate_document(report: Report, out_dir: Path | None = None) -> Path:
    """Write the report to .docx and return the path."""
    return write_docx(report, out_dir)
