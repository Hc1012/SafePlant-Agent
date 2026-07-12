"""Proposal-only data contract.

Deliberately imports no plant, rollout, gate, or executor module.  An LLM or a
baseline can only create a Proposal; it cannot actuate anything.
"""
from __future__ import annotations

from dataclasses import dataclass

from .actions import validate_action


@dataclass(frozen=True)
class Proposal:
    action_id: str
    rationale: str
    confidence: float

    def __post_init__(self):
        validate_action(self.action_id)
        if not 0.0 <= float(self.confidence) <= 1.0:
            raise ValueError("proposal confidence must lie in [0, 1]")
        if len(self.rationale.split()) > 40:
            raise ValueError("proposal rationale exceeds 40 words")
