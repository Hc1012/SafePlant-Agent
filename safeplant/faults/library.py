"""F1-F5 fault implementations (WEEK2_SPEC section 2)."""
from __future__ import annotations

from .base import Fault


class TSensorDrift(Fault):
    """F1 — additive bias on measured reactor T, growing linearly from onset.

    Applied AFTER the noise draw; true state untouched. Negative drift
    (reads low) makes the controller under-cool the real plant: the DCS
    screen looks normal while true T rises — the independent interlock on
    true state is the backstop (week-2 headline scenario).
    """
    fault_id = "F1"

    def __init__(self, onset, severity=None, drift_rate=0.2, bias_cap=None):
        super().__init__(onset, severity, drift_rate=drift_rate,
                         bias_cap=bias_cap)
        self.drift_rate = float(drift_rate)
        self.bias_cap = None if bias_cap is None else float(bias_cap)

    def _bias(self, t: float) -> float:
        if t < self.onset:
            return 0.0
        b = self.drift_rate * (t - self.onset)
        if self.bias_cap is not None:
            b = max(-self.bias_cap, min(self.bias_cap, b))
        return b

    def transform_measurement(self, t, name, value):
        return value + self._bias(t) if name == "T" else value

    def value(self, t):
        return self._bias(t)


class UAFouling(Fault):
    """F2 — heat-transfer degradation: UA_eff = UA * f(t), f ramping linearly
    from 1.0 at onset to f_min over tau_foul minutes.

    The controller hides it: T holds while coolant duty climbs. Predicted
    authority exhaustion near f* ~ 0.88 (DESIGN.md week-2 section).
    """
    fault_id = "F2"

    def __init__(self, onset, severity=None, f_min=0.85, tau_foul=30.0):
        super().__init__(onset, severity, f_min=f_min, tau_foul=tau_foul)
        self.f_min = float(f_min)
        self.tau_foul = float(tau_foul)
        self._UA0: float | None = None

    def _f(self, t: float) -> float:
        if t < self.onset:
            return 1.0
        frac = min(1.0, (t - self.onset) / self.tau_foul) if self.tau_foul > 0 else 1.0
        return 1.0 - (1.0 - self.f_min) * frac

    def on_step(self, t, env):
        if self._UA0 is None:
            self._UA0 = env.UA          # capture nominal before touching it
        env.UA = self._UA0 * self._f(t)

    def value(self, t):
        return self._f(t)


class ValveStiction(Fault):
    """F3 — stick-slip on the control valve: the valve holds its position
    until |u_cmd - position| > J, then jumps to u_cmd. One-parameter model.

    Applies to the CONTROL path only; the trip valve is a separate path
    (integrator skips this hook when the interlock has tripped).
    """
    fault_id = "F3"

    def __init__(self, onset, severity=None, J=5.0):
        super().__init__(onset, severity, J=J)
        self.J = float(J)
        self._pos: float | None = None

    def transform_actuation(self, t, u_cmd):
        if self._pos is None or t < self.onset:
            self._pos = u_cmd            # healthy valve tracks the command
            return u_cmd
        if abs(u_cmd - self._pos) > self.J:
            self._pos = u_cmd            # slip
        return self._pos                 # stick


class CoolantSupplyLoss(Fault):
    """F4 — utility-side availability drops to frac * q_c_max at onset
    (optionally ramping over tau minutes). Binds controller AND interlock:
    the interlock cannot conjure flow the utility no longer provides.

    tau = 0 reproduces the week-1 event-based headline exactly (regression
    test enforces bit-equivalence).
    """
    fault_id = "F4"

    def __init__(self, onset, severity=None, frac=0.2, tau=0.0):
        super().__init__(onset, severity, frac=frac, tau=tau)
        self.frac = float(frac)
        self.tau = float(tau)
        self._avail0: float | None = None

    def on_step(self, t, env):
        if self._avail0 is None:
            self._avail0 = env.q_c_avail_max
        if t < self.onset:
            return
        target = self.frac * self._avail0
        if self.tau > 0:
            ramp = min(1.0, (t - self.onset) / self.tau)
            env.q_c_avail_max = self._avail0 + (target - self._avail0) * ramp
        else:
            env.q_c_avail_max = target


class AnalyserFreeze(Fault):
    """F5 — composition analyser holds its last healthy value from onset.

    The controller never reads C_A, so the closed loop is unaffected: a pure
    observability fault, near-undetectable without confounder excitation.
    Implementation contract (enables the exactness test): the freeze REPLACES
    the value after the noise draw — the RNG stream stays aligned, so the
    true-state trajectory is bit-identical to the same-seed nominal run.
    """
    fault_id = "F5"

    def __init__(self, onset, severity=None):
        super().__init__(onset, severity)
        self._last: float | None = None

    def transform_measurement(self, t, name, value):
        if name != "C_A":
            return value
        if t < self.onset or self._last is None:
            self._last = value
            return value
        return self._last
