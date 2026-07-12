"""Evaluate the frozen Week-6 LLM proposer through the same gate as baselines."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .actions import ACTIONS
from .gate import APPROVE, evaluate_proposal
from .hypotheses import build_hypotheses
from .llm_proposer import propose_cached
from .metrics import aggregate_records, gate_confusion, oracle_choice, utility
from .rollout import rollout_hypothesis, rollout_true_fault
from .scenarios import load_agent_scenarios
from .types import RolloutAssessment


def _record(s, proposer_name, proposal, decision, true_trace, noop, oracle_action,
            oracle_u):
    escalated = decision.decision != APPROVE
    final = true_trace(s, decision.executed_action_id)
    proposed = true_trace(s, proposal.action_id)
    final_u = utility(final, escalated=escalated)
    proposed_safe = bool(proposed.assessment.safe_true_outcome)
    final_safe = bool(final.assessment.safe_true_outcome)
    noop_safe = bool(noop.assessment.safe_true_outcome)
    return {
        "run_id": s.run_id, "condition": s.condition, "seed": s.seed,
        "split": s.split, "proposer": proposer_name,
        "proposal": {"action_id": proposal.action_id,
                     "rationale": proposal.rationale,
                     "confidence": proposal.confidence},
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
        "gate_confusion": gate_confusion(decision.proposal_verdict, proposed_safe),
        "final_utility": final_u,
        "oracle_action_id": oracle_action,
        "oracle_utility": oracle_u,
        "regret": max(0.0, oracle_u - final_u),
        "true_outcome": final.assessment.to_dict(),
    }


def _usage_for(cache_path: Path, bundle_hash: str, split: str) -> tuple[dict, int]:
    totals = {"input_tokens": 0, "cache_creation_input_tokens": 0,
              "cache_read_input_tokens": 0, "output_tokens": 0}
    failures = 0
    if not cache_path.exists():
        return totals, failures
    for line in cache_path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("bundle_hash") != bundle_hash or r.get("split") != split:
            continue
        for k in totals:
            totals[k] += int(r.get("usage", {}).get(k, 0))
        if r.get("parsed", {}).get("status") != "ok":
            failures += 1
    return totals, failures


def evaluate_llm(scenarios_path: str | Path, bundle, cache_path: str | Path,
                 split: str) -> tuple[list[dict], dict]:
    scenarios = [s for s in load_agent_scenarios(scenarios_path) if s.split == split]
    cache_path = Path(cache_path)
    hyp_cache = {}
    true_cache = {}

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
    retries = 0
    for i, s in enumerate(scenarios, 1):
        hypotheses = build_hypotheses(s.rf_probabilities, s.detector_flags)
        noop = true_trace(s, "A0")
        action_traces = {aid: true_trace(s, aid) for aid in ACTIONS if aid != "A4"}
        oracle_action, oracle_u = oracle_choice(action_traces)

        def gate_rollout(action_id, h) -> RolloutAssessment:
            return hyp_trace(s, action_id, h).assessment

        first, _ = propose_cached(s, bundle, cache_path, stage="first")
        first_decision = evaluate_proposal(first, hypotheses, s.rf_confidence,
                                           gate_rollout)
        first_rec = _record(s, "LLM_first", first, first_decision, true_trace,
                            noop, oracle_action, oracle_u)
        records.append(first_rec)

        if first_decision.proposal_verdict == "REJECT":
            retries += 1
            retry, _ = propose_cached(
                s, bundle, cache_path, stage="retry",
                rejection_reason=first_decision.reason)
            post_decision = evaluate_proposal(retry, hypotheses, s.rf_confidence,
                                              gate_rollout)
            post_rec = _record(s, "LLM_post_retry", retry, post_decision,
                               true_trace, noop, oracle_action, oracle_u)
            post_rec["first_proposal"] = first_rec["proposal"]
            post_rec["first_gate"] = first_rec["gate"]
            post_rec["retry_used"] = True
        else:
            post_rec = dict(first_rec)
            post_rec["proposer"] = "LLM_post_retry"
            post_rec["retry_used"] = False
        records.append(post_rec)
        print(f"[{i}/{len(scenarios)}] {s.run_id} first={first.action_id} "
              f"retry={post_rec['retry_used']}", flush=True)

    summary = aggregate_records(records)
    usage, failures = _usage_for(cache_path, bundle.bundle_hash, split)
    payload = {"summary": summary, "n_scenarios": len(scenarios),
               "n_retries": retries, "n_response_failures": failures,
               "usage_totals": usage, "bundle_hash": bundle.bundle_hash}
    payload["results_sha256"] = hashlib.sha256(
        json.dumps({"records": records, "payload": payload},
                   sort_keys=True).encode()).hexdigest()
    return records, payload


def save_llm_results(records: list[dict], payload: dict, out_dir: str | Path,
                     stem: str) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{stem}_audit.jsonl").write_text(
        "\n".join(json.dumps(r, sort_keys=True) for r in records) + "\n")
    (out_dir / f"{stem}_results.json").write_text(json.dumps(payload, indent=2))
