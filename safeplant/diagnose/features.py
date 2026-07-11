"""Feature blocks (WEEK4_SPEC §2). Two blocks over the SAME windows:

  raw block (15)     : per observed signal (5) -> mean, std, slope
  residual block (16): per physics-residual channel (4: mass, reactor-energy,
                       jacket-energy, actuator) -> mean, std, slope, max-abs

The PRIMARY ablation (decision e) is raw  vs  raw+residual: the same raw block
is present in both models; the residual block is ADDED only in the second. A
residual-only block is provided for the optional secondary result.

Residuals are computed on the FULL run (one-step needs the predecessor sample)
with the Week-3 generator, then sliced per window, so window boundaries are
correct.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..detect.observation import load_observation
from ..detect.residuals import actuator_residual, process_residual
from ..models.cstr import PlantParams

RAW_CHANNELS = ["C_A_meas", "T_meas", "T_j_meas", "u_cmd", "q_c_meas"]
RESID_CHANNELS = ["r_mass", "r_reactor_E", "r_jacket_E", "r_actuator"]
RAW_FEATURES = [f"{c}_{s}" for c in RAW_CHANNELS for s in ("mean", "std", "slope")]
RESID_FEATURES = [f"{c}_{s}" for c in RESID_CHANNELS
                  for s in ("mean", "std", "slope", "maxabs")]

_P = PlantParams.from_yaml(Path("configs/plant_nominal.yaml"))


def _slope(y: np.ndarray) -> np.ndarray:
    """Least-squares slope of each column vs sample index (vectorized)."""
    n = y.shape[0]
    x = np.arange(n, dtype=float)
    x -= x.mean()
    denom = (x * x).sum()
    return (x[:, None] * (y - y.mean(axis=0))).sum(axis=0) / denom


def raw_features(sig: np.ndarray) -> np.ndarray:
    """sig: (W, 5) -> (15,) [mean,std,slope] per channel."""
    return np.concatenate([sig.mean(axis=0), sig.std(axis=0), _slope(sig)]
                          ).reshape(3, -1).T.reshape(-1)


def _resid_stats(seg: np.ndarray) -> np.ndarray:
    """seg: (W, 4) -> (16,) [mean,std,slope,maxabs] per channel."""
    return np.stack([seg.mean(axis=0), seg.std(axis=0), _slope(seg),
                     np.abs(seg).max(axis=0)], axis=1).reshape(-1)


def run_residual_matrix(split_root: Path, run_id: str) -> np.ndarray:
    """(n, 4) residual channels for a full run: mass, reactor-E, jacket-E, act."""
    df = load_observation(Path(split_root) / "runs" / run_id / "trajectory.parquet")
    proc = process_residual(df, _P)                 # (n, 3): C_A, T, T_j
    act = actuator_residual(df)                      # (n,)
    return np.column_stack([proc, act])


def build_feature_matrix(split_root, windows):
    """Returns (X_raw, X_resid, y, meta) aligned to `windows`.
    X_raw: (m,15), X_resid: (m,16), y: (m,) labels, meta: list of dicts."""
    split_root = Path(split_root)
    # cache residual matrices per run (residuals are a full-run computation)
    resid_cache: dict[str, np.ndarray] = {}
    Xr, Xres, y, meta = [], [], [], []
    for w in windows:
        Xr.append(raw_features(w.signals))
        if w.run_id not in resid_cache:
            resid_cache[w.run_id] = run_residual_matrix(split_root, w.run_id)
        seg = resid_cache[w.run_id][w.start_idx:w.start_idx + w.signals.shape[0]]
        Xres.append(_resid_stats(seg))
        y.append(w.label)
        meta.append({"condition": w.condition, "fault_type": w.fault_type,
                     "severity": w.severity, "seed": w.seed, "split": w.split})
    return (np.array(Xr), np.array(Xres), np.array(y), meta)
