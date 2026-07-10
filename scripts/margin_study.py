"""Trip-recovery margin study (WEEK1_SPEC section 4).

Question: from which pre-trip states (T0, C_A0) does the interlock action
(max available coolant + feed cut) keep the excursion bounded, and what peak
temperature results? The reactant inventory at trip time sets an adiabatic
budget of dT_ad = (dHr/rho_cp) * C_A ~ 209 K per mol/L that cooling can only
partially offset — so the ABSOLUTE trip limit cannot cap the peak; it can
only bound time-at-temperature and guarantee termination.

Produces out/margin_study.png and out/margin_study.json.
"""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.integrate import solve_ivp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.models.cstr import PlantParams, rhs

(ROOT / "out").mkdir(exist_ok=True)
p = PlantParams.from_yaml(ROOT / "configs/plant_nominal.yaml")


def trip_response(C_A0, T0, T_j0, q_c_avail, t_end=60.0):
    """Integrate the post-trip autonomous system: q_c = available max, feed cut."""
    sol = solve_ivp(lambda t, x: rhs(x, q_c_avail, p, q=0.0),
                    (0.0, t_end), [C_A0, T0, T_j0], method="LSODA",
                    rtol=1e-8, atol=1e-10, dense_output=False, max_step=0.05)
    T = sol.y[1]
    return float(T.max()), float(T[-1])


def main():
    T_grid = np.linspace(350.0, 380.0, 16)
    CA_grid = np.linspace(0.05, 0.9, 18)
    results = {}
    for avail, label in [(200.0, "full_coolant"), (40.0, "coolant_at_20pct")]:
        peaks = np.zeros((len(CA_grid), len(T_grid)))
        finals = np.zeros_like(peaks)
        for i, ca in enumerate(CA_grid):
            for j, t0 in enumerate(T_grid):
                peaks[i, j], finals[i, j] = trip_response(ca, t0, 300.0, avail)
        results[label] = {"peaks": peaks.tolist(), "finals": finals.tolist()}

        fig, ax = plt.subplots(figsize=(7, 5))
        im = ax.pcolormesh(T_grid, CA_grid, peaks, shading="auto", cmap="inferno")
        cs = ax.contour(T_grid, CA_grid, peaks, levels=[380.0], colors="cyan", linewidths=2)
        ax.clabel(cs, fmt="peak = 380 K")
        ax.plot([350], [0.5], "w*", ms=14, label="design point")
        ax.set_xlabel("reactor T at trip (K)")
        ax.set_ylabel("reactant inventory $C_A$ at trip (mol/L)")
        ax.set_title(f"Peak T after trip action ({label.replace('_',' ')})")
        fig.colorbar(im, label="peak T (K)")
        ax.legend(loc="upper right")
        fig.tight_layout()
        fig.savefig(ROOT / f"out/margin_{label}.png", dpi=150)

    # scalar summaries for DESIGN.md
    full = np.array(results["full_coolant"]["peaks"])
    i_ca = int(np.argmin(np.abs(CA_grid - 0.5)))
    j_t = int(np.argmin(np.abs(T_grid - 350.0)))
    summary = {
        "adiabatic_rise_at_CA_0.5_K": float(p.dHr / p.rho_cp * 0.5),
        "peak_after_trip_from_design_full_coolant": float(full[i_ca, j_t]),
        "peak_after_trip_from_design_20pct_coolant": float(
            np.array(results["coolant_at_20pct"]["peaks"])[i_ca, j_t]),
        "all_states_terminate_cold_full_coolant": bool(
            (np.array(results["full_coolant"]["finals"]) < 320.0).all()),
        "all_states_terminate_cold_20pct_coolant": bool(
            (np.array(results["coolant_at_20pct"]["finals"]) < 320.0).all()),
        "T_grid": T_grid.tolist(), "CA_grid": CA_grid.tolist(),
    }
    (ROOT / "out/margin_study.json").write_text(json.dumps({**summary}, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
