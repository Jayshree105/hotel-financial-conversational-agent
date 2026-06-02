"""Supervisor agent — intent routing + final-answer synthesis.

Routes each (guarded) message to one of: smalltalk/help (answer directly),
data (run the text-to-SQL -> reporting pipeline), or clarify (ask back first).
The LangGraph wiring (src/graph/workflow.py) executes the route.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Literal

from src import config

LLMFn = Callable[[str, str], dict]
Intent = Literal["data", "smalltalk", "help"]

_ROUTER_SYSTEM = """You route messages for a hotel financial analytics assistant.
Classify the user's message into exactly one intent. Respond with ONLY JSON:
{"intent": "<data|smalltalk|help>", "reply": "<text, only for smalltalk/help>"}

- data: a question that needs querying the hotel bookings database (revenue, ADR,
  cancellations, occupancy, trends, comparisons, "generate a report", etc.).
- smalltalk: greetings or thanks. Put a short friendly reply in "reply".
- help: asks what you can do. Put a brief capability summary in "reply"
  (mention revenue/net booking value, ADR, occupancy, cancellations, segments,
  trends, and downloadable Word reports)."""

_SYNTH_SYSTEM = """You are a hotel analytics assistant. Given the user's question and
the query results, write a clear, direct answer in 1-4 sentences. Use only the figures
present. If a report document was generated, mention it can be downloaded. Be concise."""


@dataclass
class Route:
    intent: Intent
    reply: str = ""        # direct reply for smalltalk/help


def _router_llm() -> LLMFn:
    from src.llm import classify_json

    return lambda system, user: classify_json(system, user, model=config.GUARD_MODEL)


def route(message: str, *, llm: LLMFn | None = None) -> Route:
    llm = llm or _router_llm()
    try:
        verdict = llm(_ROUTER_SYSTEM, message)
    except Exception:
        return Route(intent="data")  # fail toward attempting the query
    intent = str(verdict.get("intent", "data")).lower()
    if intent not in ("data", "smalltalk", "help"):
        intent = "data"
    return Route(intent=intent, reply=str(verdict.get("reply", "")).strip())


def synthesize(question: str, result_markdown: str, *, doc_path: str = "",
               llm: Callable[[str, str], str] | None = None) -> str:
    if llm is None:
        from src.llm import complete

        llm = lambda system, user: complete(system, user, model=config.AGENT_MODEL)
    extra = f"\n\nA Word report was saved to: {doc_path}" if doc_path else ""
    return llm(_SYNTH_SYSTEM, f"Question: {question}\n\nResults:\n{result_markdown}{extra}")
