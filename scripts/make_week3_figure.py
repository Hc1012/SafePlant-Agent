"""Week-3 headline: the PAIRED fault-only result.

For each severe fault (plus the observability fault F5), the fraction of seeds
where a detector alarms on the fault run while its MATCHED same-seed nominal run
(identical confounders + noise) stays silent over the identical horizon. This
controls for the benign-confounder false alarms that inflate raw detection rate.

Story in one figure: F4 severe is the clean residual win (actuator 10/10, MSPC
0/10 — trips before its gate); F2 severe is caught by SPE and the energy
residual; F1 severe by T2 and the process residual; and F5 is caught cleanly by
essentially nobody (the honest hard case). No single family dominates.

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
from safeplant.detect.benchmark import score

CONDS = ["f1_drift_severe", "f2_fouling_severe", "f3_stiction_severe",
         "f4_supply_severe", "f5_freeze_early"]
METHODS = ["T2", "SPE", "process_residual", "actuator_residual"]
COLORS = {"T2": "#2c5f8a", "SPE": "#7a9cc0",
          "process_residual": "#b3341f", "actuator_residual": "#e08a2a"}
LABEL = {"T2": "$T^2$", "SPE": "SPE", "process_residual": "process resid.",
         "actuator_residual": "actuator resid."}

table, _ = score(ROOT / "out/dataset/train", CONDS)


def frac(s):
    a, b = map(int, s.split("/")); return a / b


fig, ax = plt.subplots(figsize=(10, 5.2))
x = np.arange(len(CONDS)); w = 0.2
for i, meth in enumerate(METHODS):
    vals = [frac(table[(table.method == meth) & (table.condition == c)].fault_only.iloc[0])
            for c in CONDS]
    ax.bar(x + (i - 1.5) * w, vals, w, label=LABEL[meth], color=COLORS[meth])

ax.set_xticks(x)
ax.set_xticklabels(["F1 drift\n(severe)", "F2 fouling\n(severe)",
                    "F3 stiction\n(severe)", "F4 supply\n(severe)",
                    "F5 freeze\n(early)"], fontsize=9)
ax.set_ylabel("fault-only detection rate\n(fault alarms, matched nominal silent)")
ax.set_ylim(0, 1.05)
ax.set_title("Week 3 paired result: detection with benign confounders controlled for\n"
             "(same-seed nominal must stay silent) — no single detector family dominates",
             fontsize=11)
ax.legend(fontsize=9, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.12))
# annotate the clean win
ax.annotate("clean residual win:\nplant trips before MSPC's gate",
            xy=(3 + 0.5 * w, 1.0), xytext=(2.15, 0.86), fontsize=8.5,
            arrowprops=dict(arrowstyle="->", lw=0.8))
ax.annotate("honest hard case:\nnobody catches it cleanly", xy=(4, 0.2),
            xytext=(3.35, 0.45), fontsize=8.5,
            arrowprops=dict(arrowstyle="->", lw=0.8))
fig.tight_layout()
fig.savefig(ROOT / "docs/figures/headline_paired_faultonly.png", dpi=150,
            bbox_inches="tight")
for stale in ("headline_f5_complementarity.png", "headline_f4_paired_win.png"):
    q = ROOT / "docs/figures" / stale
    if q.exists():
        q.unlink()
print("wrote docs/figures/headline_paired_faultonly.png")
for c in CONDS:
    best = max(METHODS, key=lambda mth: frac(
        table[(table.method == mth) & (table.condition == c)].fault_only.iloc[0]))
    fo = table[(table.method == best) & (table.condition == c)].fault_only.iloc[0]
    print(f"  {c:20s} best fault-only: {best} {fo}")
