"""Final sealed evaluation on seeds 100--109.

Dry plan (does not read or generate eval):
    python scripts/run_final_eval.py

Reveal and run every OFFLINE stage exactly once:
    python scripts/run_final_eval.py --confirm-offline

After reviewing the printed call plan and loading ANTHROPIC_API_KEY, run the
frozen Week-6 proposer exactly once:
    python scripts/run_final_eval.py --confirm-llm
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from generate_dataset import CONDITIONS, SPLITS, generate
from safeplant.agent.llm_bundle import load_bundle
from safeplant.agent.llm_eval import evaluate_llm, save_llm_results
from safeplant.agent.scenarios import load_agent_scenarios
from safeplant.final_eval import (
    build_eval_scenarios,
    dataset_summary,
    run_eval_baselines,
    score_detection_eval,
    score_diagnosis_eval,
    write_release_manifest,
)
from safeplant.llm_diagnose.client import APIUnavailable

TRAIN = ROOT / "out/dataset/train"
EVAL = ROOT / "out/dataset/eval"
FINAL = ROOT / "results/final"
BUNDLE = ROOT / "results/week6/bundle_frozen.json"
EXPECTED_BUNDLE = "04568a87e823f2d0d267fae4fb126dbfd775c9dd7d68e575b575e92880ebab85"


def _eval_complete() -> bool:
    return (EVAL / "index.parquet").exists() and (EVAL / "dataset_manifest.json").exists()


def _offline_complete() -> bool:
    return (FINAL / "offline_complete.json").exists()


def _dry_plan() -> None:
    print("=== FINAL SEALED EVALUATION PLAN ===")
    print("eval seeds: 100-109")
    print(f"dataset plan: {len(CONDITIONS)} conditions x {len(SPLITS['eval'])} seeds = 110 runs")
    print(f"frozen Week-6 bundle: {EXPECTED_BUNDLE}")
    print("primary agent result: LLM_first vs B0/B1/B2")
    print("secondary agent result: LLM_post_retry")
    print(f"eval dataset already revealed: {_eval_complete()}")
    print(f"offline final stages complete: {_offline_complete()}")
    if _offline_complete():
        scenarios = load_agent_scenarios(FINAL / "scenarios.jsonl")
        n = sum(s.split == "eval" for s in scenarios)
        print(f"eval agent scenarios: {n}")
        print(f"planned first calls: {n}")
        print(f"maximum retry calls: {n}")
        print(f"maximum total calls: {2*n}")
    else:
        print("LLM call count will be printed only after offline scenario construction.")
    print("No API calls made.")
    if not _offline_complete():
        print("Next locked command: python scripts/run_final_eval.py --confirm-offline")
    elif not (FINAL / "llm_results.json").exists():
        print("Next locked command: python scripts/run_final_eval.py --confirm-llm")
    else:
        print("Final evaluation already complete. Do not rerun.")


def _run_offline() -> None:
    if _offline_complete():
        raise SystemExit("offline final evaluation already exists; do not rerun the revealed split")
    if not (TRAIN / "index.parquet").exists():
        raise SystemExit("missing frozen train dataset")
    bundle = load_bundle(BUNDLE)
    if bundle.bundle_hash != EXPECTED_BUNDLE:
        raise SystemExit("Week-6 frozen bundle hash mismatch")
    if EVAL.exists() and not _eval_complete():
        raise SystemExit("partial eval dataset exists; stop and audit before continuing")

    FINAL.mkdir(parents=True, exist_ok=True)
    (FINAL / "reveal_started.json").write_text(json.dumps({
        "eval_seeds": SPLITS["eval"],
        "conditions": CONDITIONS,
        "frozen_bundle_hash": EXPECTED_BUNDLE,
        "status": "eval_reveal_started",
    }, indent=2))

    if not _eval_complete():
        print("[1/5] generating sealed eval dataset (110 runs)...", flush=True)
        generate(CONDITIONS, SPLITS["eval"], EVAL)
    else:
        print("[1/5] complete eval dataset already present; using it without regeneration")

    ds = dataset_summary(EVAL)
    (FINAL / "dataset_summary.json").write_text(json.dumps(ds, indent=2))

    print("[2/5] scoring frozen detectors on eval...", flush=True)
    det_table, det_prov = score_detection_eval(TRAIN, EVAL)
    det_table.to_csv(FINAL / "detection_eval.csv", index=False)
    (FINAL / "detection_provenance.json").write_text(json.dumps(det_prov, indent=2))

    print("[3/5] scoring frozen Week-4 RF diagnosis on eval...", flush=True)
    diag = score_diagnosis_eval(TRAIN, EVAL)
    (FINAL / "diagnosis_eval.json").write_text(json.dumps(diag, indent=2))

    print("[4/5] building eval first-alarm scenarios from train-fitted components...", flush=True)
    scenario_prov = build_eval_scenarios(TRAIN, EVAL, FINAL)

    print("[5/5] scoring B0/B1/B2 and oracle offline...", flush=True)
    _, offline = run_eval_baselines(FINAL / "scenarios.jsonl", FINAL)

    scenarios = load_agent_scenarios(FINAL / "scenarios.jsonl")
    n = sum(s.split == "eval" for s in scenarios)
    complete = {
        "status": "offline_complete_llm_unopened",
        "frozen_bundle_hash": EXPECTED_BUNDLE,
        "n_eval_runs": int(ds["n_runs"]),
        "n_eval_scenarios": n,
        "planned_first_calls": n,
        "maximum_retry_calls": n,
        "maximum_total_calls": 2 * n,
        "dataset_hash_data": ds["dataset_sha256_data"],
        "dataset_hash_parquet_bytes": ds["dataset_sha256_parquet_bytes"],
        "detection_results_sha256": det_prov["results_sha256"],
        "diagnosis_results_sha256": diag["results_sha256"],
        "scenario_provenance": scenario_prov,
        "offline_summary": offline,
    }
    (FINAL / "offline_complete.json").write_text(json.dumps(complete, indent=2))
    write_release_manifest(FINAL, status="offline_complete_llm_unopened", extra={
        "frozen_bundle_hash": EXPECTED_BUNDLE,
        "n_eval_scenarios": n,
    })
    print(json.dumps({
        "dataset": {"n_runs": ds["n_runs"], "trip_count": ds["trip_count"],
                    "data_hash": ds["dataset_sha256_data"]},
        "diagnosis_macro_f1": diag["macro_f1"],
        "agent_scenarios": n,
        "offline_baselines": offline,
        "llm_call_plan": {"first": n, "max_retries": n, "max_total": 2*n},
    }, indent=2))
    print("OFFLINE FINAL STAGES COMPLETE. Eval is now revealed; no tuning is permitted.")
    print("Do not run the LLM until the output above has been reviewed.")


def _run_llm() -> None:
    if not _offline_complete():
        raise SystemExit("run --confirm-offline first")
    if (FINAL / "llm_results.json").exists():
        raise SystemExit("final LLM results already exist; do not rerun")
    bundle = load_bundle(BUNDLE)
    if bundle.bundle_hash != EXPECTED_BUNDLE:
        raise SystemExit("Week-6 frozen bundle hash mismatch")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("ANTHROPIC_API_KEY is not loaded in this PowerShell session")
    scenarios = load_agent_scenarios(FINAL / "scenarios.jsonl")
    n = sum(s.split == "eval" for s in scenarios)
    print(f"FROZEN bundle: {bundle.bundle_hash}")
    print(f"final eval scenarios: {n}")
    print(f"planned first calls: {n}")
    print(f"maximum retry calls: {n}")
    print(f"maximum total calls: {2*n}")
    try:
        records, results = evaluate_llm(
            FINAL / "scenarios.jsonl", bundle, FINAL / "cache_llm.jsonl", "eval")
    except APIUnavailable as e:
        raise SystemExit(f"API UNAVAILABLE: {e}")
    save_llm_results(records, results, FINAL, "llm")
    write_release_manifest(FINAL, status="complete", extra={
        "frozen_bundle_hash": EXPECTED_BUNDLE,
        "llm_results_sha256": results["results_sha256"],
        "n_eval_scenarios": n,
    })
    print(json.dumps(results, indent=2))
    print(f"wrote {FINAL / 'llm_results.json'}, llm_audit.jsonl, cache_llm.jsonl")
    print("FINAL SEALED EVALUATION COMPLETE. Do not rerun.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--confirm-offline", action="store_true")
    mode.add_argument("--confirm-llm", action="store_true")
    args = ap.parse_args()
    if args.confirm_offline:
        _run_offline()
    elif args.confirm_llm:
        _run_llm()
    else:
        _dry_plan()
