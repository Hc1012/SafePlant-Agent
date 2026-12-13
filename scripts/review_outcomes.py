"""Compare proposed and final simulated actions in the published evaluation.

Uses the standard library and saved records only. No plant, model or API calls.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "results" / "final"
DEMO = ROOT / "docs" / "outcome-explorer.html"
METHODS = ("LLM_first", "B0_continue", "B1_max_cool", "B2_rule_table", "LLM_post_retry")
LOGS = {
    "llm_audit.jsonl": ("LLM_first", "LLM_post_retry"),
    "offline_audit.jsonl": ("B0_continue", "B1_max_cool", "B2_rule_table"),
}


def verified_text(path, manifest):
    """Allow checkout line-ending conversion, but reject changed observations."""
    data = path.read_bytes()
    lf = data.replace(b"\r\n", b"\n")
    possible = {hashlib.sha256(value).hexdigest()
                for value in (data, lf, lf.replace(b"\n", b"\r\n"))}
    if manifest["files_sha256"][path.name] not in possible:
        raise ValueError(f"{path.name} differs from the release manifest")
    return data.decode("utf-8")


def classify(row):
    proposed, final = row["proposed_true_safe"], row["final_safe"]
    if type(proposed) is not bool or type(final) is not bool:
        raise ValueError("Outcome flags must be booleans")
    verdict = row["gate"]["proposal_verdict"]
    if verdict not in ("APPROVE", "REJECT", "ESCALATE"):
        raise ValueError(f"Unknown verdict {verdict}")
    if verdict == "APPROVE":
        tag = "correct_approve" if proposed else "gate_miss"
    else:
        tag = "over_block" if proposed else "gate_save"
    if row["gate_confusion"] != tag:
        raise ValueError("Proposal verdict disagrees with the saved classification")
    actual = row["true_outcome"]
    if final != (not actual["trip_fired"] and actual["max_T"] <= 380.0):
        raise ValueError("Final outcome disagrees with the recorded simulation")
    return int(proposed) * 2 + int(final)  # fail/fail, fail/pass, pass/fail, pass/pass


def index_rows(text, methods, expected):
    groups = {method: {} for method in methods}
    for line, raw in enumerate(text.splitlines(), 1):
        if not raw.strip():
            continue
        row = json.loads(raw)
        method, rid = row["proposer"], row["run_id"]
        if row["split"] != "eval" or method not in groups:
            raise ValueError(f"Unexpected split or method at line {line}")
        if rid in groups[method]:
            raise ValueError(f"Duplicate {method} / {rid}")
        row["transition"] = classify(row)
        row["line"] = line
        groups[method][rid] = row
    for method, rows in groups.items():
        if len(rows) != expected:
            raise ValueError(f"{method} has {len(rows)} distinct scenarios, expected {expected}")
    return groups


def load():
    manifest = json.loads((DATA / "release_manifest.json").read_text(encoding="utf-8"))
    groups = {}
    for name, methods in LOGS.items():
        text = verified_text(DATA / name, manifest)
        groups.update(index_rows(text, methods, manifest["n_eval_scenarios"]))
    summary = json.loads(verified_text(DATA / "llm_results.json", manifest))["summary"]
    summary.update(json.loads(verified_text(DATA / "offline_summary.json", manifest)))
    reference = groups["LLM_first"]
    for method, rows in groups.items():
        if rows.keys() != reference.keys():
            raise ValueError(f"Scenario IDs differ for {method}")
        if any((row["condition"], row["seed"]) !=
               (reference[rid]["condition"], reference[rid]["seed"])
               for rid, row in rows.items()):
            raise ValueError(f"Scenario labels differ for {method}")
        published = summary[f"eval|{method}"]
        counts = Counter(row["gate_confusion"] for row in rows.values())
        rate = sum(row["final_safe"] for row in rows.values()) / len(rows)
        if (counts != published["gate_outcomes"] or len(rows) != published["n"]
                or round(rate, 4) != published["safety_rate"]):
            raise ValueError(f"Release summary mismatch for {method}")
    return groups


def summarise(rows):
    c = Counter(r["transition"] for r in rows)
    return c[2] + c[3], c[1], c[2], c[1] + c[3]


def records(groups):
    for method in METHODS:
        for rid, r in sorted(groups[method].items()):
            yield dict(method=method, run_id=rid, line=r["line"], proposed=r["proposal"]["action_id"],
                       initial_pass=int(r["proposed_true_safe"]), verdict=r["gate"]["proposal_verdict"],
                       decision=r["gate"]["decision"], final_action=r["executed_action_id"],
                       final_pass=int(r["final_safe"]), outcome=r["gate_confusion"],
                       peak_k=round(r["true_outcome"]["max_T"], 2),
                       trip=int(r["true_outcome"]["trip_fired"]), reason=r["gate"]["reason"])


def build(groups):
    # Index shared text once to keep the portable page small.
    ids = sorted(groups["LLM_first"])
    reasons = {}
    methods = {name: [] for name in METHODS}
    for rec in records(groups):
        reason = rec["reason"]
        reason_id = reasons.setdefault(reason, len(reasons))
        methods[rec["method"]].append([
            rec[key] for key in ("line", "proposed", "initial_pass", "verdict", "decision",
                                 "final_action", "final_pass", "outcome", "peak_k", "trip")
        ] + [reason_id])
    payload = json.dumps(dict(ids=ids, reasons=list(reasons), methods=methods),
                         separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    template = (ROOT / "scripts" / "outcome-template.html").read_text(encoding="utf-8")
    if template.count("<!--AUDIT_DATA-->") != 1:
        raise ValueError("Missing data slot in template")
    return template.replace("<!--AUDIT_DATA-->", payload)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", type=Path, help="Create a new audit table without replacing any files")
    view = ap.add_mutually_exclusive_group()
    view.add_argument("--build", action="store_true", help="Rebuild the standalone explorer in docs")
    view.add_argument("--check", action="store_true", help="Check for a stale explorer")
    args = ap.parse_args()
    groups = load()
    print(f"{'Method':20s}  Initial pass   Improved   Worsened   Final pass")
    for name in METHODS:
        initial, up, down, final = summarise(groups[name].values())
        print(f"{name:20s} {initial:13d} {up:10d} {down:10d} {final:12d}")
    declines = [r for r in groups["LLM_first"].values() if r["gate_confusion"] == "gate_save"]
    print(f"\nFirst LLM proposals declined and unsafe: {len(declines)}")
    for decision in ("APPROVE", "ESCALATE"):
        cases = [r for r in declines if r["gate"]["decision"] == decision]
        print(f"Final decision {decision}: {sum(r['final_safe'] for r in cases)}/{len(cases)} pass")
    if args.csv:
        data = list(records(groups))
        with args.csv.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)
    if args.build:
        DEMO.write_text(build(groups), encoding="utf-8", newline="\n")
    if args.check and DEMO.read_text(encoding="utf-8") != build(groups):
        raise SystemExit("Explorer differs. Review inputs and run with --build.")


if __name__ == "__main__":
    main()
