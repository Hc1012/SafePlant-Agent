"""Week 5 — the SINGLE validation pass: score seeds 7-9 ONCE against the FROZEN
bundle, per condition (raw, raw+residual). No prompt/example/schema/settings
changes after freezing (any change requires the sealed eval, not another 7-9
run). Responses are cached under out/llm/cache_val.jsonl — the committed
reproducibility anchor.

Requires ANTHROPIC_API_KEY (funded, claude-sonnet-5).

    python scripts/develop_llm_prompt.py --no-score   # freeze first (once)
    python scripts/run_llm_diagnosis.py               # then validate once
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.llm_diagnose.bundle import load_bundle
from safeplant.llm_diagnose.client import APIUnavailable
from safeplant.llm_diagnose.score import results_hash, score_split

DATA = ROOT / "out/dataset/train"
OUT = ROOT / "out/llm"
BUNDLE_PATH = OUT / "bundle_frozen.json"

if not BUNDLE_PATH.exists():
    sys.exit("No frozen bundle. Run scripts/develop_llm_prompt.py first.")
bundle = load_bundle(BUNDLE_PATH)          # verifies freeze-integrity hash
print(f"validating against FROZEN bundle {bundle.bundle_hash[:16]}")

# Week-4 classical baseline (validation macro-F1) for the head-to-head.
CLASSICAL = {"logreg_raw": 0.684, "logreg_raw+residual": 0.702,
             "rf_raw": 0.652, "rf_raw+residual": 0.706}

results = []
try:
    for cond in ("raw", "raw+residual"):
        r = score_split(DATA, bundle, cond, "val", OUT / "cache_val.jsonl")
        results.append(r)
        print(f"\n=== LLM {cond} (validation seeds 7-9) ===")
        print(f"  macro-F1: {r['macro_f1']:.4f}   (failures {r['n_failures']}/{r['n_windows']})")
        print(f"  per-class recall: {r['per_class_recall']}")
        print(f"  per-severity recall: {r['per_severity_recall']}")
        print(f"  tokens: {r['usage_totals']}")
except APIUnavailable as e:
    sys.exit(f"API UNAVAILABLE: {e}")

# aggregate token usage across both conditions for exact cost calculation
agg = {"input_tokens": 0, "cache_creation_input_tokens": 0,
       "cache_read_input_tokens": 0, "output_tokens": 0}
for r in results:
    for k in agg:
        agg[k] += r["usage_totals"][k]
(OUT / "val_results.json").write_text(json.dumps(
    {"results": results, "results_sha256": results_hash(results),
     "usage_totals_all_conditions": agg,
     "classical_baseline": CLASSICAL, "not_scorable": ["f4_supply_severe"]},
    indent=2))
print(f"\ntotal tokens (both conditions): {agg}")
print("  (cost = input*in_rate + cache_creation*1.25*in_rate + "
      "cache_read*0.1*in_rate + output*out_rate; use current sonnet-5 rates)")
print("\n=== ablation (does residual help the LLM?) ===")
raw = next(r for r in results if r["condition"] == "raw")["macro_f1"]
both = next(r for r in results if r["condition"] == "raw+residual")["macro_f1"]
print(f"  LLM raw {raw:.4f} -> raw+residual {both:.4f}  (delta {both-raw:+.4f})")
print(f"  vs classical best (RF raw+residual): {CLASSICAL['rf_raw+residual']:.3f}")
print(f"results_sha256: {results_hash(results)[:16]}")
print(f"wrote {OUT}/val_results.json (+ cache_val.jsonl — commit as the anchor)")
