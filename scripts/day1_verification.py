"""Day-1 verification gate (WEEK1_SPEC section 2).

1. Solve steady state at nominal inputs from the design-point guess; confirm
   the jacket parameters recover (C_A, T, T_j) ~ (0.5, 350, 300).
2. Solve for the q_c that makes (0.5, 350, 300) an exact steady state.
3. Sweep q_c over [0, 200] and trace all steady-state branches (S-curve).
4. Compute Jacobian eigenvalues at the design point; classify stability.

Writes out/day1_verification.json and out/s_curve.png.
Exits nonzero if the design point is NOT recovered — the build must stop there.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from safeplant.models.cstr import (PlantParams, jacobian, rhs, steady_state,
                                   steady_state_sweep)

(ROOT / "out").mkdir(exist_ok=True)
p = PlantParams.from_yaml(ROOT / "configs/plant_nominal.yaml")

# ---- 1. Exact q_c for the intended design point --------------------------
x_design = np.array([0.5, 350.0, 300.0])
# jacket balance solved for q_c at the design point:
q_c_exact = (p.UA / p.rho_cp_j) * (x_design[1] - x_design[2]) / (x_design[2] - p.T_j_in)

# ---- 2. fsolve from the design guess at that q_c -------------------------
x_ss, resid = steady_state(p, q_c_exact, x_design)
recovered = bool(resid < 1e-9 and np.allclose(x_ss, x_design, atol=1e-3))

# ---- 3. Eigenvalues at the design point ----------------------------------
J = jacobian(x_ss, q_c_exact, p)
eigs = np.linalg.eigvals(J)
eigs_sorted = sorted(eigs, key=lambda z: -z.real)
unstable = bool(any(e.real > 0 for e in eigs))

# ---- 4. S-curve sweep -----------------------------------------------------
q_grid = np.linspace(0.5, 200.0, 240)
records = steady_state_sweep(p, q_grid)

fig, ax = plt.subplots(figsize=(7.5, 5))
stable_pts = [(r["q_c"], r["T"]) for r in records if r["stable"]]
unstable_pts = [(r["q_c"], r["T"]) for r in records if not r["stable"]]
if stable_pts:
    ax.plot(*zip(*stable_pts), ".", ms=3, color="#1a6b3c", label="stable steady state")
if unstable_pts:
    ax.plot(*zip(*unstable_pts), ".", ms=3, color="#b3341f", label="unstable steady state")
ax.plot([q_c_exact], [x_ss[1]], "k*", ms=14, label=f"design point (q_c={q_c_exact:.2f})")
ax.axhline(380, color="k", ls="--", lw=0.8, alpha=0.6)
ax.text(2, 381.5, "trip limit 380 K", fontsize=8)
ax.set_xlabel("coolant flow $q_c$ (L/min)")
ax.set_ylabel("steady-state reactor T (K)")
ax.set_title("CSTR steady-state locus vs coolant flow (S-curve)")
ax.legend(loc="best", fontsize=8)
fig.tight_layout()
fig.savefig(ROOT / "out/s_curve.png", dpi=150)

# multiplicity at the design q_c
at_design = [r for r in records if abs(r["q_c"] - q_c_exact) < 0.6]

result = {
    "q_c_exact_for_design_point": float(q_c_exact),
    "fsolve_steady_state": {"C_A": float(x_ss[0]), "T": float(x_ss[1]), "T_j": float(x_ss[2])},
    "fsolve_max_abs_residual": resid,
    "design_point_recovered": recovered,
    "jacobian_at_design": J.tolist(),
    "eigenvalues_at_design": [[float(e.real), float(e.imag)] for e in eigs_sorted],
    "design_point_open_loop_unstable": unstable,
    "n_steady_states_near_design_qc": len(at_design),
    "branches_near_design_qc": at_design,
}
(ROOT / "out/day1_verification.json").write_text(json.dumps(result, indent=2))

print(json.dumps({k: result[k] for k in
                  ["q_c_exact_for_design_point", "fsolve_steady_state",
                   "fsolve_max_abs_residual", "design_point_recovered",
                   "eigenvalues_at_design", "design_point_open_loop_unstable",
                   "n_steady_states_near_design_qc"]}, indent=2))

if not recovered:
    print("GATE FAILED: jacket parameters do not recover the design point.")
    sys.exit(1)
print("GATE PASSED: design point verified.")
