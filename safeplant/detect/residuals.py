"""Physics residuals (WEEK3_SPEC §3).

Two streams, each grounded in the first-principles model:

  process residual  r_proc[k] = state_meas[k] − f_nominal(state_meas[k−1],
                                                          q_c_meas[k−1], Δt)
     one-step-ahead prediction with the plant's OWN rhs at NOMINAL parameters
     and the NOISY measured flow (decision a). Components map to balances:
     r[0]=mass (C_A), r[1]=reactor energy (T), r[2]=jacket energy (T_j).
     Local (one step) => slowly-varying benign confounders contribute little.

  actuator residual r_act[k] = u_cmd[k] − q_c_meas[k]
     command vs delivered flow; nonzero for F3/F4 as a class. Noisy, because
     q_c_meas carries the flow-sensor noise (std ~62 L/min).

The predictor reuses `models.cstr.rhs` verbatim so no self-inflicted model
mismatch enters the residual; any small RK4-vs-solver bias on nominal is
absorbed by the fitted residual baseline (mean/cov on nominal seeds 0-6).
"""
from __future__ import annotations

import numpy as np

from ..models.cstr import PlantParams, rhs

STATE_MEAS = ["C_A_meas", "T_meas", "T_j_meas"]


def _rk4_one_step(state_prev: np.ndarray, q_c_prev: np.ndarray,
                  p: PlantParams, dt: float) -> np.ndarray:
    """Vectorized single RK4 step at NOMINAL inputs.
    state_prev: (n,3), q_c_prev: (n,) -> predicted state (n,3)."""
    X0 = state_prev.T                      # (3, n)
    qc = np.asarray(q_c_prev, dtype=float)

    def f(X):
        return rhs(X, qc, p)               # nominal C_Af/T_f/T_j_in/q/UA

    k1 = f(X0)
    k2 = f(X0 + 0.5 * dt * k1)
    k3 = f(X0 + 0.5 * dt * k2)
    k4 = f(X0 + dt * k3)
    Xn = X0 + (dt / 6.0) * (k1 + 2 * k2 + 2 * k3 + k4)
    return Xn.T                            # (n, 3)


def process_residual(df, p: PlantParams, dt: float = 0.1) -> np.ndarray:
    """(n,3) one-step process residual; row 0 is undefined (set to 0) since it
    has no predecessor."""
    state = df[STATE_MEAS].to_numpy(dtype=float)
    q_c = df["q_c_meas"].to_numpy(dtype=float)
    pred = _rk4_one_step(state[:-1], q_c[:-1], p, dt)     # predicts rows 1..n-1
    r = np.zeros_like(state)
    r[1:] = state[1:] - pred
    return r


def actuator_residual(df) -> np.ndarray:
    """(n,) command-minus-measured-flow residual."""
    return df["u_cmd"].to_numpy(dtype=float) - df["q_c_meas"].to_numpy(dtype=float)
