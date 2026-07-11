"""The detector's observation contract (WEEK3_SPEC §1).

The detector sees ONLY what a DCS historian exposes: five noisy/commanded
signals. It never sees true state, the hidden true applied flow
(`q_c_applied`), ground truth, or interlock internals. `q_c_meas` is the
NOISY flow-meter readback (decision a), not the exact applied flow.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

# Frozen observation vector — order matters and is part of the model identity.
OBSERVED = ["C_A_meas", "T_meas", "T_j_meas", "u_cmd", "q_c_meas"]


def load_observation(parquet_path: str | Path) -> pd.DataFrame:
    """Return the observed columns plus `t` and `tripped` (for trip truncation).
    Deliberately drops true-state and hidden columns so a detector physically
    cannot cheat by reading them."""
    df = pd.read_parquet(parquet_path)
    keep = ["t"] + OBSERVED + ["tripped"]
    return df[keep].copy()


def observation_matrix(df: pd.DataFrame):
    """(n_samples, 5) float array in the frozen OBSERVED order."""
    return df[OBSERVED].to_numpy(dtype=float)
