"""Shared guardrail result type."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class GuardResult:
    allowed: bool
    reason: str = ""           # why it was blocked (user-facing-safe)
    category: str = "ok"       # ok | off_topic | injection | toxic | pii | unsafe_sql
    payload: str | None = None  # sanitized/rewritten content (e.g. SQL with LIMIT)

    @classmethod
    def ok(cls, payload: str | None = None) -> "GuardResult":
        return cls(allowed=True, payload=payload)

    @classmethod
    def block(cls, category: str, reason: str) -> "GuardResult":
        return cls(allowed=False, category=category, reason=reason)
