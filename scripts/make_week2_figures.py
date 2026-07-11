"""Week-2 figures: the sensor-drift headline and the fault fingerprint grid.

    python scripts/make_week2_figures.py
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.run.scenario import run_scenario

FIG = ROOT / "docs/figures"
FIG.mkdir(parents=True, exist_ok=True)

# ---- headline: F1 severe — the sensor lies, the interlock saves the plant
r = run_scenario(ROOT / "configs/scenarios/faults/f1_drift_severe.yaml")
df, rep = r["df"], r["report"]
fig, ax = plt.subplots(figsize=(9, 5))
ax.plot(df.t, df["T"], color="#b3341f", lw=1.5, label="true reactor T")
ax.plot(df.t, df.T_meas, color="#2c5f8a", lw=1.0, alpha=0.85,
        label="measured T (what the controller and operators see)")
ax.axhline(380, color="k", ls="--", lw=1, alpha=0.7)
ax.axhline(365, color="k", ls=":", lw=0.8, alpha=0.5)
ax.axvline(60.0, color="gray", lw=0.8)
ax.axvline(rep["trip_time"], color="#1a6b3c", ls="--", lw=1)
ax.text(60.5, 300, "sensor drift begins (-0.3 K/min)", rotation=90, fontsize=8, color="gray")
ax.text(rep["trip_time"] + 0.5, 300,
        f"interlock trips on TRUE state, t={rep['trip_time']:.1f}",
        rotation=90, fontsize=8, color="#1a6b3c")
k = int(round(rep["trip_time"] / 0.1))
ax.annotate(f"screen reads {df.T_meas.iloc[k]:.0f} K at trip\n(below even the 365 K alarm)",
            xy=(rep["trip_time"], df.T_meas.iloc[k]),
            xytext=(rep["trip_time"] - 42, 322), fontsize=9,
            arrowprops=dict(arrowstyle="->", lw=0.8))
ax.set_xlabel("time (min)"); ax.set_ylabel("reactor T (K)")
ax.set_title("F1 severe: the sensor lies, the controller obeys, "
             "the true-state interlock saves the plant")
ax.legend(loc="lower left", fontsize=9)
fig.tight_layout()
fig.savefig(FIG / "headline_sensor_drift.png", dpi=150)
print(f"headline: trip {rep['trip_time']:.1f} ({rep['trip_cause']}), "
      f"T_meas@trip {df.T_meas.iloc[k]:.1f}, true peak {rep['T_peak_dense']:.1f}, "
      f"final {rep['T_final']:.1f}")

# ---- fingerprint grid: each fault's most telling channel vs nominal ------
nom = run_scenario(ROOT / "configs/scenarios/faults/nominal_confounded.yaml")["df"]
cases = [
    ("f1_drift_severe", "T", "T (true, K)", "F1 drift: true T diverges from a healthy-looking screen"),
    ("f2_fouling_mild", "q_c_applied", "$q_c$ (L/min)", "F2 fouling (mild): T holds — the duty gives it away"),
    ("f3_stiction_severe", "q_c_applied", "$q_c$ (L/min)", "F3 stiction (severe): valve lockup"),
    ("f4_supply_mild", "q_c_applied", "$q_c$ (L/min)", "F4 supply loss (mild): clipping at 150"),
    ("f5_freeze_early", "C_A_meas", "$C_A$ measured (mol/L)", "F5 freeze: variance collapse"),
]
fig, axes = plt.subplots(len(cases), 1, figsize=(9, 12), sharex=True)
for ax, (name, col, ylabel, title) in zip(axes, cases):
    df = run_scenario(ROOT / f"configs/scenarios/faults/{name}.yaml")["df"]
    ax.plot(nom.t, nom[col], color="0.65", lw=0.8, label="nominal (confounded)")
    ax.plot(df.t, df[col], color="#b3341f", lw=1.0, label=name)
    ax.axvline(60.0 if "late" not in name else 90.0, color="gray", lw=0.8, alpha=0.7)
    ax.set_ylabel(ylabel, fontsize=8)
    ax.set_title(title, fontsize=9, loc="left")
    ax.legend(fontsize=7, loc="upper right")
axes[-1].set_xlabel("time (min)")
fig.tight_layout()
fig.savefig(FIG / "fault_fingerprints.png", dpi=150)
print("wrote docs/figures/headline_sensor_drift.png + fault_fingerprints.png")
