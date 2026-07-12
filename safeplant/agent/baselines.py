"""Fixed non-LLM Week-6 proposers."""
from __future__ import annotations

from .propose import Proposal
from .types import AgentScenario

RULE_TABLE = {
    "F1": "A1b",
    "F2": "A2b",
    "F3": "A3",
    "F4": "A3",
    "F5": "A4",
    "nominal": "A0",
}


def propose_baseline(name: str, scenario: AgentScenario) -> Proposal:
    if name == "B0_continue":
        return Proposal("A0", "Fixed baseline: always continue.", 1.0)
    if name == "B1_max_cool":
        return Proposal("A3", "Fixed baseline: always apply maximum cooling.", 1.0)
    if name == "B2_rule_table":
        action = RULE_TABLE[scenario.rf_top1]
        return Proposal(action, f"Fixed table for RF diagnosis {scenario.rf_top1}.",
                        scenario.rf_confidence)
    raise ValueError(f"unknown baseline {name!r}")
