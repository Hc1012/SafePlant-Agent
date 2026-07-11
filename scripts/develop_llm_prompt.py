"""Week 5 — DEVELOP + FREEZE the LLM prompt bundle on seeds 0-6 ONLY.

Run this to iterate the prompt (edit safeplant/llm_diagnose/bundle.py, re-run,
inspect DEV macro-F1 on seeds 0-6 — the "training loss"). When satisfied, the
saved bundle.json + its hash IS the freeze. After freezing, do NOT change the
prompt/examples/schema/settings — score 7-9 once with run_llm_diagnosis.py.

Requires ANTHROPIC_API_KEY (funded, claude-sonnet-5). Dev calls hit the API on
seeds 0-6 windows; responses are cached under out/llm/cache_dev.jsonl.

    python scripts/develop_llm_prompt.py            # build, freeze, score dev
    python scripts/develop_llm_prompt.py --no-score # build + freeze only (no API)
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.llm_diagnose.bundle import build_bundle, save_bundle
from safeplant.llm_diagnose.client import smoke_test, APIUnavailable
from safeplant.llm_diagnose.score import score_split

DATA = ROOT / "out/dataset/train"
OUT = ROOT / "out/llm"; OUT.mkdir(parents=True, exist_ok=True)
BUNDLE_PATH = OUT / "bundle_frozen.json"

ap = argparse.ArgumentParser()
ap.add_argument("--no-score", action="store_true",
                help="build + freeze the bundle without any API calls")
args = ap.parse_args()

bundle = build_bundle(DATA)
save_bundle(bundle, BUNDLE_PATH)
print(f"bundle built + frozen -> {BUNDLE_PATH}")
print(f"  bundle_hash: {bundle.bundle_hash}")
print(f"  settings: {bundle.settings}")
print(f"  few-shot (from seeds 0-6): {[e['window_id'] for e in bundle.fewshot]}")

if args.no_score:
    print("\n--no-score: skipping API. Freeze is recorded; run without the flag "
          "(with a key) to score DEV, or run_llm_diagnosis.py to score 7-9.")
    sys.exit(0)

try:
    print("\nAPI smoke test..."); print(" ", smoke_test(bundle))
except APIUnavailable as e:
    print("API UNAVAILABLE:", e); sys.exit(42)

print("\nDEV scoring on seeds 0-6 (this is the tuning signal, NOT the result):")
for cond in ("raw", "raw+residual"):
    r = score_split(DATA, bundle, cond, "fit", OUT / "cache_dev.jsonl")
    print(f"  {cond:14s}: dev macro-F1 {r['macro_f1']:.4f} "
          f"(failures {r['n_failures']}/{r['n_windows']})")
print("\nIterate the prompt in bundle.py if needed, then re-run. When done, the "
      "frozen bundle above is what run_llm_diagnosis.py will validate on 7-9.")
