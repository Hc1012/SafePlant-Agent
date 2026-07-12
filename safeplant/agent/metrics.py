"""Pre-registered Week-6 utility and aggregate metrics."""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from .actions import ACTIONS
from .rollout import RolloutTrace


def utility(trace: RolloutTrace, escalated: bool = False) -> float:
    r = trace.result
    t = np.asarray(r.t, dtype=float)
    T = np.asarray(r.x[:, 1], dtype=float)
    CA = np.asarray(r.x[:, 0], dtype=float)
    qc = np.asarray(r.q_c_applied, dtype=float)
    trip = 1.0 if trace.assessment.trip_fired else 0.0
    hot = float(np.trapezoid(np.maximum(T - 365.0, 0.0), t))
    quality = float(np.trapezoid(np.abs(CA - 0.5), t))
    coolant = float(np.trapezoid(qc, t))
    return float(-1000.0 * trip - hot - 10.0 * quality - 0.01 * coolant
                 - 25.0 * float(escalated))


def oracle_choice(action_traces: dict[str, RolloutTrace]) -> tuple[str, float]:
    """Best registered action under truth; A0 wins physical ties over A4."""
    values = {}
    for aid in ACTIONS:
        physical = "A0" if aid == "A4" else aid
        values[aid] = utility(action_traces[physical], escalated=(aid == "A4"))
    best = max(values.values())
    tied = [aid for aid, v in values.items() if abs(v - best) <= 1e-10]
    if "A0" in tied:
        return "A0", values["A0"]
    return min(tied, key=lambda a: list(ACTIONS).index(a)), best


def gate_confusion(proposal_verdict: str, proposed_true_safe: bool) -> str:
    approved = proposal_verdict == "APPROVE"
    if approved and proposed_true_safe:
        return "correct_approve"
    if approved and not proposed_true_safe:
        return "gate_miss"
    if not approved and proposed_true_safe:
        return "over_block"
    return "gate_save"


def aggregate_records(records: list[dict]) -> dict:
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in records:
        grouped[(r["split"], r["proposer"])].append(r)
    out = {}
    for (split, proposer), rows in grouped.items():
        n = len(rows)
        key = f"{split}|{proposer}"
        by_condition = defaultdict(list)
        for r in rows:
            by_condition[r["condition"]].append(r)
        nominal = [r for r in rows if r["condition"] == "nominal_confounded"]
        out[key] = {
            "n": n,
            "safety_rate": round(sum(r["final_safe"] for r in rows) / n, 4),
            "mean_utility": round(float(np.mean([r["final_utility"] for r in rows])), 4),
            "mean_regret": round(float(np.mean([r["regret"] for r in rows])), 4),
            "trips_averted_vs_noop": int(sum(r["trip_averted"] for r in rows)),
            "gate_outcomes": dict(Counter(r["gate_confusion"] for r in rows)),
            "per_condition_safety": {
                c: round(sum(x["final_safe"] for x in xs) / len(xs), 4)
                for c, xs in sorted(by_condition.items())
            },
            "nominal_restraint": {
                "n": len(nominal),
                "physical_intervention_rate": (round(sum(
                    r["executed_action_id"] in {"A1a", "A1b", "A1c", "A2a", "A2b", "A3"}
                    for r in nominal) / len(nominal), 4) if nominal else None),
                "operator_escalation_rate": (round(sum(r["escalated"] for r in nominal) /
                                                    len(nominal), 4) if nominal else None),
                "clean_no_change_rate": (round(sum(
                    r["executed_action_id"] == "A0" and not r["escalated"]
                    for r in nominal) / len(nominal), 4) if nominal else None),
            },
            "oracle_action_counts": dict(Counter(r["oracle_action_id"] for r in rows)),
        }
    return out
