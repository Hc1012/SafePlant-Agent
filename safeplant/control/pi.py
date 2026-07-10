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
    sp_ramp_rate: float = 0.0  # K/min; max effective-setpoint slew (0 = off).
                               # Exothermic-reactor practice: never STEP the
                               # temperature setpoint toward runaway; ramp it.

    def __post_init__(self):
        self._integral = 0.0  # integral of error, K*min
        self._T_filt: float | None = None
        self._sp_eff: float | None = None
        self._last_increment = 0.0  # e*dt actually added in the last step()

    def reset(self):
        self._integral = 0.0
        self._T_filt = None
        self._sp_eff = None
        self._last_increment = 0.0

    def _effective_sp(self, pv: float) -> float:
        if self.sp_ramp_rate <= 0:
            return self.T_sp
        if self._sp_eff is None:            # bumpless: start ramp at the PV
            self._sp_eff = pv
        step = self.sp_ramp_rate * self.dt
        delta = self.T_sp - self._sp_eff
        self._sp_eff += min(max(delta, -step), step)
        return self._sp_eff

    def step(self, T_meas: float) -> float:
        if self.T_filter_tau > 0:
            if self._T_filt is None:
                self._T_filt = T_meas
            a = self.dt / (self.T_filter_tau + self.dt)
            self._T_filt += a * (T_meas - self._T_filt)
            T_meas = self._T_filt
        e = self._effective_sp(T_meas) - T_meas
        u_unclamped = (self.u_bias + self.Kc * e
                       + (self.Kc / self.tau_I) * (self._integral + e * self.dt))
        saturated_hi = u_unclamped > self.u_max
        saturated_lo = u_unclamped < self.u_min
        # conditional integration: only accumulate when not driving deeper
        # into a limit. Kc < 0 flips the usual sign logic — reason it through
        # the actual MV direction rather than the error sign.
        drives_deeper = ((saturated_hi and self.Kc * e > 0) or
                         (saturated_lo and self.Kc * e < 0))
        self._last_increment = 0.0 if drives_deeper else e * self.dt
        self._integral += self._last_increment
        u = (self.u_bias + self.Kc * e
             + (self.Kc / self.tau_I) * self._integral)
        return min(max(u, self.u_min), self.u_max)


@dataclass
class CascadeController:
    """Master/slave cascade: outer PI on reactor T sets the jacket-temperature
    setpoint; fast inner PI on T_j manipulates coolant flow.

    Why this exists (see docs/DESIGN.md, 'Controller design finding'): single
    PI from T to q_c cannot stabilise the design point. The unstable reactor
    pole (+3.10 /min) and the jacket lag (-3.69 /min) sit at nearly the same
    frequency, so any gain strong enough to hold the saddle excites a growing
    reactor-jacket limit cycle (the jacket heats toward T whenever coolant
    saturates low, destroying cooling authority for the next swing). The
    cascade collapses the jacket dynamics inside a fast slave loop — the
    standard architecture for jacketed exothermic reactors.

    Signs: outer process gain dT/dT_j > 0 -> outer Kc POSITIVE.
           inner process gain dT_j/dq_c < 0 -> inner Kc NEGATIVE.
    Anti-windup: each loop conditionally integrates; the outer loop
    additionally freezes its integral while the inner MV is saturated in the
    direction the outer command is pushing.
    """
    outer: PIController   # T -> T_j_sp   (u_min/u_max = achievable T_j range)
    inner: PIController   # T_j -> q_c
    slew_rate: float = 0.0   # max |d q_c| per control step, L/min (0 = off).
                             # Applies to the CONTROL path only; the interlock
                             # acts through its own unrestricted path (SIS
                             # independence).

    def __post_init__(self):
        self._u_prev: float | None = None

    def reset(self):
        self.outer.reset()
        self.inner.reset()
        self._u_prev = None

    def step(self, T_meas: float, T_j_meas: float) -> float:
        T_j_sp = self.outer.step(T_meas)
        self.inner.T_sp = T_j_sp
        q_c = self.inner.step(T_j_meas)
        # external anti-windup: if inner is pinned and outer keeps pushing
        # the same way, unwind the outer's last integration step.
        pinned_lo = q_c <= self.inner.u_min + 1e-9   # no less cooling possible
        pinned_hi = q_c >= self.inner.u_max - 1e-9   # no more cooling possible
        e_out = self.outer.T_sp - T_meas
        pushing_hotter = self.outer.Kc * e_out > 0   # raising T_j_sp
        # ... reversing EXACTLY the increment that was made this step (the
        # outer integrates a ramped/filtered error, and may already have
        # frozen at its own clamp — subtracting anything else miswinds).
        if (pinned_lo and pushing_hotter) or (pinned_hi and not pushing_hotter):
            self.outer._integral -= self.outer._last_increment
        if self.slew_rate > 0 and self._u_prev is not None:
            lo, hi = self._u_prev - self.slew_rate, self._u_prev + self.slew_rate
            q_c = min(max(q_c, lo), hi)
        self._u_prev = q_c
        return q_c

    @property
    def u_bias(self) -> float:
        return self.inner.u_bias
