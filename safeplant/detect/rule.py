"""Persistence gate + trip truncation + threshold calibration (WEEK3_SPEC §4-5).

Scoring is ALWAYS truncated at the trip: only samples with t < trip_time count.
Post-trip shutdown samples never count as detection (the slam to cold shutdown
would flatter any detector and reflects the interlock acting, not a catch).
"""
from __future__ import annotations

import numpy as np

# Frozen per-sample limit percentile (set a priori, NOT tuned on faults).
# The persistence gate (N) does the false-alarm-rate control; a loose
# per-sample limit keeps sensitivity to sustained departures.
PER_SAMPLE_PCT = 95.0
FAR_BUDGET = 0.01          # <= 1% gated per-window false-alarm rate


def pre_trip_mask(t: np.ndarray, trip_time: float | None) -> np.ndarray:
    """True for samples that count toward scoring (strictly before any trip)."""
    t = np.asarray(t, dtype=float)
    if trip_time is None:
        return np.ones_like(t, dtype=bool)
    return t < float(trip_time)


def persistence_alarm(exceed: np.ndarray, N: int) -> np.ndarray:
    """alarm[k] True iff the last N samples (inclusive) all exceeded the limit."""
    exceed = np.asarray(exceed, dtype=bool)
    if N <= 1:
        return exceed.copy()
    run = np.zeros(len(exceed), dtype=int)
    c = 0
    for i, e in enumerate(exceed):
        c = c + 1 if e else 0
        run[i] = c
    return run >= N


def gated_alarm(T2, SPE, T2_lim, SPE_lim, N):
    """Union detector: fire if EITHER statistic persists N samples."""
    a_t2 = persistence_alarm(np.asarray(T2) > T2_lim, N)
    a_spe = persistence_alarm(np.asarray(SPE) > SPE_lim, N)
    return a_t2 | a_spe, a_t2, a_spe


def calibrate_persistence(cal_stats, T2_lim, SPE_lim,
                          far_budget=FAR_BUDGET, n_max=60) -> int:
    """Smallest N such that the union gated FAR over calibration-nominal samples
    is <= far_budget. cal_stats: list of (T2, SPE) arrays, one per nominal run.
    Uses full (untruncated) nominal runs — nominal never trips."""
    for N in range(1, n_max + 1):
        flagged = total = 0
        for T2, SPE in cal_stats:
            union, _, _ = gated_alarm(T2, SPE, T2_lim, SPE_lim, N)
            flagged += int(union.sum())
            total += len(union)
        if total and flagged / total <= far_budget:
            return N
    return n_max
