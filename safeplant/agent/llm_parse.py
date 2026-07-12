"""Parse forced structured Week-6 action proposals."""
from __future__ import annotations

from dataclasses import dataclass

from .actions import ACTIONS
from .llm_bundle import SCHEMA_NAME


@dataclass
class ParsedProposal:
    action_id: str | None
    confidence: float | None
    rationale: str | None
    status: str


def parse_message(resp: dict) -> ParsedProposal:
    stop = resp.get("stop_reason")
    if stop == "max_tokens":
        return ParsedProposal(None, None, None, "truncation")
    if stop == "refusal":
        return ParsedProposal(None, None, None, "refusal")
    tool = next((b for b in (resp.get("content", []) or [])
                 if b.get("type") == "tool_use" and b.get("name") == SCHEMA_NAME), None)
    if tool is None:
        return ParsedProposal(None, None, None, "unusable")
    inp = tool.get("input", {}) or {}
    aid = inp.get("action_id")
    if aid not in ACTIONS:
        return ParsedProposal(None, inp.get("confidence"), inp.get("rationale"),
                              "invalid_action")
    reason = str(inp.get("rationale", ""))
    if len(reason.split()) > 40:
        return ParsedProposal(None, inp.get("confidence"), reason,
                              "rationale_too_long")
    try:
        confidence = float(inp.get("confidence"))
    except (TypeError, ValueError):
        return ParsedProposal(None, None, reason, "invalid_confidence")
    if not 0 <= confidence <= 1:
        return ParsedProposal(None, confidence, reason, "invalid_confidence")
    return ParsedProposal(aid, confidence, reason, "ok")
