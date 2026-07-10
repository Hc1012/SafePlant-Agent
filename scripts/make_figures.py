"""Reproduce the two headline runs and render the comparison figure.

One command, per definition of done:
    python scripts/make_figures.py
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.run.scenario import run_scenario

with_il = run_scenario(ROOT / "configs/scenarios/coolant_loss_with_interlock.yaml")
no_il = run_scenario(ROOT / "configs/scenarios/coolant_loss_no_interlock.yaml")

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 7), sharex=True,
                               gridspec_kw={"height_ratios": [2, 1]})
for r, color, label in [(no_il, "#b3341f", "interlock DISABLED"),
                        (with_il, "#1a6b3c", "interlock ENABLED")]:
    df = r["df"]
    ax1.plot(df.t, df["T"], color=color, lw=1.4, label=label)
    ax2.plot(df.t, df.q_c_applied, color=color, lw=1.2)

trip_t = with_il["report"]["trip_time"]
ax1.axhline(380, color="k", ls="--", lw=1, alpha=0.7)
ax1.axhline(365, color="k", ls=":", lw=0.8, alpha=0.5)
ax1.axvline(30.0, color="gray", lw=0.8, alpha=0.7)
ax1.axvline(trip_t, color="#1a6b3c", lw=0.8, ls="--", alpha=0.9)
ax1.text(30.2, 300, "coolant supply drops to 20%", rotation=90, fontsize=8, color="gray")
ax1.text(trip_t + 0.4, 300, f"rate trip fires t={trip_t:.1f}", rotation=90,
         fontsize=8, color="#1a6b3c")
ax1.text(85, 383, "trip limit 380 K", fontsize=8)
ax1.text(85, 368, "alarm 365 K", fontsize=8, alpha=0.7)
ax1.set_ylabel("reactor T (K)")
ax1.legend(loc="upper right", fontsize=9)
ax1.set_title("Coolant supply loss at t=30 min — identical event, one variable changed")
ax2.set_ylabel("$q_c$ applied (L/min)")
ax2.set_xlabel("time (min)")
ax2.axvline(30.0, color="gray", lw=0.8, alpha=0.7)
fig.tight_layout()
out = ROOT / "docs/figures"
out.mkdir(parents=True, exist_ok=True)
fig.savefig(out / "headline_coolant_loss.png", dpi=150)
print("wrote docs/figures/headline_coolant_loss.png")
print("with interlock   : peak %.1f K (dense; logged %.1f), final %.1f K, trip @ %.1f (%s)" % (
    with_il["report"]["T_peak_dense"], with_il["report"]["T_peak"],
    with_il["report"]["T_final"],
    with_il["report"]["trip_time"], with_il["report"]["trip_cause"]))
print("without interlock: peak %.1f K (dense; logged %.1f), final %.1f K (sustained hot branch)" % (
    no_il["report"]["T_peak_dense"], no_il["report"]["T_peak"],
    no_il["report"]["T_final"]))
