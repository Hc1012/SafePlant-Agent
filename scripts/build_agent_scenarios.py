"""Build frozen Week-6 first-alarm scenarios. Offline; no API calls."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from safeplant.agent.scenarios import save_agent_scenarios

out = ROOT / "out/agent"
prov = save_agent_scenarios(ROOT / "out/dataset/train", out)
print(json.dumps(prov, indent=2))
print(f"wrote {out / 'scenarios.jsonl'}")
