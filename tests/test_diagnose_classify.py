"""Week 4: feature-extraction integrity + classifier SYNTHETIC sanity + ablation
reproducibility. No real-fault accuracy is enforced (predictions are reported,
not tested)."""
from pathlib import Path

import numpy as np
import pytest
from sklearn.metrics import f1_score

from safeplant.diagnose.features import (RAW_FEATURES, RESID_FEATURES,
                                         raw_features, _resid_stats)
from safeplant.diagnose.classify import _logreg, _rf

ROOT = Path("out/dataset/train")
needs_data = pytest.mark.skipif(
    not (ROOT / "index.parquet").exists(), reason="integration: needs out/dataset/train")


# ---- feature integrity (synthetic) -------------------------------------
def test_feature_block_dimensions_and_no_nan():
    rng = np.random.default_rng(0)
    win = rng.normal(size=(50, 5))
    assert raw_features(win).shape == (15,) == (len(RAW_FEATURES),)
    seg = rng.normal(size=(50, 4))
    assert _resid_stats(seg).shape == (16,) == (len(RESID_FEATURES),)
    assert not np.isnan(raw_features(win)).any()

def test_slope_feature_recovers_known_ramp():
    ramp = np.zeros((50, 5)); ramp[:, 0] = 2.0 * np.arange(50)  # slope 2 in ch0
    feats = raw_features(ramp)
    assert abs(feats[RAW_FEATURES.index("C_A_meas_slope")] - 2.0) < 1e-6

def test_features_deterministic():
    rng = np.random.default_rng(1); win = rng.normal(size=(50, 5))
    assert np.array_equal(raw_features(win), raw_features(win))


# ---- classifier machinery (synthetic) ----------------------------------
_CENTERS = np.random.default_rng(42).normal(scale=6.0, size=(4, 15))

def _separable(n=150, seed=0):
    """Four well-separated Gaussian blobs in 15-D (shared centers, per-draw noise)."""
    rng = np.random.default_rng(seed)
    X = np.vstack([c + rng.normal(size=(n, 15)) for c in _CENTERS])
    y = np.repeat([f"c{i}" for i in range(4)], n)
    return X, y

def test_models_discriminate_separable_data():
    X, y = _separable(seed=0); Xt, yt = _separable(seed=1)
    for mk in (_logreg, _rf):
        clf = mk().fit(X, y)
        assert f1_score(yt, clf.predict(Xt), average="macro") > 0.9

def test_models_at_chance_on_noise_labels():
    rng = np.random.default_rng(2)
    X = rng.normal(size=(400, 15))
    y = rng.integers(0, 4, 400).astype(str)
    Xt = rng.normal(size=(400, 15)); yt = rng.integers(0, 4, 400).astype(str)
    clf = _logreg().fit(X, y)
    assert f1_score(yt, clf.predict(Xt), average="macro") < 0.4   # ~chance (0.25)


# ---- ablation output integrity (dataset-dependent) ---------------------
@needs_data
def test_ablation_structure_and_reproducible():
    from safeplant.diagnose.windows import extract_windows
    from safeplant.diagnose.features import build_feature_matrix
    from safeplant.diagnose.classify import run_ablation
    W = extract_windows(ROOT)
    Xr, Xres, y, meta = build_feature_matrix(ROOT, W)
    t1, d1 = run_ablation(Xr, Xres, y, meta)
    t2, d2 = run_ablation(Xr, Xres, y, meta)
    assert d1["results_sha256"] == d2["results_sha256"]           # deterministic
    assert set(t1.features) == {"raw", "raw+residual", "residual_only"}
    assert d1["not_scorable"] == ["f4_supply_severe"]
    # raw+residual uses exactly raw(15)+residual(16) features
    n = t1[t1.features == "raw+residual"].n_features.iloc[0]
    assert n == 31
