"""Locate run trajectories by (condition, seed) from the frozen train index.
Enforces the fit/calibration/report split so leakage is structural, not
manual (WEEK3_SPEC §5)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

# Locked nominal train split (decision c).
FIT_SEEDS = [0, 1, 2, 3, 4, 5, 6]
CAL_SEEDS = [7, 8]
FAR_REPORT_SEEDS = [9]


def _index(split_root: Path) -> pd.DataFrame:
    return pd.read_parquet(split_root / "index.parquet")


def runs_for(split_root: Path, condition: str, seeds) -> list[Path]:
    idx = _index(split_root)
    sel = idx[(idx.condition == condition) & (idx.seed.isin(list(seeds)))]
    return [split_root / "runs" / rid / "trajectory.parquet"
            for rid in sel.sort_values("seed").run_id]


def trip_time_for(split_root: Path, parquet_path: Path) -> float | None:
    """Trip time (min) for a run, or None. Read from the index by run_id."""
    run_id = Path(parquet_path).parent.name
    idx = _index(split_root)
    row = idx[idx.run_id == run_id]
    if row.empty:
        return None
    tt = row.trip_time.iloc[0]
    return None if pd.isna(tt) else float(tt)
