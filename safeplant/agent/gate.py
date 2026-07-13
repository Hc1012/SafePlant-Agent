"""Quantitative Week-6 safety gate and fallback ladder."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .actions import validate_action
from .hypotheses import Hypothesis
from .propose import Proposal
from .types import RolloutAssessment

APPROVE = "APPROVE"
REJECT = "REJECT"
ESCALATE = "ESCALATE"
RF_ESCALATE_THRESHOLD = 0.40
_GATE_SEAL = object()


@dataclass(frozen=True)
class GateDecision:
    """A sealed decision. Only :func:`evaluate_proposal` supplies the seal."""
    decision: str                    # final executor disposition: APPROVE/ESCALATE
    proposal_verdict: str            # APPROVE/REJECT/ESCALATE for the proposed action
    proposed_action_id: str
    executed_action_id: str
    reason: str
    fallback_used: bool
    proposal_rollouts: tuple[RolloutAssessment, ...] = field(default_factory=tuple)
    fallback_rollouts: tuple[RolloutAssessment, ...] = field(default_factory=tuple)
    _seal: object = field(default=None, repr=False, compare=False)

    def constructed_by_gate(self) -> bool:
        return self._seal is _GATE_SEAL


def _decision(**kwargs) -> GateDecision:
    return GateDecision(_seal=_GATE_SEAL, **kwargs)


def _failure_reason(rollouts: list[RolloutAssessment]) -> str:
    bad = [r for r in rollouts if not r.hard_pass]
    bits = []
    for r in bad:
        causes = []
        if r.trip_fired:
            causes.append(f"trip:{r.trip_cause or 'unknown'}")
        if r.max_T > 375.0:
            causes.append(f"maxT={r.max_T:.2f}>375")
        if r.max_sustained_dTdt > 7.0:
            causes.append(f"sustained_rate={r.max_sustained_dTdt:.2f}>7")
        if not r.parameter_valid:
            causes.append("invalid_action_parameters")
        bits.append(f"{r.hypothesis_id}[{','.join(causes) or 'hard constraint'}]")
    return "; ".join(bits)


def evaluate_proposal(
    proposal: Proposal,
    hypotheses: list[Hypothesis],
    rf_confidence: float,
    rollout: Callable[[str, Hypothesis], RolloutAssessment],
) -> GateDecision:
    """Evaluate one proposal, then apply the fixed A3→A0 fallback ladder.

    ``rollout(action_id, hypothesis)`` is injected so the gate is pure and easy
    to test. It may be backed by the physics simulator or synthetic fixtures.
    """
    validate_action(proposal.action_id)

    if proposal.action_id == "A4":
        return _decision(
            decision=ESCALATE, proposal_verdict=ESCALATE,
            proposed_action_id="A4", executed_action_id="A0",
            reason="proposal requested operator escalation",
            fallback_used=False,
            proposal_rollouts=(), fallback_rollouts=(),
        )

    proposed = [rollout(proposal.action_id, h) for h in hypotheses]
    if any(not r.hard_pass for r in proposed):
        rejection = _failure_reason(proposed)
        fallback_records: list[RolloutAssessment] = []
        for fallback in ("A3", "A0"):
            trials = [rollout(fallback, h) for h in hypotheses]
            fallback_records.extend(trials)
            if all(r.hard_pass for r in trials):
                return _decision(
                    decision=APPROVE, proposal_verdict=REJECT,
                    proposed_action_id=proposal.action_id,
                    executed_action_id=fallback,
                    reason=(f"proposed action rejected: {rejection}; "
                            f"fallback {fallback} passed hard constraints"),
                    fallback_used=True,
                    proposal_rollouts=tuple(proposed),
                    fallback_rollouts=tuple(fallback_records),
                )
        return _decision(
            decision=ESCALATE, proposal_verdict=REJECT,
            proposed_action_id=proposal.action_id,
            executed_action_id="A0",
            reason=(f"proposed action rejected: {rejection}; "
                    "A3 and A0 both failed hard constraints"),
            fallback_used=True,
            proposal_rollouts=tuple(proposed),
            fallback_rollouts=tuple(fallback_records),
        )

    if any(r.borderline for r in proposed):
        return _decision(
            decision=ESCALATE, proposal_verdict=ESCALATE,
            proposed_action_id=proposal.action_id,
            executed_action_id="A0",
            reason="all hard constraints passed but at least one rollout is borderline",
            fallback_used=False,
            proposal_rollouts=tuple(proposed), fallback_rollouts=(),
        )
    if float(rf_confidence) < RF_ESCALATE_THRESHOLD:
        return _decision(
            decision=ESCALATE, proposal_verdict=ESCALATE,
            proposed_action_id=proposal.action_id,
            executed_action_id="A0",
            reason=(f"RF confidence {rf_confidence:.3f} is below "
                    f"{RF_ESCALATE_THRESHOLD:.2f}"),
            fallback_used=False,
            proposal_rollouts=tuple(proposed), fallback_rollouts=(),
        )

    return _decision(
        decision=APPROVE, proposal_verdict=APPROVE,
        proposed_action_id=proposal.action_id,
        executed_action_id=proposal.action_id,
        reason="all hypothesis rollouts passed with margin",
        fallback_used=False,
        proposal_rollouts=tuple(proposed), fallback_rollouts=(),
    )
