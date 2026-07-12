"""Run Week-6 non-LLM baselines + gate + oracle. Offline; no API calls."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from safeplant.agent.offline_eval import run_offline, save_offline_results

ap = argparse.ArgumentParser()
ap.add_argument("--split", choices=["fit", "val", "all"], default="fit")
ap.add_argument("--max-scenarios", type=int)
ap.add_argument("--confirm", action="store_true")
args = ap.parse_args()

scenarios = ROOT / "out/agent/scenarios.jsonl"
if not scenarios.exists():
    raise SystemExit("missing out/agent/scenarios.jsonl; run build_agent_scenarios.py")

count = sum(1 for line in scenarios.read_text().splitlines() if line.strip())
print(f"OFFLINE plan: split={args.split}, available scenarios={count}, "
      f"max={args.max_scenarios or 'all'}")
print("No API calls. Counterfactual rollouts may take several minutes.")
if not args.confirm:
    print("Dry run only. Add --confirm to execute.")
    raise SystemExit(0)

records, summary = run_offline(scenarios, split=args.split,
                               max_scenarios=args.max_scenarios)
out = ROOT / "out/agent/offline"
save_offline_results(records, summary, out)
print(json.dumps(summary, indent=2))
print(f"wrote {out}")
