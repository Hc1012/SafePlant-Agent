"""Independent safety interlock (trip system).

Design rules, in order of importance:
1. Acts on TRUE plant state, not measurements — it is a separate protection
   layer, deliberately unaffected by sensor faults or controller behaviour.
2. Latching: once tripped, stays tripped for the remainder of the run.
3. Action on trip: coolant command to maximum AVAILABLE flow, feed cut
   (q -> 0). "Available" matters: during a coolant supply loss the interlock
   cannot conjure flow that the utility no longer provides.

The interlock never reads the controller and the controller never reads the
interlock; the integrator gives the interlock's command absolute priority.
"""
from __future__ import annotations

from .envelope import EnvelopeLimits


class Interlock:
    def __init__(self, lim: EnvelopeLimits, dt: float, enabled: bool = True):
        self.lim = lim
        self.dt = dt
        self.enabled = enabled
        self.tripped = False
        self.trip_time: float | None = None
        self.trip_cause: str | None = None
        self._rate_run = 0.0  # consecutive minutes above the rate limit

    def update(self, t: float, T_true: float, dTdt_true: float) -> bool:
        """Advance one step; returns current trip state."""
        if not self.enabled or self.tripped:
            return self.tripped

        if dTdt_true >= self.lim.trip_dTdt_high:
            self._rate_run += self.dt
        else:
            self._rate_run = 0.0

        if T_true >= self.lim.trip_T_high:
            self.tripped, self.trip_time, self.trip_cause = True, t, "T_high"
        elif self._rate_run >= self.lim.trip_dTdt_sustain:
            self.tripped, self.trip_time, self.trip_cause = True, t, "dTdt_sustained"
        return self.tripped

    def action(self, q_c_available_max: float) -> tuple[float, float]:
        """Returns (q_c_command, feed_factor). feed_factor 0.0 = feed cut."""
        return q_c_available_max, 0.0
