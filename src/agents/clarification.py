"""Clarification agent — detect ambiguity and ask the user back.

Returns a follow-up question when the request is missing something material
(time period, which hotel, which metric); otherwise passes through.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from src import config

LLMFn = Callable[[str, str], dict]

_SYSTEM = """You triage questions for a hotel analytics assistant before SQL is written.
Decide if the question can be answered unambiguously from a bookings table covering
City and Resort hotels, arrivals Jul 2015–Aug 2017 (revenue, ADR, occupancy,
cancellations, by month/year/country/segment/channel/room type).

Respond with ONLY JSON:
{"needs_clarification": <bool>, "question": "<one follow-up question, or empty>"}

Ask for clarification ONLY when truly necessary (e.g. "show me the numbers" with no
metric, or a relative period that's genuinely unclear). If the question is reasonably
answerable with sensible defaults, set needs_clarification=false. Be conservative —
prefer answering over interrogating."""


@dataclass
class Clarification:
    needs: bool
    question: str = ""


def _llm() -> LLMFn:
    from src.llm import classify_json

    return lambda system, user: classify_json(system, user, model=config.GUARD_MODEL)


def assess(question: str, *, llm: LLMFn | None = None) -> Clarification:
    llm = llm or _llm()
    try:
        verdict = llm(_SYSTEM, question)
    except Exception:
        return Clarification(needs=False)  # fail-open: let the SQL agent try
    return Clarification(
        needs=bool(verdict.get("needs_clarification", False)),
        question=str(verdict.get("question", "")).strip(),
    )
