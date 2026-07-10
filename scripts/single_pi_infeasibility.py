"""Evidence for spec deviation D1: single-loop PI (T -> q_c) cannot
stabilise the design point. Two independent lines of evidence:

1. FORMAL LINEAR CHECK. Linearise the plant at the design point, discretise
   under zero-order hold at the 0.1-min control period, close a discrete PI
   loop on T, and compute the closed-loop spectral radius over a wide
   (Kc, tau_I) grid (plus the P-only limit). If min spectral radius >= 1,
   no PI of this structure stabilises even the LINEAR plant — before noise,
   saturation, or nonlinearity make things worse.

2. NONLINEAR SWEEP. Closed-loop simulation from a +2 K perturbation,
   noiseless, for representative gains: report the maximum deviation.

Writes out/single_pi_infeasibility.json. Reproduce:
    python scripts/single_pi_infeasibility.py
"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy.linalg import expm

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.control.pi import PIController
from safeplant.models.cstr import PlantParams, jacobian, steady_state
from safeplant.sim.integrator import simulate

(ROOT / "out").mkdir(exist_ok=True)
p = PlantParams.from_yaml(ROOT / "configs/plant_nominal.yaml")

DT = 0.1
Q_C = 59.8086124402
x_ss, _ = steady_state(p, Q_C, np.array([0.5, 350.0, 300.0]))

# ---- 1. formal linear check --------------------------------------------
A = jacobian(x_ss, Q_C, p)
B = np.array([[0.0], [0.0], [(p.T_j_in - x_ss[2]) / p.V_j]])
C = np.array([[0.0, 1.0, 0.0]])          # measure reactor T

M = expm(np.block([[A, B], [np.zeros((1, 4))]]) * DT)
Ad, Bd = M[:3, :3], M[:3, 3:4]

def spectral_radius_pi(Kc, tau_I):
    """Closed loop of x_{k+1} = Ad x + Bd u with
    u_k = Kc e_k + (Kc/tau_I)(I_k + e_k dt),  I_{k+1} = I_k + e_k dt,
    e_k = -C x_k (setpoint deviation zero). Matches control/pi.py exactly
    (away from clamps)."""
    kP = Kc + Kc * DT / tau_I
    Acl = np.block([
        [Ad - Bd @ (kP * C), -Bd * (Kc / tau_I)],
        [-C * DT,             np.array([[1.0]])],
    ])
    return float(np.max(np.abs(np.linalg.eigvals(Acl))))

def spectral_radius_p(Kc):
    return float(np.max(np.abs(np.linalg.eigvals(Ad - Bd @ (Kc * C)))))

Kc_grid = -np.logspace(0.0, 3.3, 80)          # -1 ... -2000 (L/min)/K
tI_grid = np.logspace(-0.7, 2.0, 40)          # 0.2 ... 100 min
best = {"rho": np.inf}
for Kc in Kc_grid:
    for tI in tI_grid:
        rho = spectral_radius_pi(Kc, tI)
        if rho < best["rho"]:
            best = {"rho": rho, "Kc": float(Kc), "tau_I": float(tI)}
    rho = spectral_radius_p(Kc)
    if rho < best["rho"]:
        best = {"rho": rho, "Kc": float(Kc), "tau_I": None}

linearly_stabilizable = best["rho"] < 1.0
print(f"linear check: min spectral radius over grid = {best['rho']:.4f} "
      f"at Kc={best['Kc']:.1f}, tau_I={best['tau_I']}"
      f" -> {'a linear stabilising region EXISTS' if linearly_stabilizable else 'NO stabilising PI exists (linear)'}")

# ---- 2. nonlinear sweep -------------------------------------------------
NOISELESS = {"seed": 1, "T": {"period": 0.1, "sigma": 0.0},
             "T_j": {"period": 0.1, "sigma": 0.0},
             "C_A": {"period": 1.0, "sigma_rel": 0.0},
             "q_c": {"period": 0.1, "sigma_rel": 0.0}}
SIM = {"dt_control": DT, "method": "LSODA", "rtol": 1e-8, "atol": 1e-10}
sweep = []
cases = [(-10, 2), (-10, 1e9), (-20, 5), (-40, 2), (-40, 1e9), (-60, 5)]
if linearly_stabilizable:                       # test the linear optimum too
    cases.append((best["Kc"], best["tau_I"] or 1e9))
for Kc, tI in cases:
    ctrl = PIController(Kc=Kc, tau_I=tI, u_bias=Q_C, T_sp=350.0,
                        u_min=p.q_c_min, u_max=p.q_c_max, dt=DT)
    r = simulate(p, SIM, NOISELESS, ctrl, None, t_end=25.0,
                 x0=np.array([0.5, 352.0, 300.0]), seed=1)
    dev = float(np.abs(r.x[:, 1] - 350.0).max())
    sweep.append({"Kc": float(Kc), "tau_I": None if tI > 1e8 else float(tI),
                  "max_abs_deviation_K": dev, "diverged": bool(dev > 20.0)})
    print(f"nonlinear: Kc={Kc:7.1f} tau_I={'P-only' if tI > 1e8 else tI}: "
          f"max deviation {dev:7.2f} K -> {'DIVERGED' if dev > 20 else 'held'}")

result = {
    "dt_control": DT,
    "plant_eigenvalues": sorted(float(e.real) for e in np.linalg.eigvals(A)),
    "linear_min_spectral_radius": best,
    "linearly_stabilizable": bool(linearly_stabilizable),
    "nonlinear_sweep_from_plus2K": sweep,
}
(ROOT / "out/single_pi_infeasibility.json").write_text(json.dumps(result, indent=2))
print("wrote out/single_pi_infeasibility.json")
