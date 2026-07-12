"""Single Week-6 validation pass on seeds 7–9, explicit --confirm required."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from safeplant.agent.llm_bundle import load_bundle
from safeplant.agent.llm_eval import evaluate_llm, save_llm_results
from safeplant.agent.scenarios import load_agent_scenarios
from safeplant.llm_diagnose.client import APIUnavailable

ap = argparse.ArgumentParser()
ap.add_argument("--confirm", action="store_true")
args = ap.parse_args()

SCENARIOS = ROOT / "out/agent/scenarios.jsonl"
OUT = ROOT / "out/agent/llm"
BUNDLE = OUT / "bundle_frozen.json"
if not BUNDLE.exists():
    sys.exit("missing frozen bundle; run develop_agent_prompt.py first")
bundle = load_bundle(BUNDLE)
val = [s for s in load_agent_scenarios(SCENARIOS) if s.split == "val"]
print(f"FROZEN bundle: {bundle.bundle_hash}")
print(f"validation scenarios: {len(val)}")
print(f"planned first calls: {len(val)}")
print(f"maximum retry calls: {len(val)}")
print(f"maximum total calls: {2*len(val)}")
if not args.confirm:
    print("Dry plan only. No API calls made. Add --confirm for the one validation pass.")
    raise SystemExit(0)
if (OUT / "val_results.json").exists():
    sys.exit("validation results already exist; do not rerun the sealed split")
try:
    records, results = evaluate_llm(SCENARIOS, bundle,
                                    OUT / "cache_val.jsonl", "val")
except APIUnavailable as e:
    sys.exit(f"API UNAVAILABLE: {e}")
save_llm_results(records, results, OUT, "val")
print(json.dumps(results, indent=2))
print(f"wrote {OUT / 'val_results.json'} and cache_val.jsonl")
