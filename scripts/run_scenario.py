"""CLI: python scripts/run_scenario.py configs/scenarios/<name>.yaml"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from safeplant.run.scenario import run_scenario

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python scripts/run_scenario.py <scenario.yaml>")
    result = run_scenario(sys.argv[1])
    print("run_dir:", result["run_dir"])
    print(json.dumps(result["report"], indent=2))
