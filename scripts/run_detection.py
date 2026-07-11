"""Week 3 detection benchmark (Part C reproduce command).

Fits both detector families on the locked split (fit 0-6, calibrate 7-8,
report FAR on seed 9), scores all train fault conditions pre-trip, and writes
the method x fault table + provenance (model/monitor/results hashes + per-method
held-out FAR). Eval stays sealed; --split is train-only by construction.

    python scripts/run_detection.py
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.detect.benchmark import score

OUT = ROOT / "out/detection"
OUT.mkdir(parents=True, exist_ok=True)

idx = pd.read_parquet(ROOT / "out/dataset/train/index.parquet")
FAULTS = [c for c in sorted(idx.condition.unique()) if c != "nominal_confounded"]

table, prov = score(ROOT / "out/dataset/train", FAULTS)
table.to_parquet(OUT / "benchmark.parquet", index=False)
table.to_csv(OUT / "benchmark.csv", index=False)
(OUT / "provenance.json").write_text(json.dumps(prov, indent=2))

print(f"scored {len(FAULTS)} conditions x 5 methods")
print(f"MSPC held-out FAR   : {prov['mspc_far9']:.2%}  (budget 1%)")
print(f"residual held-out FAR: {prov['residual_far9']:.2%}  (budget 1%)")
print(f"results_sha256      : {prov['results_sha256'][:16]}...")
print(f"wrote {OUT}/benchmark.parquet, benchmark.csv, provenance.json")
