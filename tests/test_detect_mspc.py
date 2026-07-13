"""Week 3 Part A tests: MSPC machinery correctness on SYNTHETIC signals with
known answers, plus observation-contract and leakage-guard integrity.

Per correction 1, NO test here asserts a catch on the real faults — a genuine
miss is a reported finding, not a build failure. Detector correctness is
established on constructed inputs; real-fault results live in DESIGN.md.
"""
from pathlib import Path

import numpy as np
import pytest

from safeplant.detect.mspc import MSPCModel
from safeplant.detect.observation import OBSERVED, load_observation
from safeplant.detect.rule import persistence_alarm, pre_trip_mask
from safeplant.detect.dataset_access import (CAL_SEEDS, FAR_REPORT_SEEDS,
                                             FIT_SEEDS)


def _synthetic_correlated(n=6000, seed=0):
    """Two tightly-coupled channels (near-duplicate) + three independent.
    The coupled pair's difference direction has ~zero variance -> it is the
    SPE residual subspace, so a correlation-violating sample must spike SPE."""
    rng = np.random.default_rng(seed)
    a = rng.normal(0, 1, n)
    return np.column_stack([
        a + 0.01 * rng.normal(size=n),
        a + 0.01 * rng.normal(size=n),
        rng.normal(0, 1, n),
        rng.normal(0, 1, n),
        rng.normal(0, 1, n),
    ])


# ---- synthetic detector sanity -----------------------------------------
def test_pure_noise_exceedance_matches_percentile():
    """Limit at the 95th percentile -> ~5% per-sample exceedance on held-out
    noise from the same distribution (the limit behaves as a percentile)."""
    rng = np.random.default_rng(1)
    Zfit = rng.normal(0, 1, (8000, 5))
    m = MSPCModel().fit(Zfit)
    T2f, SPEf = m.statistics(Zfit)
    m.set_limits(T2f, SPEf, 95.0)
    Ztest = rng.normal(0, 1, (8000, 5))
    T2, SPE = m.statistics(Ztest)
    exc = ((T2 > m.T2_limit_) | (SPE > m.SPE_limit_)).mean()
    assert 0.03 < exc < 0.12          # ~2x 5% for the union, no runaway

def test_correlation_break_spikes_spe_not_t2():
    m = MSPCModel().fit(_synthetic_correlated())
    T2f, SPEf = m.statistics(_synthetic_correlated(seed=99))
    m.set_limits(T2f, SPEf, 99.0)
    # a sample that BREAKS the ch0~ch1 tie (correct magnitudes, wrong structure)
    broken = np.array([[0.0, 5.0, 0.0, 0.0, 0.0]])
    T2b, SPEb = m.statistics(broken)
    assert SPEb[0] > 10 * m.SPE_limit_        # SPE catches broken correlation

def test_magnitude_excursion_raises_t2():
    m = MSPCModel().fit(_synthetic_correlated())
    T2f, SPEf = m.statistics(_synthetic_correlated(seed=7))
    m.set_limits(T2f, SPEf, 99.0)
    # large but STRUCTURALLY-VALID excursion along the shared factor
    big = np.array([[8.0, 8.0, 0.0, 0.0, 0.0]])
    T2b, SPEb = m.statistics(big)
    assert T2b[0] > m.T2_limit_               # T2 sees the magnitude
    assert SPEb[0] < 10 * m.SPE_limit_        # correlation intact -> SPE modest

def test_persistence_gate_requires_consecutive():
    exceed = np.array([1, 1, 0, 1, 1, 1, 1, 0], dtype=bool)
    a3 = persistence_alarm(exceed, N=3)
    # first fires at index 5 (samples 3,4,5 make the first run of 3)
    assert not a3[:5].any() and a3[5] and a3[6] and not a3[7]
    assert np.array_equal(persistence_alarm(exceed, N=1), exceed)

def test_trip_truncation_excludes_post_trip():
    t = np.arange(0, 10, 0.1)
    mask = pre_trip_mask(t, trip_time=5.0)
    assert mask[t < 5.0].all() and not mask[t >= 5.0].any()
    assert pre_trip_mask(t, None).all()       # no trip -> everything counts


# ---- integrity: contract, determinism, component rule, leakage ----------
@pytest.mark.skipif(not Path("out/dataset/train/index.parquet").exists(),
                    reason="integration: needs out/dataset/train")
def test_observation_contract_hides_true_state(tmp_path):
    """The detector's view must EXCLUDE true state and the hidden applied flow
    so it cannot structurally cheat."""
    from pathlib import Path as P
    root = P("out/dataset/train")
    parq = next(root.glob("runs/*/trajectory.parquet"))
    view = load_observation(parq)
    assert list(view.columns) == ["t"] + OBSERVED + ["tripped"]
    for hidden in ("C_A", "T", "T_j", "q_c_applied", "dTdt_true", "fault_active"):
        assert hidden not in view.columns

def test_component_rule_is_frozen_95():
    """Retained k is exactly the smallest reaching >=95% variance (whatever
    that is), not a tuned number."""
    m = MSPCModel(var_threshold=0.95).fit(_synthetic_correlated())
    cum = np.cumsum(m.eigvals_) / m.eigvals_.sum()
    assert m.k_ == int(np.searchsorted(cum, 0.95) + 1)

def test_model_hash_deterministic():
    Z = _synthetic_correlated()
    assert MSPCModel().fit(Z).model_hash() == MSPCModel().fit(Z).model_hash()

def test_leakage_split_is_disjoint_and_eval_reveal_is_registered():
    all_seeds = FIT_SEEDS + CAL_SEEDS + FAR_REPORT_SEEDS
    assert len(all_seeds) == len(set(all_seeds))          # no seed reused
    assert set(FIT_SEEDS).isdisjoint(CAL_SEEDS)
    assert set(CAL_SEEDS).isdisjoint(FAR_REPORT_SEEDS)
    assert all(s < 100 for s in all_seeds)                # fitting never uses eval

    eval_root = Path("out/dataset/eval")
    if eval_root.exists():
        # A release checkout may contain the once-revealed final split. Its
        # existence is legitimate only when the sealed-eval audit is complete.
        assert Path("results/final/reveal_started.json").exists()
        manifest = Path("results/final/release_manifest.json")
        assert manifest.exists()
        import json
        assert json.loads(manifest.read_text())["status"] == "complete"
