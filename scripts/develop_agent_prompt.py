"""Freeze and score the Week-6 action-proposer bundle on fit seeds 0–6."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from safeplant.agent.llm_bundle import build_bundle, save_bundle
from safeplant.agent.llm_eval import evaluate_llm, save_llm_results
from safeplant.agent.llm_proposer import propose_cached
from safeplant.agent.scenarios import load_agent_scenarios
from safeplant.llm_diagnose.client import APIUnavailable

ap = argparse.ArgumentParser()
ap.add_argument("--confirm", action="store_true")
args = ap.parse_args()

SCENARIOS = ROOT / "out/agent/scenarios.jsonl"
OUT = ROOT / "out/agent/llm"
if not SCENARIOS.exists():
    sys.exit("missing scenarios; run scripts/build_agent_scenarios.py")
if (OUT / "val_results.json").exists():
    sys.exit("Week-6 validation already exists; proposal bundle is sealed")

bundle = build_bundle()
save_bundle(bundle, OUT / "bundle_frozen.json")
fit = [s for s in load_agent_scenarios(SCENARIOS) if s.split == "fit"]
print(f"bundle_hash: {bundle.bundle_hash}")
print(f"fit scenarios: {len(fit)}")
print(f"planned first calls: {len(fit)}")
print(f"maximum retry calls: {len(fit)}")
print(f"maximum total calls: {2*len(fit)}")
if not args.confirm:
    print("No API calls made. Add --confirm to run development.")
    raise SystemExit(0)

try:
    # First fit scenario doubles as the access/structured-output smoke test;
    # the full evaluator immediately reuses this cached response.
    smoke, rec = propose_cached(fit[0], bundle, OUT / "cache_dev.jsonl", "first")
    print({"smoke_status": rec["parsed"]["status"],
           "requested_model": rec["requested_model"],
           "returned_model": rec["returned_model"],
           "action_id": smoke.action_id})
    records, results = evaluate_llm(SCENARIOS, bundle,
                                    OUT / "cache_dev.jsonl", "fit")
except APIUnavailable as e:
    sys.exit(f"API UNAVAILABLE: {e}")
save_llm_results(records, results, OUT, "dev")
print(json.dumps(results, indent=2))
print(f"wrote {OUT / 'dev_results.json'} and cache_dev.jsonl")
