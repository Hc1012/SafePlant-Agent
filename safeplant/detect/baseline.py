"""Fit + calibrate the classical MSPC baseline under the locked leakage
discipline (WEEK3_SPEC §5): fit on nominal seeds 0-6, calibrate persistence
on 7-8, report FAR on seed 9. No fault run ever influences a threshold.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .dataset_access import (CAL_SEEDS, FAR_REPORT_SEEDS, FIT_SEEDS, runs_for)
from .mspc import MSPCModel
from .observation import load_observation, observation_matrix
from .rule import (FAR_BUDGET, PER_SAMPLE_PCT, calibrate_persistence,
                   gated_alarm)

NOMINAL = "nominal_confounded"


def _matrix(paths):
    return np.vstack([observation_matrix(load_observation(p)) for p in paths])


def fit_baseline(split_root: str | Path, var_threshold: float = 0.95) -> dict:
    """Returns the fitted model, calibrated persistence N, and the reported
    held-out FAR (seed 9), plus a per-statistic FAR breakdown."""
    split_root = Path(split_root)

    # --- fit on nominal 0-6 (fit split only) ---
    Zfit = _matrix(runs_for(split_root, NOMINAL, FIT_SEEDS))
    model = MSPCModel(var_threshold=var_threshold).fit(Zfit)
    T2f, SPEf = model.statistics(Zfit)
    model.set_limits(T2f, SPEf, PER_SAMPLE_PCT)   # per-sample limit a priori

    # --- calibrate persistence N on nominal 7-8 (no fault data) ---
    cal_stats = [model.statistics(observation_matrix(load_observation(p)))
                 for p in runs_for(split_root, NOMINAL, CAL_SEEDS)]
    N = calibrate_persistence(cal_stats, model.T2_limit_, model.SPE_limit_,
                              FAR_BUDGET)

    # --- report FAR on held-out nominal seed 9 (report only) ---
    fl = tot = t2fl = spefl = 0
    for p in runs_for(split_root, NOMINAL, FAR_REPORT_SEEDS):
        T2, SPE = model.statistics(observation_matrix(load_observation(p)))
        u, a2, aspe = gated_alarm(T2, SPE, model.T2_limit_, model.SPE_limit_, N)
        fl += int(u.sum()); tot += len(u)
        t2fl += int(a2.sum()); spefl += int(aspe.sum())

    return {
        "model": model, "persistence_N": N,
        "far_report_seed": FAR_REPORT_SEEDS,
        "far_union": fl / tot,
        "far_T2": t2fl / tot, "far_SPE": spefl / tot,
        "far_budget": FAR_BUDGET,
        "far_within_budget": (fl / tot) <= FAR_BUDGET,
    }
