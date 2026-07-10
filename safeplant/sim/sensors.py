"""Measurement layer: sampling + noise, from a single seeded RNG.

Each signal has its own sample period; between samples the last measurement
is held (sample-and-hold), exactly as a DCS historian would show it. The
composition analyser is deliberately slow (1 min) relative to temperature.
"""
from __future__ import annotations

import numpy as np


class SensorSuite:
    def __init__(self, cfg: dict, dt: float, seed: int | None = None):
        self.dt = dt
        self.rng = np.random.default_rng(cfg.get("seed") if seed is None else seed)
        self.cfg = cfg
        self._held: dict[str, float] = {}
        self._steps_per: dict[str, int] = {
            name: max(1, round(float(c["period"]) / dt))
            for name, c in cfg.items() if isinstance(c, dict)
        }

    def _noise(self, name: str, true_value: float) -> float:
        c = self.cfg[name]
        if "sigma" in c:
            return self.rng.normal(0.0, float(c["sigma"]))
        return self.rng.normal(0.0, float(c["sigma_rel"]) * abs(true_value))

    def measure(self, k: int, true_values: dict[str, float]) -> dict[str, float]:
        """Return held measurements at step k; sample signals due this step."""
        out = {}
        for name, true_v in true_values.items():
            if name not in self._steps_per:
                out[name] = true_v  # unmodelled signal passes through
                continue
            if k % self._steps_per[name] == 0 or name not in self._held:
                self._held[name] = true_v + self._noise(name, true_v)
            out[name] = self._held[name]
        return out
