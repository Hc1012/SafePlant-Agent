"""Week 4: window labelling honesty + split/leakage integrity.
Dataset-dependent checks skip cleanly on a bare checkout."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from safeplant.diagnose.windows import (CLASSES, WINDOW, extract_windows,
                                        not_scorable_conditions, support_table,
                                        _split_of)

ROOT = Path("out/dataset/train")
needs_data = pytest.mark.skipif(
    not (ROOT / "index.parquet").exists(),
    reason="integration: needs out/dataset/train "
           "(run: python scripts/generate_dataset.py --split train)")


def test_split_logic_and_eval_sealed():
    assert [_split_of(s) for s in (0, 6)] == ["fit", "fit"]
    assert [_split_of(s) for s in (7, 9)] == ["val", "val"]
    assert _split_of(100) is None and _split_of(109) is None   # eval excluded


@needs_data
def test_f4_severe_is_not_scorable():
    W = extract_windows(ROOT)
    assert "f4_supply_severe" in not_scorable_conditions(W)
    assert not any(w.condition == "f4_supply_severe" for w in W)


@needs_data
def test_no_fault_window_crosses_its_trip_or_precedes_onset():
    idx = pd.read_parquet(ROOT / "index.parquet")
    meta = {r.run_id: (r.onset_time, r.trip_time) for _, r in idx.iterrows()}
    for w in extract_windows(ROOT):
        if w.fault_type == "nominal":
            continue
        onset, trip = meta[w.run_id]
        t_start = w.t0
        t_end = w.t0 + (WINDOW - 1) * 0.1
        assert t_start >= float(onset) - 1e-9           # fully post-onset
        if not pd.isna(trip):
            assert t_end < float(trip)                  # fully pre-trip


@needs_data
def test_nominal_windows_only_from_nominal_runs_incl_confounders():
    W = extract_windows(ROOT)
    for w in W:
        if w.label == "nominal":
            assert w.condition == "nominal_confounded"
        else:
            assert w.condition != "nominal_confounded"


@needs_data
def test_support_table_totals_and_disjoint_splits():
    W = extract_windows(ROOT)
    tab = support_table(W)
    assert (tab["fit"] + tab["val"] == tab["total"]).all()
    # a run (run_id) never contributes to both splits (seed-level split)
    by_run = {}
    for w in W:
        by_run.setdefault(w.run_id, set()).add(w.split)
    assert all(len(s) == 1 for s in by_run.values())
