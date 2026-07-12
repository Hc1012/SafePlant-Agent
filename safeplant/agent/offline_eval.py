"""Offline baselines, gate, true-fault execution, and oracle sweep."""
from __future__ import annotations

import json
from pathlib import Path

from .actions import ACTIONS
from .baselines import propose_baseline
from .gate import APPROVE, evaluate_proposal
from .hypotheses import build_hypotheses
from .metrics import aggregate_records, gate_confusion, oracle_choice, utility
from .rollout import rollout_hypothesis, rollout_true_fault
from .scenarios import load_agent_scenarios
from .types import RolloutAssessment

BASELINES = ("B0_continue", "B1_max_cool", "B2_rule_table")


def run_offline(scenarios_path: str | Path, split: str = "all",
                max_scenarios: int | None = None) -> tuple[list[dict], dict]:
    scenarios = load_agent_scenarios(scenarios_path)
    if split != "all":
        scenarios = [s for s in scenarios if s.split == split]
    if max_scenarios is not None:
        scenarios = scenarios[:max_scenarios]

    hyp_cache: dict[tuple[str, str, str], object] = {}
    true_cache: dict[tuple[str, str], object] = {}

    def hyp_trace(s, action_id, h):
        key = (s.run_id, action_id, h.hypothesis_id)
        if key not in hyp_cache:
            hyp_cache[key] = rollout_hypothesis(s, action_id, h)
        return hyp_cache[key]

    def true_trace(s, action_id):
        physical = "A0" if action_id == "A4" else action_id
        key = (s.run_id, physical)
        if key not in true_cache:
            true_cache[key] = rollout_true_fault(s, physical)
        return true_cache[key]

    records = []
    for i, s in enumerate(scenarios, 1):
        hypotheses = build_hypotheses(s.rf_probabilities, s.detector_flags)
        # True no-op and all-action oracle are proposer-independent.
        noop = true_trace(s, "A0")
        action_traces = {aid: true_trace(s, aid) for aid in ACTIONS if aid != "A4"}
        oracle_action, oracle_u = oracle_choice(action_traces)

        for proposer in BASELINES:
            proposal = propose_baseline(proposer, s)

            def gate_rollout(action_id, h) -> RolloutAssessment:
                return hyp_trace(s, action_id, h).assessment

            decision = evaluate_proposal(proposal, hypotheses, s.rf_confidence,
                                         gate_rollout)
            escalated = decision.decision != APPROVE
            final_trace = true_trace(s, decision.executed_action_id)
            proposed_trace = true_trace(s, proposal.action_id)
            final_u = utility(final_trace, escalated=escalated)
            proposed_safe = bool(proposed_trace.assessment.safe_true_outcome)
            final_safe = bool(final_trace.assessment.safe_true_outcome)
            noop_safe = bool(noop.assessment.safe_true_outcome)
            records.append({
                "run_id": s.run_id, "condition": s.condition, "seed": s.seed,
                "split": s.split, "proposer": proposer,
                "proposal": {"action_id": proposal.action_id,
                             "rationale": proposal.rationale,
                             "confidence": proposal.confidence},
                "hypothesis_ids": [h.hypothesis_id for h in hypotheses],
                "gate": {
                    "decision": decision.decision,
                    "proposal_verdict": decision.proposal_verdict,
                    "reason": decision.reason,
                    "fallback_used": decision.fallback_used,
                    "proposal_rollouts": [r.to_dict() for r in decision.proposal_rollouts],
                    "fallback_rollouts": [r.to_dict() for r in decision.fallback_rollouts],
                },
                "executed_action_id": decision.executed_action_id,
                "escalated": escalated,
                "proposed_true_safe": proposed_safe,
                "final_safe": final_safe,
                "no_op_safe": noop_safe,
                "trip_averted": bool((not noop_safe) and final_safe),
                "gate_confusion": gate_confusion(decision.proposal_verdict,
                                                 proposed_safe),
                "final_utility": final_u,
                "oracle_action_id": oracle_action,
                "oracle_utility": oracle_u,
                "regret": max(0.0, oracle_u - final_u),
                "true_outcome": final_trace.assessment.to_dict(),
            })
        print(f"[{i}/{len(scenarios)}] {s.run_id}", flush=True)

    return records, aggregate_records(records)


def save_offline_results(records: list[dict], summary: dict,
                         out_dir: str | Path) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "offline_audit.jsonl").write_text(
        "\n".join(json.dumps(r, sort_keys=True) for r in records) + "\n")
    (out_dir / "offline_summary.json").write_text(json.dumps(summary, indent=2))
