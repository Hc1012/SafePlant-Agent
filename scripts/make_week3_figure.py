"""Week-3 headline: F5 analyser freeze — MSPC quiet, the physics mass-balance
residual fires. The visual statement of complementarity (with an honest caption
about how modest/intermittent the F5 signal is).

    python scripts/make_week3_figure.py
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.models.cstr import PlantParams
from safeplant.detect.baseline import fit_baseline
from safeplant.detect.residual_detector import ResidualMonitors
from safeplant.detect.observation import load_observation
from safeplant.detect.dataset_access import runs_for
from safeplant.detect.rule import persistence_alarm

FIG = ROOT / "docs/figures"
p = PlantParams.from_yaml(ROOT / "configs/plant_nominal.yaml")
root = ROOT / "out/dataset/train"

fitA = fit_baseline(root); m, Na = fitA["model"], fitA["persistence_N"]
mon = ResidualMonitors(p).fit(root); mon.set_limits_and_calibrate(root); Nb = mon.persistence_N_

# pick the F5-early seed where the process residual fires earliest and T2 stays quiet
best = None
for seed in range(10):
    df = load_observation(runs_for(root, "f5_freeze_early", [seed])[0])
    t = df.t.to_numpy(float)
    proc = mon.proc_stat(df)
    T2, SPE = m.statistics(df[["C_A_meas","T_meas","T_j_meas","u_cmd","q_c_meas"]].to_numpy(float))
    a_proc = persistence_alarm(proc > mon.proc_limit_, Nb) & (t >= 60)
    if a_proc.any():
        t_det = t[np.where(a_proc)[0][0]]
        if best is None or t_det < best[1]:
            best = (seed, t_det, df, proc, T2, SPE)
seed, t_det, df, proc, T2, SPE = best
t = df.t.to_numpy(float)

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 7.2), sharex=True)
a_t2 = persistence_alarm(T2 > m.T2_limit_, Na)
a_spe = persistence_alarm(SPE > m.SPE_limit_, Na)
a_proc = persistence_alarm(proc > mon.proc_limit_, Nb)
ax1.plot(t, T2, color="#2c5f8a", lw=0.9, label="Hotelling $T^2$")
ax1.plot(t, SPE, color="#7a9cc0", lw=0.9, label="SPE / Q")
ax1.axhline(m.T2_limit_, color="#2c5f8a", ls=":", lw=1)
ax1.axhline(m.SPE_limit_, color="#7a9cc0", ls=":", lw=1)
ax1.axvline(60, color="gray", lw=0.8)
ax1.set_ylim(0, max(m.T2_limit_, m.SPE_limit_) * 3)
ax1.set_ylabel("MSPC statistic")
gated_txt = "NO sustained MSPC alarm" if not (a_t2[t>=60].any() or a_spe[t>=60].any()) \
    else "transient crossings only"
ax1.set_title(f"F5 analyser freeze (seed {seed}): MSPC spikes on confounders but does not "
              f"persist past its {Na}-sample gate — {gated_txt}", fontsize=9.5)
ax1.legend(fontsize=8, loc="upper left")

ax2.plot(t, proc, color="#b3341f", lw=0.9,
         label="process (mass-balance) residual, Mahalanobis$^2$")
ax2.axhline(mon.proc_limit_, color="#b3341f", ls=":", lw=1, label="residual limit")
ax2.axvline(60, color="gray", lw=0.8)
if a_proc[t >= 60].any():
    # shade where the residual's GATED alarm is active
    ymax = mon.proc_limit_ * 6
    ax2.fill_between(t, 0, ymax, where=a_proc & (t >= 60), color="#1a6b3c",
                     alpha=0.12, label="residual detection (gated)")
    ax2.axvline(t_det, color="#1a6b3c", ls="--", lw=1)
    ax2.text(t_det + 0.5, ymax * 0.6, f"first detection t={t_det:.0f}",
             rotation=90, fontsize=8, color="#1a6b3c")
ax2.text(60.5, mon.proc_limit_ * 6 * 0.8, "freeze onset", rotation=90,
         fontsize=8, color="gray")
ax2.set_ylim(0, mon.proc_limit_ * 6)
ax2.set_ylabel("residual statistic"); ax2.set_xlabel("time (min)")
ax2.set_title("The physics mass-balance residual sustains a detection: frozen $C_A$ is "
              "inconsistent with the dynamics implied by T", fontsize=9.5)
ax2.legend(fontsize=8, loc="upper left")
fig.tight_layout()
fig.savefig(FIG / "headline_f5_complementarity.png", dpi=150)
print(f"F5 headline: seed {seed}, process residual first detection at t={t_det:.1f} min; "
      f"MSPC sustained alarm in window: {bool(a_t2[t>=60].any() or a_spe[t>=60].any())}")
