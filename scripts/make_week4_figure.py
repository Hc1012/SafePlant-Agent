"""Week-4 figure: the ablation (raw vs raw+residual) and the per-severity recall
breakdown that keeps strong severe cases from hiding weak mild performance.

    python scripts/make_week4_figure.py
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.diagnose.windows import extract_windows
from safeplant.diagnose.features import build_feature_matrix
from safeplant.diagnose.classify import run_ablation

W = extract_windows(ROOT / "out/dataset/train")
Xr, Xres, y, meta = build_feature_matrix(ROOT / "out/dataset/train", W)
table, detail = run_ablation(Xr, Xres, y, meta)

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2))

# panel 1: the primary ablation
models = ["logreg", "random_forest"]
conds = ["raw", "raw+residual"]
x = np.arange(len(models)); w = 0.35
for i, c in enumerate(conds):
    vals = [table[(table.model == m) & (table.features == c)].macro_f1.iloc[0]
            for m in models]
    bars = ax1.bar(x + (i - 0.5) * w, vals, w,
                   label=c, color=["#7a9cc0", "#b3341f"][i])
    for b, v in zip(bars, vals):
        ax1.text(b.get_x() + b.get_width()/2, v + 0.008, f"{v:.3f}",
                 ha="center", fontsize=8)
ax1.set_xticks(x); ax1.set_xticklabels(["logistic reg.", "random forest"])
ax1.set_ylabel("macro-F1 (validate on seeds 7-9)")
ax1.set_ylim(0, 0.85)
ax1.set_title("Primary ablation: physics residuals ADD modest value on top of raw\n"
              "(raw+residual > raw for both models)", fontsize=10)
ax1.legend(fontsize=9, loc="upper right")

# panel 2: per-severity recall (raw+residual RF) — mild vs severe
sev = detail["per_severity_recall"]["random_forest|raw+residual"]
order = ["F1_mild", "F1_severe", "F2_mild", "F2_severe", "F3_mild",
         "F3_severe", "F4_mild", "F5_early", "F5_late"]
labels = [k for k in order if k in sev]
vals = [sev[k]["recall"] for k in labels]
ns_present = ["F4_severe"]
colors = ["#3a7d44" if "severe" in k or "late" in k else "#e08a2a" for k in labels]
y_pos = np.arange(len(labels))
ax2.barh(y_pos, vals, color=colors)
for i, (k, v) in enumerate(zip(labels, vals)):
    ax2.text(v + 0.01, i, f"{v:.2f} (n={sev[k]['n']})", va="center", fontsize=8)
ax2.set_yticks(y_pos); ax2.set_yticklabels(labels, fontsize=8)
ax2.set_xlim(0, 1.15); ax2.invert_yaxis()
ax2.set_xlabel("recall")
ax2.set_title("Per-severity recall (RF, raw+residual): mild cannot hide behind severe\n"
              "F4 severe = NOT SCORABLE (trips before a 5-min window)", fontsize=10)
fig.tight_layout()
fig.savefig(ROOT / "docs/figures/headline_diagnosis_ablation.png", dpi=150)
print("wrote docs/figures/headline_diagnosis_ablation.png")
