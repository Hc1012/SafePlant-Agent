"""Regenerate browser traces and audit unresolved first proposals. No API calls."""
import json
import numpy as np
from scripts.review_outcomes import DATA, ROOT, load, verified_text
from safeplant.agent.actions import ACTIONS
from safeplant.agent.rollout import rollout_true_fault
from safeplant.agent.types import AgentScenario

CASES = [
    ("f2_fouling_severe", 106), ("f2_fouling_mild", 107),
    ("f1_drift_severe", 100), ("f3_stiction_severe", 102),
    ("f4_supply_severe", 106), ("f5_freeze_early", 105),
    ("nominal_confounded", 102),
]


def sample(trace):
    result, a = trace.result, trace.assessment
    # Keep the early transient, sampled maximum and trip alongside a regular grid.
    i = np.unique(np.r_[np.arange(min(16, len(result.t))),
                        np.linspace(0, len(result.t)-1, 90).astype(int),
                        result.x[:, 1].argmax(), result.tripped.argmax()])
    return dict(ok=a.safe_true_outcome, peak=round(a.max_T, 2),
                trip=a.trip_time, cause=a.trip_cause,
                points=np.round(np.c_[result.t[i], result.x[i, 1:3]], 2).tolist())


def build():
    groups = load()
    manifest = json.loads((DATA / "release_manifest.json").read_text())
    scenarios = verified_text(DATA / "scenarios.jsonl", manifest)
    cases, audit = {}, []
    for line in scenarios.splitlines():
        s = AgentScenario(**json.loads(line))
        key = (s.condition, s.seed)
        rows = {m: group[s.run_id] for m, group in groups.items()}
        r = rows["LLM_first"]
        unresolved = r["gate_confusion"] == "gate_save" and not r["final_safe"]
        if not unresolved and key not in CASES:
            continue
        traces = {a: rollout_true_fault(s, a) for a in ACTIONS if a != "A4"}
        for row in rows.values():
            outcome = traces[row["executed_action_id"]].assessment
            if (outcome.safe_true_outcome != row["final_safe"] or
                    abs(outcome.max_T - row["true_outcome"]["max_T"]) > 0.01):
                raise ValueError((key, row["proposer"], outcome.max_T, row["true_outcome"]["max_T"]))
            proposal = row["proposal"]["action_id"]
            if proposal != "A4" and traces[proposal].assessment.safe_true_outcome != row["proposed_true_safe"]:
                raise ValueError((key, proposal))
        if unresolved:
            audit.append(dict(run=s.run_id, escalated=r["escalated"],
                              passing=[a for a, t in traces.items() if t.assessment.safe_true_outcome]))
        if key in CASES:
            cases[key] = dict(run=s.run_id, condition=s.condition, seed=s.seed,
                              alarm=s.decision_time, diagnosis=s.rf_top1, confidence=s.rf_confidence,
                              reason=r["proposal"]["rationale"], gate=r["gate"]["reason"],
                              methods={m: [x["proposal"]["action_id"], x["gate"]["proposal_verdict"],
                                           x["executed_action_id"], x["line"]] for m, x in rows.items()},
                              traces={a: sample(t) for a, t in traces.items()})
        print(key, flush=True)
    if len(audit) != 27:
        raise ValueError("Expected 27 unresolved declines")
    return [cases[k] for k in CASES], audit


if __name__ == "__main__":
    cases, audit = build()
    out = ROOT / "docs"
    for i, case in enumerate(cases):
        (out / f"trace-{i}.js").write_text("replays.push(" + json.dumps(case, separators=(",", ":"), allow_nan=False) + ");\n", encoding="utf8")
    (out / "fallback-audit.json").write_text(json.dumps(audit, indent=2)+"\n", encoding="utf8")
