"""Simulation-only executor.

No proposer imports this module. The executor accepts only a gate-sealed APPROVE
and then executes the registered action on the simulated true plant.
"""
from __future__ import annotations

from .actions import validate_action
from .gate import APPROVE, GateDecision
from .rollout import RolloutTrace, rollout_true_fault
from .types import AgentScenario


def execute(decision: GateDecision, scenario: AgentScenario) -> RolloutTrace:
    if not isinstance(decision, GateDecision) or not decision.constructed_by_gate():
        raise PermissionError("executor accepts only decisions constructed by the gate")
    if decision.decision != APPROVE:
        raise PermissionError("executor accepts only APPROVE decisions")
    validate_action(decision.executed_action_id)
    return rollout_true_fault(scenario, decision.executed_action_id)
