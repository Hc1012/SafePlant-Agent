"""Three-state exothermic CSTR with cooling jacket.

States:  x = [C_A (mol/L), T (K), T_j (K)]
Input:   q_c (L/min) coolant flow
Disturbances: C_Af, T_f, T_j_in (all settable per-call)

Model equations (see docs/WEEK1_SPEC.md, section 1):
  dC_A/dt = (q/V)(C_Af - C_A) - k(T) C_A
  dT/dt   = (q/V)(T_f - T) + (dHr/(rho_cp)) k(T) C_A - (UA/(V rho_cp))(T - T_j)
  dT_j/dt = (q_c/V_j)(T_j_in - T_j) + (UA/(V_j rho_cp_j))(T - T_j)
  k(T)    = k0 exp(-(E/R)/T)

All parameters live in YAML configs; nothing numerical is hardcoded here.
"""
from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np
import yaml


@dataclass(frozen=True)
class PlantParams:
    # Reactor (canonical literature set)
    q: float        # feed/outlet flow, L/min
    V: float        # reactor volume, L
    C_Af: float     # feed concentration, mol/L
    T_f: float      # feed temperature, K
    k0: float       # pre-exponential, 1/min
    EoverR: float   # activation energy / R, K
    dHr: float      # (-Delta H_r), J/mol  (positive = exothermic)
    rho_cp: float   # rho*Cp of reactor contents, J/(L K)
    UA: float       # heat transfer coeff * area, J/(min K)
    # Jacket
    V_j: float        # jacket volume, L
    rho_cp_j: float   # rho*Cp of coolant, J/(L K)
    T_j_in: float     # coolant supply temperature, K
    q_c_min: float    # coolant flow lower bound, L/min
    q_c_max: float    # coolant flow upper bound, L/min

    @classmethod
    def from_yaml(cls, path: str | Path) -> "PlantParams":
        raw = yaml.safe_load(Path(path).read_text())["plant"]
        names = {f.name for f in fields(cls)}
        unknown = set(raw) - names
        if unknown:
            raise ValueError(f"Unknown plant parameters in config: {sorted(unknown)}")
        # Defensive float coercion: PyYAML parses '5.0e4' (unsigned exponent)
        # as a string. A silently-string parameter would poison every result.
        return cls(**{k: float(v) for k, v in raw.items()})


def arrhenius(T: float | np.ndarray, p: PlantParams) -> float | np.ndarray:
    return p.k0 * np.exp(-p.EoverR / T)


def rhs(x: np.ndarray, q_c: float, p: PlantParams,
        C_Af: float | None = None, T_f: float | None = None,
        T_j_in: float | None = None, q: float | None = None,
        UA: float | None = None) -> np.ndarray:
    """ODE right-hand side. Pure function: state + inputs -> derivatives.

    Disturbance/fault overrides default to nominal parameter values.
    `q` override supports the feed-cut interlock; `UA` override supports
    the week-2 fouling fault.
    """
    C_A, T, T_j = x
    C_Af = p.C_Af if C_Af is None else C_Af
    T_f = p.T_f if T_f is None else T_f
    T_j_in = p.T_j_in if T_j_in is None else T_j_in
    q = p.q if q is None else q
    UA = p.UA if UA is None else UA

    k = arrhenius(T, p)
    r = k * C_A  # reaction rate, mol/(L min)

    dCA = (q / p.V) * (C_Af - C_A) - r
    dT = ((q / p.V) * (T_f - T)
          + (p.dHr / p.rho_cp) * r
          - (UA / (p.V * p.rho_cp)) * (T - T_j))
    dTj = ((q_c / p.V_j) * (T_j_in - T_j)
           + (UA / (p.V_j * p.rho_cp_j)) * (T - T_j))
    return np.array([dCA, dT, dTj])


def jacobian(x: np.ndarray, q_c: float, p: PlantParams) -> np.ndarray:
    """Analytic Jacobian d(rhs)/dx at nominal disturbances."""
    C_A, T, T_j = x
    k = arrhenius(T, p)
    kprime = k * p.EoverR / T**2  # dk/dT
    beta = p.dHr / p.rho_cp
    gamma = p.UA / (p.V * p.rho_cp)
    delta = p.UA / (p.V_j * p.rho_cp_j)

    return np.array([
        [-p.q / p.V - k,      -kprime * C_A,                    0.0],
        [beta * k,            -p.q / p.V + beta * kprime * C_A - gamma,  gamma],
        [0.0,                 delta,                            -q_c / p.V_j - delta],
    ])


def steady_state(p: PlantParams, q_c: float, x_guess: np.ndarray,
                 tol: float = 1e-10) -> tuple[np.ndarray, float]:
    """Solve rhs(x, q_c) = 0 from a given initial guess.

    Returns (x_ss, max_abs_residual). Caller decides whether the residual
    is acceptable — this function does not hide failures.
    """
    from scipy.optimize import fsolve

    x_ss, info, ier, _ = fsolve(lambda x: rhs(x, q_c, p), x_guess,
                                full_output=True, xtol=tol)
    resid = float(np.max(np.abs(rhs(x_ss, q_c, p))))
    return x_ss, resid


def steady_state_sweep(p: PlantParams, q_c_grid: np.ndarray) -> list[dict]:
    """Trace steady-state branches over a q_c grid.

    For each q_c, seed fsolve from several temperature guesses spanning the
    extinguished, intermediate, and ignited regions, then deduplicate.
    Returns a list of {q_c, C_A, T, T_j, resid, stable, lead_eig} records.
    """
    records: list[dict] = []
    T_guesses = np.array([300.0, 320.0, 340.0, 350.0, 360.0, 380.0, 400.0, 420.0])
    for q_c in q_c_grid:
        found: list[np.ndarray] = []
        for Tg in T_guesses:
            kg = arrhenius(Tg, p)
            CAg = p.C_Af * (p.q / p.V) / (p.q / p.V + kg)
            # jacket guess: steady jacket balance at (Tg, q_c)
            a = p.UA / p.rho_cp_j  # L/min equivalent
            Tjg = (q_c * p.T_j_in + a * Tg) / (q_c + a) if (q_c + a) > 0 else Tg
            x_ss, resid = steady_state(p, q_c, np.array([CAg, Tg, Tjg]))
            if resid < 1e-8 and 0.0 <= x_ss[0] <= p.C_Af * 1.001 and 250.0 < x_ss[1] < 500.0:
                if not any(np.allclose(x_ss, f, atol=1e-4) for f in found):
                    found.append(x_ss)
        for x_ss in found:
            eigs = np.linalg.eigvals(jacobian(x_ss, q_c, p))
            lead = eigs[np.argmax(eigs.real)]
            records.append({
                "q_c": float(q_c),
                "C_A": float(x_ss[0]), "T": float(x_ss[1]), "T_j": float(x_ss[2]),
                "resid": float(np.max(np.abs(rhs(x_ss, q_c, p)))),
                "stable": bool(np.all(eigs.real < 0)),
                "lead_eig_real": float(lead.real),
            })
    return records
