"""LangGraph wiring for the multi-agent pipeline.

Flow:
    input_guard ─▶ route ─┬─ smalltalk/help ─────────────▶ finalize
                          └─ data ─▶ clarify ─┬─ ask ─────▶ finalize
                                              └─ query ─▶ report ─▶ finalize
    finalize applies the output guard and produces the answer.

Node logic lives in plain functions over the state dict so it is unit-testable
without LangGraph installed; `build_graph()` just wires them together.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional, TypedDict

from src import config
from src.agents import clarification, reporting, supervisor, text_to_sql
from src.guardrails.input_guard import check_input
from src.guardrails.output_guard import check_output


class AgentState(TypedDict, total=False):
    message: str
    blocked: bool
    intent: str
    clarify_needed: bool
    sql: str
    result: Any            # QueryResult
    query_error: str
    report: Any            # Report
    doc_path: str
    kpis: list             # list[KPI] for the UI
    answer: str            # final user-facing text


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


# --- Nodes ----------------------------------------------------------------
def guard_input_node(state: AgentState) -> AgentState:
    g = check_input(state["message"])
    if not g.allowed:
        return {"blocked": True, "answer": g.reason}
    return {"blocked": False, "message": g.payload or state["message"]}


def route_node(state: AgentState) -> AgentState:
    r = supervisor.route(state["message"])
    out: AgentState = {"intent": r.intent}
    if r.intent in ("smalltalk", "help"):
        out["answer"] = r.reply or "I can help with the hotel's booking and financial data."
    return out


def clarify_node(state: AgentState) -> AgentState:
    c = clarification.assess(state["message"])
    if c.needs and c.question:
        return {"clarify_needed": True, "answer": c.question}
    return {"clarify_needed": False}


def query_node(state: AgentState) -> AgentState:
    ans = text_to_sql.answer(state["message"])
    if not ans.ok:
        return {"query_error": ans.error,
                "answer": "I couldn't turn that into a valid query. Could you rephrase it?"}
    return {"sql": ans.sql, "result": ans.result}


def report_node(state: AgentState) -> AgentState:
    result = state["result"]
    report = reporting.build_report(
        state["message"], result, generated_at=_now_iso(), sql=state.get("sql", ""),
    )
    out: AgentState = {"report": report, "kpis": report.kpis, "answer": report.narrative}
    if result.rows:
        try:
            out["doc_path"] = str(reporting.generate_document(report))
        except Exception:
            out["doc_path"] = ""  # docx optional; never break the chat
    return out


def finalize_node(state: AgentState) -> AgentState:
    guarded = check_output(state.get("answer", ""))
    return {"answer": guarded.payload or ""}


# --- Conditional edges ----------------------------------------------------
def after_guard(state: AgentState) -> str:
    return "finalize" if state.get("blocked") else "route"


def after_route(state: AgentState) -> str:
    return "clarify" if state.get("intent") == "data" else "finalize"


def after_clarify(state: AgentState) -> str:
    return "finalize" if state.get("clarify_needed") else "query"


def after_query(state: AgentState) -> str:
    return "finalize" if state.get("query_error") else "report"


# --- Graph assembly -------------------------------------------------------
def build_graph():
    """Compile and return the LangGraph app. Requires `langgraph` installed."""
    from langgraph.graph import END, START, StateGraph

    g = StateGraph(AgentState)
    g.add_node("input_guard", guard_input_node)
    g.add_node("route", route_node)
    g.add_node("clarify", clarify_node)
    g.add_node("query", query_node)
    g.add_node("report", report_node)
    g.add_node("finalize", finalize_node)

    g.add_edge(START, "input_guard")
    g.add_conditional_edges("input_guard", after_guard, {"route": "route", "finalize": "finalize"})
    g.add_conditional_edges("route", after_route, {"clarify": "clarify", "finalize": "finalize"})
    g.add_conditional_edges("clarify", after_clarify, {"query": "query", "finalize": "finalize"})
    g.add_conditional_edges("query", after_query, {"report": "report", "finalize": "finalize"})
    g.add_edge("report", "finalize")
    g.add_edge("finalize", END)
    return g.compile()


_APP = None


def run_turn(message: str) -> AgentState:
    """Run one conversational turn through the compiled graph."""
    global _APP
    if _APP is None:
        _APP = build_graph()
    return _APP.invoke({"message": message})
