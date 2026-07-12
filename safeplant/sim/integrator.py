"""Closed-loop plant simulator.

Discrete control loop with period dt_control; between control samples the
continuous ODEs are integrated with solve_ivp under zero-order hold on the
coolant flow. Scenario events mutate the environment (coolant availability,
feed disturbances) at specified times. The interlock, when enabled, has
absolute priority over the controller.

Determinism contract: identical (configs, scenario, seed) must yield a
bit-identical trajectory. Everything stochastic draws from the single
SensorSuite RNG.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.integrate import solve_ivp

from ..control.pi import PIController
from ..models.cstr import PlantParams, rhs
from ..safety.envelope import EnvelopeLimits
from ..safety.interlock import Interlock
from .sensors import SensorSuite


@dataclass
class Environment:
    """Mutable world state that scenario events and fault hooks act on."""
    C_Af: float
    T_f: float
    T_j_in: float
    q_c_avail_max: float  # utility-side coolant availability
    UA: float             # heat-transfer coefficient (F2 fouling degrades it)


@dataclass
class SimResult:
    t: np.ndarray
    x: np.ndarray          # true states, shape (N, 3)
    dTdt: np.ndarray       # true reactor dT/dt
    meas: dict[str, np.ndarray]
    u_cmd: np.ndarray      # controller/interlock command before availability clamp
    q_c_applied: np.ndarray
    feed_factor: np.ndarray
    tripped: np.ndarray
    trip_time: float | None
    trip_cause: str | None
    fault_active: np.ndarray | None = None
    fault_value: np.ndarray | None = None
    T_peak_dense: float = float("nan")  # max T over solver-internal steps,
    t_peak_dense: float = float("nan")  # not just the dt_control samples
    events_applied: list[dict] = field(default_factory=list)


def simulate(p: PlantParams, sim_cfg: dict, sensor_cfg: dict,
             controller: PIController | None,
             interlock: Interlock | None,
             t_end: float,
             x0: np.ndarray,
             events: list[dict] | None = None,
             seed: int | None = None,
             fault=None,
             command_policy=None,
             q_c0: float | None = None) -> SimResult:
    """Fixed per-step call order (faults/base.py docstring is the contract):
    events -> fault.on_step -> true rate -> sensors ->
    fault.transform_measurement -> controller -> interlock (true state) ->
    fault.transform_actuation (skipped when tripped) -> clamp -> integrate."""
    dt = float(sim_cfg["dt_control"])
    n = int(round(t_end / dt)) + 1
    t_grid = np.arange(n) * dt

    env = Environment(C_Af=p.C_Af, T_f=p.T_f, T_j_in=p.T_j_in,
                      q_c_avail_max=p.q_c_max, UA=p.UA)
    events = sorted(events or [], key=lambda e: e["t"])
    ev_idx = 0
    applied: list[dict] = []

    sensors = SensorSuite(sensor_cfg, dt, seed=seed)

    x = np.array(x0, dtype=float)
    q_c_applied_prev = (float(q_c0) if q_c0 is not None else
                        (controller.u_bias if controller is not None else 0.0))

    T_peak_dense, t_peak_dense = float(x0[1]), 0.0
    X = np.empty((n, 3)); DT = np.empty(n)
    U = np.empty(n); QC = np.empty(n); FF = np.empty(n)
    TRIP = np.zeros(n, dtype=bool)
    FA = np.zeros(n, dtype=bool); FV = np.full(n, np.nan)
    M: dict[str, list[float]] = {k: [] for k in ("C_A", "T", "T_j", "q_c")}

    for k in range(n):
        t = t_grid[k]
        # -- apply due scenario events ----------------------------------
        while ev_idx < len(events) and events[ev_idx]["t"] <= t + 1e-12:
            e = events[ev_idx]
            setattr(env, e["param"], float(e["value"]))
            applied.append(dict(e)); ev_idx += 1

        # -- fault plant/utility hook -------------------------------------
        if fault is not None:
            fault.on_step(t, env)
            FA[k] = fault.active(t)
            fv = fault.value(t)
            FV[k] = np.nan if fv is None else float(fv)

        # -- true rate (for interlock + logging), at last applied inputs -
        feed_factor = 1.0
        dxdt = rhs(x, q_c_applied_prev, p, C_Af=env.C_Af, T_f=env.T_f,
                   T_j_in=env.T_j_in, UA=env.UA)
        dTdt_true = float(dxdt[1])

        # -- measurements + controller ----------------------------------
        m = sensors.measure(k, {"C_A": x[0], "T": x[1], "T_j": x[2],
                                "q_c": q_c_applied_prev})
        if fault is not None:   # sensor hook: corrupt AFTER the noise draw
            m = {name: fault.transform_measurement(t, name, v)
                 for name, v in m.items()}
        for key in M:
            M[key].append(m[key])

        if controller is None:
            u_cmd = 0.0
        elif hasattr(controller, "inner"):   # cascade
            u_cmd = controller.step(m["T"], m["T_j"])
        else:
            u_cmd = controller.step(m["T"])
        # Optional action policy sits on the ordinary control path. The
        # independent interlock below still has absolute priority, and the
        # fault actuation hook still applies afterward (so a stuck valve or
        # supply cap can defeat a manual command exactly as it would in plant).
        if command_policy is not None:
            u_cmd = float(command_policy(t, float(u_cmd), dict(m)))

        # -- interlock has absolute priority; its trip command bypasses
        # -- the (possibly faulty) control valve: separate SIS path -------
        trip_now = False
        if interlock is not None:
            trip_now = interlock.update(t, float(x[1]), dTdt_true)
            if trip_now:
                u_cmd, feed_factor = interlock.action(env.q_c_avail_max)
            TRIP[k] = interlock.tripped
        if fault is not None and not trip_now:   # actuator hook (control path only)
            u_cmd = fault.transform_actuation(t, u_cmd)

        # -- availability clamp ------------------------------------------
        q_c = float(np.clip(u_cmd, p.q_c_min,
                            min(p.q_c_max, env.q_c_avail_max)))

        X[k] = x; DT[k] = dTdt_true
        U[k] = u_cmd; QC[k] = q_c; FF[k] = feed_factor

        if k == n - 1:
            break

        # -- integrate one control period under ZOH ----------------------
        sol = solve_ivp(
            lambda _t, s: rhs(s, q_c, p, C_Af=env.C_Af, T_f=env.T_f,
                              T_j_in=env.T_j_in, UA=env.UA,
                              q=p.q * feed_factor),
            (0.0, dt), x, method=sim_cfg.get("method", "LSODA"),
            rtol=float(sim_cfg.get("rtol", 1e-8)),
            atol=float(sim_cfg.get("atol", 1e-10)),
        )
        if not sol.success:
            raise RuntimeError(f"solve_ivp failed at t={t:.2f}: {sol.message}")
        j = int(np.argmax(sol.y[1]))
        if sol.y[1, j] > T_peak_dense:
            T_peak_dense, t_peak_dense = float(sol.y[1, j]), float(t + sol.t[j])
        x = sol.y[:, -1]
        q_c_applied_prev = q_c

    return SimResult(
        t=t_grid, x=X, dTdt=DT,
        meas={k: np.array(v) for k, v in M.items()},
        u_cmd=U, q_c_applied=QC, feed_factor=FF, tripped=TRIP,
        trip_time=None if interlock is None else interlock.trip_time,
        trip_cause=None if interlock is None else interlock.trip_cause,
        fault_active=FA, fault_value=FV,
        T_peak_dense=T_peak_dense, t_peak_dense=t_peak_dense,
        events_applied=applied,
    )
