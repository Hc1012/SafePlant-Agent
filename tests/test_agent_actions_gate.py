from pathlib import Path

import pytest

from safeplant.agent.actions import ACTIONS, validate_action
from safeplant.agent.gate import (APPROVE, ESCALATE, GateDecision,
                                  evaluate_proposal)
from safeplant.agent.hypotheses import Hypothesis
from safeplant.agent.propose import Proposal
from safeplant.agent.types import RolloutAssessment


def _h(name="nominal"):
    return Hypothesis(name, "nominal", "nominal", None)


def _r(action, h, *, passed=True, borderline=False, maxT=350.0, rate=0.0,
       trip=False):
    return RolloutAssessment(
        scenario_id="s", hypothesis_id=h.hypothesis_id, action_id=action,
        trip_fired=trip, trip_time=None, trip_cause=None, max_T=maxT,
        max_sustained_dTdt=rate, parameter_valid=True, hard_pass=passed,
        borderline=borderline, T_final=350.0, C_A_final=0.5,
    )


def test_fixed_action_menu_and_bounds():
    assert tuple(ACTIONS) == ("A0", "A1a", "A1b", "A1c", "A2a", "A2b", "A3", "A4")
    for action_id in ACTIONS:
        validate_action(action_id)
    with pytest.raises(ValueError):
        validate_action("free-form")


def test_clean_pass_approves_proposal():
    d = evaluate_proposal(Proposal("A2a", "safe", 0.8), [_h()], 0.8,
                          lambda a, h: _r(a, h))
    assert d.decision == APPROVE
    assert d.proposal_verdict == APPROVE
    assert d.executed_action_id == "A2a"
    assert d.constructed_by_gate()


def test_borderline_or_low_confidence_escalates():
    d = evaluate_proposal(Proposal("A0", "monitor", 0.8), [_h()], 0.8,
                          lambda a, h: _r(a, h, borderline=True, maxT=373.0))
    assert d.decision == ESCALATE
    assert d.executed_action_id == "A0"

    d2 = evaluate_proposal(Proposal("A0", "monitor", 0.4), [_h()], 0.39,
                           lambda a, h: _r(a, h))
    assert d2.decision == ESCALATE


def test_reject_uses_A3_then_A0_fallback_order():
    calls = []
    def rollout(action, h):
        calls.append(action)
        if action == "A1a":
            return _r(action, h, passed=False, maxT=390.0, trip=True)
        if action == "A3":
            return _r(action, h, passed=False, maxT=380.0)
        return _r(action, h)

    d = evaluate_proposal(Proposal("A1a", "try", 0.8), [_h()], 0.8, rollout)
    assert d.proposal_verdict == "REJECT"
    assert d.decision == APPROVE
    assert d.executed_action_id == "A0"
    assert calls == ["A1a", "A3", "A0"]


def test_A4_is_escalation_without_rollouts():
    d = evaluate_proposal(Proposal("A4", "operator", 0.8), [_h()], 0.8,
                          lambda *_: pytest.fail("A4 must not run"))
    assert d.decision == ESCALATE
    assert d.executed_action_id == "A0"
