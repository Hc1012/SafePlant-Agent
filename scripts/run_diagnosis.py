"""Week 4 diagnosis harness (reproduce command).

Emits the eligible-window SUPPORT TABLE (verified before fitting), then fits the
classical baselines on seeds 0-6 and validates once on 7-9, writing the primary
raw-vs-raw+residual ablation, per-class + per-severity recall, confusion
matrices, and a portable results hash. Eval sealed; F4 severe reported NOT
SCORABLE.

    python scripts/run_diagnosis.py
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.diagnose.windows import (extract_windows, not_scorable_conditions,
                                        support_table)
from safeplant.diagnose.features import build_feature_matrix
from safeplant.diagnose.classify import run_ablation

OUT = ROOT / "out/diagnosis"
OUT.mkdir(parents=True, exist_ok=True)

W = extract_windows(ROOT / "out/dataset/train")
support = support_table(W)
support.to_csv(OUT / "support_table.csv", index=False)
ns = not_scorable_conditions(W)
print("=== eligible-window support (before fitting) ===")
print(support.to_string(index=False))
print("NOT SCORABLE:", ns)

Xr, Xres, y, meta = build_feature_matrix(ROOT / "out/dataset/train", W)
table, detail = run_ablation(Xr, Xres, y, meta)
table.to_csv(OUT / "ablation.csv", index=False)
(OUT / "detail.json").write_text(json.dumps(detail, indent=2))

print("\n=== primary ablation (macro-F1, validate seeds 7-9) ===")
print(table.to_string(index=False))
for m in table.model.unique():
    raw = table[(table.model == m) & (table.features == "raw")].macro_f1.iloc[0]
    both = table[(table.model == m) & (table.features == "raw+residual")].macro_f1.iloc[0]
    print(f"  {m}: residual marginal value delta = {both - raw:+.3f}")
print(f"results_sha256: {detail['results_sha256'][:16]}...")
print(f"wrote {OUT}/support_table.csv, ablation.csv, detail.json")
