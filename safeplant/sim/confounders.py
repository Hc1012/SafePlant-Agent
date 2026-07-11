"""Benign-disturbance schedule generator (WEEK2_SPEC section 3).

Seeded, serialized (one confounder active at a time), reverting steps on
T_f and C_Af. Uses its OWN RNG (schedule_seed), never the sensor RNG, so
fault-vs-nominal comparisons under identical confounders stay exact.

Bounds come from configs/confounders.yaml, locked by
scripts/calibrate_confounders.py — do not widen them without re-running
calibration.
"""
from __future__ import annotations

import numpy as np


def generate_schedule(cfg: dict, t_end: float, nominal: dict) -> list[dict]:
    """cfg keys: schedule_seed, mean_interval (min), hold (min, [lo, hi]),
    T_f_bounds (K, additive), C_Af_frac_bounds (fractional).
    Returns a sorted list of {t, param, value} events (each step reverts)."""
    rng = np.random.default_rng(int(cfg["schedule_seed"]))
    mean_interval = float(cfg.get("mean_interval", 25.0))
    hold_lo, hold_hi = (float(v) for v in cfg.get("hold", [10.0, 20.0]))
    tf_lo, tf_hi = (float(v) for v in cfg["T_f_bounds"])
    ca_lo, ca_hi = (float(v) for v in cfg["C_Af_frac_bounds"])

    events: list[dict] = []
    t = float(cfg.get("t_start", 5.0))
    while True:
        t += rng.exponential(mean_interval)
        hold = rng.uniform(hold_lo, hold_hi)
        if t + hold >= t_end - 1.0:
            break
        if rng.random() < 0.5:
            param = "T_f"
            value = nominal["T_f"] + rng.uniform(tf_lo, tf_hi)
            base = nominal["T_f"]
        else:
            param = "C_Af"
            value = nominal["C_Af"] * (1.0 + rng.uniform(ca_lo, ca_hi))
            base = nominal["C_Af"]
        events.append({"t": round(float(t), 4), "param": param,
                       "value": round(float(value), 6)})
        events.append({"t": round(float(t + hold), 4), "param": param,
                       "value": base})
        t += hold                       # serialized: revert before next event
    return events
