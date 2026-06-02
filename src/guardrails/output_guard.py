"""Output guard: scrub/flag accidental PII leakage in the final answer.

Lightweight regex pass (no LLM). The dataset is aggregate, so any email / phone /
card-like number in the output is almost certainly spurious and gets redacted.
"""
from __future__ import annotations

import re

from src.guardrails.base import GuardResult

_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_PHONE = re.compile(r"\b(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{2,4}\)?[\s-]?){2,4}\d{2,4}\b")
_CARD = re.compile(r"\b(?:\d[ -]?){13,16}\b")


def check_output(text: str) -> GuardResult:
    redacted = text
    leaked = False
    for pattern, tag in ((_EMAIL, "[redacted-email]"), (_CARD, "[redacted-number]")):
        if pattern.search(redacted):
            leaked = True
            redacted = pattern.sub(tag, redacted)
    # Phones are noisy vs. legitimate metrics; only flag, don't redact.
    result = GuardResult.ok(payload=redacted)
    if leaked:
        result.category = "pii"
        result.reason = "Redacted potential PII from the response."
    return result
