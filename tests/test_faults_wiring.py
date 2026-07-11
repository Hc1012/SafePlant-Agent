"""WEEK2_SPEC tests 1-2: ground-truth wiring + determinism with faults."""
import yaml
from pathlib import Path

import numpy as np

from safeplant.run.scenario import run_scenario


def _write(tmp_path, name, sc):
    f = tmp_path / name
    f.write_text(yaml.safe_dump(sc))
    return f


def test_fault_manifest_and_active_column(tmp_path):
    sc = {"t_end": 20.0, "seed": 3,
          "fault": {"class": "AnalyserFreeze", "onset": 8.0, "severity": "early"}}
    r = run_scenario(_write(tmp_path, "f5.yaml", sc), out_root=tmp_path / "runs")
    m, df = r["manifest"]["fault"], r["df"]
    assert m == {"fault_id": "F5", "class": "AnalyserFreeze",
                 "onset_time": 8.0, "parameters": {}, "severity": "early"}
    fa = df.fault_active.to_numpy()
    onset_idx = int(round(8.0 / 0.1))
    assert not fa[:onset_idx].any()          # False strictly before onset
    assert fa[onset_idx:].all()              # flips at first step >= onset, latches


def test_nominal_has_null_fault_and_all_false(tmp_path):
    sc = {"t_end": 15.0, "seed": 3}
    r = run_scenario(_write(tmp_path, "nom.yaml", sc), out_root=tmp_path / "runs")
    assert r["manifest"]["fault"] is None
    assert not r["df"].fault_active.any()
    assert np.isnan(r["df"].fault_value).all()


def test_determinism_with_fault(tmp_path):
    """Same (config, seed) -> identical parquet SHA-256, F3 included."""
    sc = {"t_end": 30.0, "seed": 5,
          "confounders": {"schedule_seed": 42},
          "fault": {"class": "ValveStiction", "onset": 10.0,
                    "severity": "mild", "params": {"J": 20.0}}}
    f = _write(tmp_path, "f3.yaml", sc)
    h = [run_scenario(f, out_root=tmp_path / f"runs{i}")["manifest"]["trajectory_sha256"]
         for i in range(2)]
    assert h[0] == h[1]
