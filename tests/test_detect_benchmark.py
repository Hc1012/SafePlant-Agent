"""Week 3 Part C tests: benchmark-output INTEGRITY (shape, FAR-alongside, fixed
beats-trip metric, trip truncation, reproducibility). No real-catch assertions
(correction 1). Uses the real train dataset but checks structure, not catches."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from safeplant.detect.benchmark import score
from safeplant.detect.dataset_access import trip_time_for, runs_for
from safeplant.detect.observation import load_observation

ROOT = Path("out/dataset/train")

# Dataset-dependent integration tests: skip cleanly on a fresh clone where the
# dataset has not been generated yet (run scripts/generate_dataset.py --split
# train). This keeps the core unit suite green from a bare checkout.
pytestmark = pytest.mark.skipif(
    not (ROOT / "index.parquet").exists(),
    reason="integration: needs out/dataset/train "
           "(run: python scripts/generate_dataset.py --split train)")

CONDS = ["f4_supply_severe", "f3_stiction_severe", "f5_freeze_early",
         "f1_drift_mild"]   # trip / stochastic-trip / non-trip mix


@pytest.fixture(scope="module")
def scored():
    return score(ROOT, CONDS)


def test_table_shape_and_columns(scored):
    table, _ = scored
    assert set(table.method.unique()) == {
        "T2", "SPE", "process_residual", "actuator_residual", "union_all"}
    assert len(table) == len(CONDS) * 5
    for col in ("far_seed9", "detect_rate", "median_latency_min",
                "beats_trip", "n_trip_runs"):
        assert col in table.columns

def test_far_reported_alongside_every_row(scored):
    """Every detection row carries its held-out FAR so a rate is never read as
    a clean catch."""
    table, _ = scored
    assert table.far_seed9.notna().all()
    assert (table.far_seed9 >= 0).all()

def test_beats_trip_metric_semantics(scored):
    """N/A for non-trip conditions; denominator == actual tripping runs for
    conditions that trip (incl. stochastic F3 severe)."""
    table, _ = scored
    for _, row in table.iterrows():
        if row.n_trip_runs == 0:
            assert row.beats_trip == "N/A"          # f1_drift_mild, f5_freeze_early
        else:
            num, den = map(int, row.beats_trip.split("/"))
            assert den == row.n_trip_runs            # denominator = tripping runs
            assert 0 <= num <= den

def test_stochastic_f3_denominator_is_three(scored):
    table, _ = scored
    f3 = table[table.condition == "f3_stiction_severe"]
    assert (f3.n_trip_runs == 3).all()               # 3/10 trip (Week-2 finding)
    for bt in f3.beats_trip:
        assert bt.endswith("/3")

def test_scoring_truncates_at_trip():
    """No sample at or after the trip may be eligible for detection."""
    from safeplant.detect.rule import pre_trip_mask
    path = runs_for(ROOT, "f4_supply_severe", [0])[0]
    df = load_observation(path)
    tt = trip_time_for(ROOT, path)
    assert tt is not None
    mask = pre_trip_mask(df.t.to_numpy(float), tt)
    assert not (df.t.to_numpy(float)[mask] >= tt).any()

def test_results_hash_reproducible():
    (_, p1) = score(ROOT, CONDS)
    (_, p2) = score(ROOT, CONDS)
    assert p1["results_sha256"] == p2["results_sha256"]
    assert p1["mspc_model_hash"] == p2["mspc_model_hash"]


def test_paired_columns_present_and_subset(scored):
    """Paired columns exist and fault-only is a subset of raw detection."""
    table, _ = scored
    for col in ("matched_nominal_alarm", "fault_only", "fault_earlier",
                "fault_advantage"):
        assert col in table.columns
    def frac(x):
        a, b = map(int, x.split("/")); return a / b
    for _, row in table.iterrows():
        assert frac(row.fault_only) <= frac(row.detect_rate)   # fault-only ⊆ detected


def test_f4_severe_is_the_clean_paired_win(scored):
    """Regression guard on the kept Week-3 result: on F4 severe the actuator
    residual's fault-only rate beats MSPC's, which cannot fire before the trip."""
    table, _ = scored
    def frac(x):
        a, b = map(int, x.split("/")); return a / b
    f4 = table[table.condition == "f4_supply_severe"]
    act = frac(f4[f4.method == "actuator_residual"].fault_only.iloc[0])
    t2 = frac(f4[f4.method == "T2"].fault_only.iloc[0])
    spe = frac(f4[f4.method == "SPE"].fault_only.iloc[0])
    assert act >= 0.8 and act > t2 and act > spe          # residual wins the fast fault


def test_far_is_measured_and_reported_not_budget_gated():
    """DoD deviation (D12): we assert FAR is MEASURED and REPORTED correctly,
    NOT that every method passes 1%. The MSPC held-out FAR is over budget and
    that is the documented, honest finding."""
    from safeplant.detect.baseline import fit_baseline
    from safeplant.detect.rule import FAR_BUDGET
    r = fit_baseline(ROOT)
    # the within-budget flag must correctly reflect the measured value, whatever it is
    assert r["far_within_budget"] == (r["far_union"] <= FAR_BUDGET)
    # and the known, documented reality: MSPC does NOT meet the 1% budget
    assert r["far_union"] > FAR_BUDGET      # 4.0% — registered as D12, not a failure
