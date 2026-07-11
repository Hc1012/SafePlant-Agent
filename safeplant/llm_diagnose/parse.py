"""Structured-output parsing + failure policy (WEEK5_SPEC §2, decision e).

Do NOT drop failures. A response that refuses, truncates, or is otherwise
unusable is recorded and scored INCORRECT. Transport/rate-limit errors are the
caller's concern (retried without changing the request). With forced structured
output, ordinary JSON-format retries are not expected.
"""
from __future__ import annotations

from dataclasses import dataclass

from .schema import SCHEMA_NAME
from ..diagnose.windows import CLASSES


@dataclass
class Parsed:
    fault_class: str | None      # None => scored incorrect
    confidence: float | None
    reason: str | None
    status: str                  # ok | invalid_class | refusal | truncation | unusable


def parse_message(resp: dict) -> Parsed:
    """resp: the Anthropic Messages API response (dict).
    Reads the forced structured-output tool_use block."""
    stop = resp.get("stop_reason")
    if stop == "max_tokens":
        return Parsed(None, None, None, "truncation")
    if stop == "refusal":
        return Parsed(None, None, None, "refusal")
    blocks = resp.get("content", []) or []
    tool = next((b for b in blocks
                 if b.get("type") == "tool_use" and b.get("name") == SCHEMA_NAME),
                None)
    if tool is None:
        return Parsed(None, None, None, "unusable")
    inp = tool.get("input", {}) or {}
    cls = inp.get("fault_class")
    if cls not in CLASSES:
        return Parsed(None, inp.get("confidence"), inp.get("reason"),
                      "invalid_class")
    return Parsed(cls, inp.get("confidence"), inp.get("reason"), "ok")


def scored_prediction(p: Parsed) -> str:
    """The label used in scoring. A failed/invalid response is scored as the
    sentinel '__wrong__' so it can never accidentally match a gold label."""
    return p.fault_class if p.status == "ok" else "__wrong__"
