"""Week 5 — DEVELOP + FREEZE the LLM prompt bundle on seeds 0-6 ONLY.

Dev scoring uses a DETERMINISTIC BALANCED 72-window subset (not all 732 fit
windows), the same IDs in both conditions, few-shot windows excluded. This is
the dev "training loss" sample; the full validation on seeds 7-9 is unchanged
(all 320 windows x 2 conditions in run_llm_diagnosis.py).

Any API call requires the explicit --confirm flag. Without it, the script builds
+ freezes the bundle (offline) and PRINTS the planned API-call count, then stops.

    python scripts/develop_llm_prompt.py             # build+freeze + print plan (NO API)
    python scripts/develop_llm_prompt.py --confirm    # + smoke test + dev scoring (API)
    python scripts/develop_llm_prompt.py --no-score    # build+freeze only, quiet (NO API)

Requires ANTHROPIC_API_KEY only when --confirm is passed. Dev responses cache to
out/llm/cache_dev.jsonl.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.llm_diagnose.bundle import build_bundle, save_bundle
from safeplant.llm_diagnose.client import smoke_test, APIUnavailable
from safeplant.llm_diagnose.dev_subset import dev_plan, select_dev_subset
from safeplant.llm_diagnose.score import score_split

DATA = ROOT / "out/dataset/train"
OUT = ROOT / "out/llm"; OUT.mkdir(parents=True, exist_ok=True)
BUNDLE_PATH = OUT / "bundle_frozen.json"

ap = argparse.ArgumentParser()
ap.add_argument("--confirm", action="store_true",
                help="actually make the planned API calls (smoke test + dev scoring)")
ap.add_argument("--no-score", action="store_true",
                help="build + freeze the bundle only; no plan, no API")
args = ap.parse_args()

bundle = build_bundle(DATA)
save_bundle(bundle, BUNDLE_PATH)
print(f"bundle built + frozen -> {BUNDLE_PATH}")
print(f"  bundle_hash: {bundle.bundle_hash}")
print(f"  settings: {bundle.settings}")
print(f"  few-shot (seeds 0-6): {[e['window_id'] for e in bundle.fewshot]}")

if args.no_score:
    sys.exit(0)

# Plan the dev API calls and record the subset (deterministic, auditable).
subset = select_dev_subset(DATA)
plan = dev_plan(DATA)
(OUT / "dev_subset.json").write_text(json.dumps(
    {"n_windows": len(subset), "window_ids": subset, "buckets": plan["buckets"]},
    indent=2))
print("\n=== PLANNED DEV API CALLS ===")
print(f"  balanced dev subset: {plan['n_windows']} windows (same IDs both conditions)")
print(f"  composition: {[(f'{ft}/{sv}', n) for ft, sv, n in plan['buckets']]}")
print(f"  conditions: {plan['conditions']} (raw, raw+residual)")
print(f"  smoke test: 1 call")
print(f"  dev scoring: {plan['dev_api_calls']} calls "
      f"({plan['calls_per_condition']} windows x 2 conditions)")
print(f"  TOTAL planned API calls: {1 + plan['dev_api_calls']}")
print(f"  (first window per condition writes the ~2.6k-token cached prefix; the "
      f"rest read it)")

if not args.confirm:
    print("\nNo API calls made. Re-run with --confirm to execute the plan above.")
    sys.exit(0)

try:
    print("\nAPI smoke test..."); print(" ", smoke_test(bundle))
except APIUnavailable as e:
    print("API UNAVAILABLE:", e); sys.exit(42)

print("\nDEV scoring on the 72-window subset (tuning signal, NOT the result):")
for cond in ("raw", "raw+residual"):
    r = score_split(DATA, bundle, cond, "fit", OUT / "cache_dev.jsonl",
                    window_ids=subset)
    print(f"  {cond:14s}: dev macro-F1 {r['macro_f1']:.4f} "
          f"(n={r['n_windows']}, failures {r['n_failures']}, tokens {r['usage_totals']})")
print("\nIterate the prompt in bundle.py if needed, then re-run. When done, the "
      "frozen bundle is what run_llm_diagnosis.py validates on all 320 of 7-9.")
