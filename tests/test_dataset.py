"""WEEK2_SPEC test 10: dataset index integrity on a micro-dataset."""
import json
import sys

import pandas as pd
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from generate_dataset import generate


def test_micro_dataset_integrity(tmp_path):
    idx = generate(["f5_freeze_early", "nominal_confounded"], [0, 1],
                   tmp_path, t_end=20.0)
    assert len(idx) == 4
    run_dirs = list((tmp_path / "runs").iterdir())
    assert len(run_dirs) == 4                          # index rows = runs on disk
    by_id = {d.name: d for d in run_dirs}
    for _, row in idx.iterrows():
        m = json.loads((by_id[row.run_id] / "manifest.json").read_text())
        assert m["trajectory_sha256"] == row.trajectory_sha256
        if row.condition == "nominal_confounded":
            assert m["fault"] is None and pd.isna(row.fault_id)
        else:
            assert m["fault"]["fault_id"] == row.fault_id == "F5"
            assert m["fault"]["onset_time"] == row.onset_time
    # both dataset identities present and well-formed
    manifest = json.loads((tmp_path / "dataset_manifest.json").read_text())
    assert manifest["n_runs"] == 4
    assert len(manifest["dataset_sha256_parquet_bytes"]) == 64
    assert len(manifest["dataset_sha256_data"]) == 64
    # the portable data hash must not equal the byte hash
    assert manifest["dataset_sha256_parquet_bytes"] != manifest["dataset_sha256_data"]
    # every row carries both per-run hashes
    assert idx.trajectory_sha256.notna().all()
    assert idx.trajectory_data_sha256.notna().all()
