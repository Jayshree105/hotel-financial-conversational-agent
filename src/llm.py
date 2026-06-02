"""Thin Anthropic Claude wrapper.

Lazily imports `anthropic` so the data/SQL layers work without it installed.
Provides plain-text completion and a JSON-classifier helper used by guardrails.
"""
from __future__ import annotations

import json
from functools import lru_cache

from src import config


@lru_cache(maxsize=1)
def _client():
    try:
        from anthropic import Anthropic
    except ImportError as e:
        raise RuntimeError(
            "The `anthropic` package is not installed. Run `pip install -r requirements.txt`."
        ) from e
    if not config.ANTHROPIC_API_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY is not set (see .env.example).")
    return Anthropic(api_key=config.ANTHROPIC_API_KEY)


def complete(
    system: str,
    user: str,
    *,
    model: str | None = None,
    max_tokens: int = 1024,
    temperature: float = 0.0,
) -> str:
    """Return the text of a single Claude completion."""
    resp = _client().messages.create(
        model=model or config.AGENT_MODEL,
        max_tokens=max_tokens,
        temperature=temperature,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return "".join(block.text for block in resp.content if block.type == "text").strip()


def classify_json(system: str, user: str, *, model: str | None = None) -> dict:
    """Ask the model for a JSON object and parse it. Tolerates code fences."""
    raw = complete(system, user, model=model, max_tokens=512, temperature=0.0)
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("```", 2)[1]
        text = text[4:] if text.lower().startswith("json") else text
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end != -1:
            return json.loads(text[start : end + 1])
        raise
