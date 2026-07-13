"""Window extraction + HONEST labelling (WEEK4_SPEC §1).

Carries the Week-3 constraints as hard rules:
  - confounded-nominal is its own class (a benign confounder is NOT a fault);
  - pre-trip only (post-trip shutdown windows are dropped);
  - windows straddling onset or trip are dropped (ambiguous transitions);
  - fault windows come only from post-onset, pre-trip spans of fault runs;
  - `nominal` windows come only from nominal_confounded runs (a fault run's
    pre-onset span is dropped, not relabelled).

Fault-TYPE classes (mild + severe pooled): F1..F5. Severity is retained as
metadata so recall can be reported by mild/severe (WEEK4_SPEC decision b) —
a strong severe case must not hide weak mild performance.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ..detect.observation import OBSERVED, load_observation

WINDOW = 50          # samples = 5.0 min at dt_control 0.1
CLASSES = ["nominal", "F1", "F2", "F3", "F4", "F5"]

# condition stem -> (fault_type, severity)
_TYPE = {
    "nominal_confounded": ("nominal", "nominal"),
    "f1_drift_mild": ("F1", "mild"), "f1_drift_severe": ("F1", "severe"),
    "f2_fouling_mild": ("F2", "mild"), "f2_fouling_severe": ("F2", "severe"),
    "f3_stiction_mild": ("F3", "mild"), "f3_stiction_severe": ("F3", "severe"),
    "f4_supply_mild": ("F4", "mild"), "f4_supply_severe": ("F4", "severe"),
    "f5_freeze_early": ("F5", "early"), "f5_freeze_late": ("F5", "late"),
}


@dataclass
class Window:
    run_id: str
    condition: str
    fault_type: str          # class label
    severity: str            # mild/severe/early/late/nominal (metadata)
    seed: int
    split: str               # "fit" (0-6) or "val" (7-9)
    start_idx: int
    label: str               # == fault_type for kept windows
    signals: np.ndarray      # (WINDOW, 5) observed signals
    t0: float


def _split_of(seed: int, include_eval: bool = False) -> str | None:
    if 0 <= seed <= 6:
        return "fit"
    if 7 <= seed <= 9:
        return "val"
    if include_eval and 100 <= seed <= 109:
        return "eval"
    return None              # eval stays excluded unless explicitly revealed


def extract_windows(split_root: str | Path, include_eval: bool = False) -> list[Window]:
    split_root = Path(split_root)
    idx = pd.read_parquet(split_root / "index.parquet")
    out: list[Window] = []
    for _, row in idx.iterrows():
        split = _split_of(int(row.seed), include_eval=include_eval)
        if split is None:
            continue
        ftype, sev = _TYPE[row.condition]
        onset = None if pd.isna(row.onset_time) else float(row.onset_time)
        trip = None if pd.isna(row.trip_time) else float(row.trip_time)
        df = load_observation(split_root / "runs" / row.run_id / "trajectory.parquet")
        t = df.t.to_numpy(float)
        sig = df[OBSERVED].to_numpy(float)
        n = len(t)
        for a in range(0, n - WINDOW + 1, WINDOW):     # non-overlapping tiling
            b = a + WINDOW
            t_start, t_end = t[a], t[b - 1]
            if ftype == "nominal":
                label = "nominal"                       # incl. confounder spans
            else:
                # eligible fault window: fully post-onset AND fully pre-trip
                fully_post_onset = onset is not None and t_start >= onset
                fully_pre_trip = (trip is None) or (t_end < trip)
                if not (fully_post_onset and fully_pre_trip):
                    continue                            # drop pre-onset/straddle/post-trip
                label = ftype
            out.append(Window(
                run_id=row.run_id, condition=row.condition, fault_type=ftype,
                severity=sev, seed=int(row.seed), split=split, start_idx=a,
                label=label, signals=sig[a:b], t0=float(t_start)))
    return out


def support_table(windows: list[Window]) -> pd.DataFrame:
    """Eligible-window counts by condition, severity, and split — emitted and
    verified BEFORE any classifier is fit (WEEK4_SPEC decision b)."""
    rows = [{"condition": w.condition, "fault_type": w.fault_type,
             "severity": w.severity, "split": w.split} for w in windows]
    df = pd.DataFrame(rows)
    piv = (df.groupby(["fault_type", "severity", "condition", "split"])
           .size().unstack("split", fill_value=0).reset_index())
    for c in ("fit", "val"):
        if c not in piv.columns:
            piv[c] = 0
    piv["total"] = piv["fit"] + piv["val"]
    return piv.sort_values(["fault_type", "severity"]).reset_index(drop=True)


def not_scorable_conditions(windows: list[Window]) -> list[str]:
    """Fault conditions with ZERO eligible windows — reported as NOT SCORABLE
    (e.g. F4 severe: the interlock trips before a complete 5-min window)."""
    have = {w.condition for w in windows}
    return sorted(c for c, (ft, _) in _TYPE.items()
                  if ft != "nominal" and c not in have)
