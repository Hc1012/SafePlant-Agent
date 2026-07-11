"""Dataset generator (WEEK2_SPEC section 4).

Materialises per-run scenario YAMLs (base scenario + overridden seeds) into
out/dataset/scenarios/, runs each, and writes out/dataset/index.parquet plus
a dataset-level SHA-256 over the sorted per-run trajectory hashes.

Seed split, fixed before any detector exists: train 0-9, eval 100-109.
No detector, in any week, is tuned on eval seeds.

    python scripts/generate_dataset.py --split train
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.run.scenario import run_scenario

CONDITIONS = sorted(p.stem for p in (ROOT / "configs/scenarios/faults").glob("*.yaml"))
SPLITS = {"train": list(range(10)), "eval": list(range(100, 110))}


def generate(conditions, seeds, out_root: Path, t_end: float | None = None) -> pd.DataFrame:
    scen_dir = out_root / "scenarios"
    scen_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for cond in conditions:
        base = yaml.safe_load((ROOT / f"configs/scenarios/faults/{cond}.yaml").read_text())
        for seed in seeds:
            sc = dict(base)
            sc["seed"] = int(seed)
            sc["confounders"] = dict(sc.get("confounders") or {})
            sc["confounders"]["schedule_seed"] = 1000 + int(seed)
            if t_end is not None:
                sc["t_end"] = float(t_end)
            sfile = scen_dir / f"{cond}__s{seed}.yaml"
            sfile.write_text(yaml.safe_dump(sc, sort_keys=False))
            r = run_scenario(sfile, out_root=out_root / "runs")
            m, rep = r["manifest"], r["report"]
            fault = m["fault"] or {}
            rows.append({
                "run_id": m["run_id"], "condition": cond,
                "fault_id": fault.get("fault_id"),
                "fault_class": fault.get("class"),
                "severity": fault.get("severity"),
                "onset_time": fault.get("onset_time"),
                "seed": int(seed),
                "trajectory_sha256": m["trajectory_sha256"],
                "trajectory_data_sha256": m["trajectory_data_sha256"],
                "trip_fired": rep["trip_fired"],
                "trip_time": rep["trip_time"],
                "trip_cause": rep["trip_cause"],
                "T_peak_dense": rep["T_peak_dense"],
                "T_final": rep["T_final"],
            })
            print(f"  {cond} seed {seed}: trip={rep['trip_fired']} "
                  f"peak={rep['T_peak_dense']:.1f} final={rep['T_final']:.1f}")
    idx = pd.DataFrame(rows)
    idx.to_parquet(out_root / "index.parquet", index=False)
    # Two dataset identities, both order-independent (sorted per-run hashes):
    #   *_parquet_bytes hashes the on-disk file bytes -> exact but ENVIRONMENT-
    #     SPECIFIC (pyarrow/pandas versions change the bytes); reproduce it with
    #     the pinned versions in requirements-lock.txt.
    #   *_data hashes the numeric content at 12 sig figs -> PORTABLE across
    #     environments; this is the identity to cite when comparing runs made
    #     on different machines.
    dataset_sha_bytes = hashlib.sha256(
        "\n".join(sorted(idx.trajectory_sha256)).encode()).hexdigest()
    dataset_sha_data = hashlib.sha256(
        "\n".join(sorted(idx.trajectory_data_sha256)).encode()).hexdigest()
    (out_root / "dataset_manifest.json").write_text(json.dumps({
        "n_runs": len(idx), "conditions": list(conditions),
        "seeds": [int(s) for s in seeds],
        "dataset_sha256_parquet_bytes": dataset_sha_bytes,  # environment-specific
        "dataset_sha256_data": dataset_sha_data,            # portable
    }, indent=2))
    print(f"dataset: {len(idx)} runs | bytes {dataset_sha_bytes[:16]}... "
          f"| data {dataset_sha_data[:16]}...")
    return idx


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["train", "eval"], default="train")
    args = ap.parse_args()
    generate(CONDITIONS, SPLITS[args.split], ROOT / f"out/dataset/{args.split}")
