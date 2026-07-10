"""PI temperature controller, velocity-free positional form with anti-windup.

Sign convention (WEEK1_SPEC section 5): e = T_sp - T and dT/dq_c < 0, so
Kc is NEGATIVE — temperature above setpoint gives negative error and
(Kc * e) > 0, i.e. more coolant. Anti-windup is conditional integration:
the integral state freezes whenever the MV is saturated AND the error would
push it further into saturation.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class PIController:
    Kc: float          # (L/min)/K, negative
    tau_I: float       # min
    u_bias: float      # L/min
    T_sp: float        # K
    u_min: float       # L/min
    u_max: float       # L/min
    dt: float          # min
    T_filter_tau: float = 0.0  # min; first-order PV filter (0 = off)

    def __post_init__(self):
        self._integral = 0.0  # integral of error, K*min
        self._T_filt: float | None = None

    def reset(self):
        self._integral = 0.0
        self._T_filt = None

    def step(self, T_meas: float) -> float:
        if self.T_filter_tau > 0:
            if self._T_filt is None:
                self._T_filt = T_meas
            a = self.dt / (self.T_filter_tau + self.dt)
            self._T_filt += a * (T_meas - self._T_filt)
            T_meas = self._T_filt
        e = self.T_sp - T_meas
        u_unclamped = (self.u_bias + self.Kc * e
                       + (self.Kc / self.tau_I) * (self._integral + e * self.dt))
        saturated_hi = u_unclamped > self.u_max
        saturated_lo = u_unclamped < self.u_min
        # conditional integration: only accumulate when not driving deeper
        # into a limit. Kc < 0 flips the usual sign logic — reason it through
        # the actual MV direction rather than the error sign.
        drives_deeper = ((saturated_hi and self.Kc * e > 0) or
                         (saturated_lo and self.Kc * e < 0))
        if not drives_deeper:
            self._integral += e * self.dt
        u = (self.u_bias + self.Kc * e
             + (self.Kc / self.tau_I) * self._integral)
        return min(max(u, self.u_min), self.u_max)
