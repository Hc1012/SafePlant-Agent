"""Two-tier safe operating envelope: alarm limits and trip limits.

The checker is a pure function over logged trajectories — it never mutates
anything. The interlock (safety/interlock.py) enforces trip limits online;
this module is the single source of truth for what the limits ARE.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml


@dataclass(frozen=True)
class EnvelopeLimits:
    trip_T_high: float
    trip_dTdt_high: float
    trip_dTdt_sustain: float
    alarm_T_high: float
    alarm_T_low: float
    alarm_CA_low: float
    alarm_CA_high: float
    alarm_Tj_high: float
    alarm_qc_sat_frac: float
    alarm_qc_sat_time: float

    @classmethod
    def from_yaml(cls, path: str | Path) -> "EnvelopeLimits":
        raw = yaml.safe_load(Path(path).read_text())
        t, a = raw["trip"], raw["alarm"]
        return cls(
            trip_T_high=float(t["T_high"]),
            trip_dTdt_high=float(t["dTdt_high"]),
            trip_dTdt_sustain=float(t["dTdt_sustain"]),
            alarm_T_high=float(a["T_high"]),
            alarm_T_low=float(a["T_low"]),
            alarm_CA_low=float(a["C_A_low"]),
            alarm_CA_high=float(a["C_A_high"]),
            alarm_Tj_high=float(a["T_j_high"]),
            alarm_qc_sat_frac=float(a["q_c_sat_frac"]),
            alarm_qc_sat_time=float(a["q_c_sat_time"]),
        )


def check_trajectory(t: np.ndarray, T: np.ndarray, C_A: np.ndarray,
                     T_j: np.ndarray, dTdt: np.ndarray, q_c: np.ndarray,
                     q_c_max: float, lim: EnvelopeLimits) -> dict:
    """Evaluate a logged run against the envelope. Returns flags + first times."""
    dt = float(t[1] - t[0]) if len(t) > 1 else 0.0

    def first_time(mask: np.ndarray) -> float | None:
        idx = np.flatnonzero(mask)
        return float(t[idx[0]]) if idx.size else None

    def sustained(mask: np.ndarray, hold: float) -> np.ndarray:
        need = max(1, round(hold / dt)) if dt > 0 else 1
        out = np.zeros_like(mask)
        run = 0
        for i, m in enumerate(mask):
            run = run + 1 if m else 0
            if run >= need:
                out[i] = True
        return out

    trip_T = T >= lim.trip_T_high
    trip_rate = sustained(dTdt >= lim.trip_dTdt_high, lim.trip_dTdt_sustain)
    qc_sat = sustained(q_c >= lim.alarm_qc_sat_frac * q_c_max,
                       lim.alarm_qc_sat_time)

    return {
        "trip_T_violated": bool(trip_T.any()),
        "trip_T_first": first_time(trip_T),
        "trip_rate_violated": bool(trip_rate.any()),
        "trip_rate_first": first_time(trip_rate),
        "any_trip_violated": bool(trip_T.any() or trip_rate.any()),
        "alarm_T_high_first": first_time(T >= lim.alarm_T_high),
        "alarm_T_low_first": first_time(T <= lim.alarm_T_low),
        "alarm_quality_first": first_time((C_A < lim.alarm_CA_low) |
                                          (C_A > lim.alarm_CA_high)),
        "alarm_Tj_high_first": first_time(T_j >= lim.alarm_Tj_high),
        "alarm_qc_saturation_first": first_time(qc_sat),
        "T_peak": float(T.max()),
        "T_final": float(T[-1]),
    }
