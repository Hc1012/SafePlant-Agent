"""Deterministic window -> prompt-text renderer (WEEK5_SPEC §2, decision a).

Matched to the Week-4 summary-statistic features: raw vs raw+residual. The raw
section is byte-identical in both conditions; only the residual section is added
for raw+residual. Formatting is fixed (no locale/float drift) so the same window
always yields the same text.
"""
from __future__ import annotations

import numpy as np

from ..detect.observation import OBSERVED
from ..diagnose.features import _slope

# (label, unit) per observed signal, fixed order == OBSERVED
_RAW_LABELS = [
    ("Reactor concentration C_A", "mol/L"),
    ("Reactor temperature T", "K"),
    ("Jacket temperature T_j", "K"),
    ("Controller coolant command u_cmd", "L/min"),
    ("Measured coolant flow q_c", "L/min"),
]
_RESID_LABELS = [
    "Mass-balance residual (C_A)",
    "Reactor energy-balance residual (T)",
    "Jacket energy-balance residual (T_j)",
    "Actuator residual (command minus delivered flow)",
]
_SAMPLES_PER_MIN = 10.0


def _fmt(v: float) -> str:
    """Fixed 4-significant-figure formatting, sign-stable."""
    return f"{v:.4g}"


def render_raw_section(signals: np.ndarray) -> str:
    """signals: (W, 5) -> the raw summary text block (identical across conditions)."""
    mean = signals.mean(axis=0)
    std = signals.std(axis=0)
    slope_per_min = _slope(signals) * _SAMPLES_PER_MIN
    lines = ["5-minute operating window (50 samples at 6 s). Per-signal summary:"]
    for i, (lab, unit) in enumerate(_RAW_LABELS):
        lines.append(
            f"- {lab} [{unit}]: mean {_fmt(mean[i])}, std {_fmt(std[i])}, "
            f"trend {_fmt(slope_per_min[i])}/min")
    return "\n".join(lines)


def render_residual_section(resid_seg: np.ndarray) -> str:
    """resid_seg: (W, 4) [mass, reactor_E, jacket_E, actuator] -> residual block."""
    mean = resid_seg.mean(axis=0)
    std = resid_seg.std(axis=0)
    slope_per_min = _slope(resid_seg) * _SAMPLES_PER_MIN
    maxabs = np.abs(resid_seg).max(axis=0)
    lines = ["Physics residuals (measurement minus one-step first-principles "
             "prediction; ~0 in healthy operation):"]
    for i, lab in enumerate(_RESID_LABELS):
        lines.append(
            f"- {lab}: mean {_fmt(mean[i])}, std {_fmt(std[i])}, "
            f"trend {_fmt(slope_per_min[i])}/min, max|.| {_fmt(maxabs[i])}")
    return "\n".join(lines)


def render_window(signals: np.ndarray, resid_seg: np.ndarray | None,
                  condition: str) -> str:
    """condition: 'raw' or 'raw+residual'. Raw section identical in both."""
    text = render_raw_section(signals)
    if condition == "raw+residual":
        if resid_seg is None:
            raise ValueError("raw+residual requires residual segment")
        text = text + "\n\n" + render_residual_section(resid_seg)
    elif condition != "raw":
        raise ValueError(f"unknown condition {condition!r}")
    return text
