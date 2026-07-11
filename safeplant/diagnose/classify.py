"""Classical diagnosis baselines + the primary ablation (WEEK4_SPEC §3-4).

Two classical models with FIXED, documented hyperparameters. Feature scaling is
fit on the TRAIN split only. Fit on seeds 0-6, validate once on 7-9; eval sealed.

Primary ablation (decision e): raw  vs  raw+residual (same raw block in both,
residual block added only in the second). Residual-only is secondary.

Metrics: macro-F1 (headline), per-class recall, per-SEVERITY recall (so a strong
severe case cannot hide weak mild), and confusion matrices. F4 severe is NOT
SCORABLE (no eligible windows) and is reported as such, never as diagnosed.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score, recall_score
from sklearn.preprocessing import StandardScaler

from .windows import CLASSES

# Fixed, documented hyperparameters (NOT tuned on validation).
def _logreg():
    return LogisticRegression(C=1.0, max_iter=5000, class_weight="balanced",
                              random_state=0)

def _rf():
    return RandomForestClassifier(n_estimators=300, max_depth=12,
                                  min_samples_leaf=5, class_weight="balanced",
                                  random_state=0, n_jobs=1)

MODELS = {"logreg": _logreg, "random_forest": _rf}


def _feature_conditions(Xraw, Xres):
    return {
        "raw": Xraw,                                  # baseline
        "raw+residual": np.hstack([Xraw, Xres]),      # PRIMARY ablation target
        "residual_only": Xres,                        # secondary
    }


def run_ablation(Xraw, Xres, y, meta) -> tuple[pd.DataFrame, dict]:
    split = np.array([m["split"] for m in meta])
    sev = np.array([m["severity"] for m in meta])
    ftype = np.array([m["fault_type"] for m in meta])
    fit_m, val_m = split == "fit", split == "val"
    conds = _feature_conditions(Xraw, Xres)

    rows = []
    per_class = {}
    per_sev = {}
    confusions = {}
    for mname, mk in MODELS.items():
        for cname, X in conds.items():
            sc = StandardScaler().fit(X[fit_m])       # scaler on TRAIN only
            clf = mk().fit(sc.transform(X[fit_m]), y[fit_m])
            pred = clf.predict(sc.transform(X[val_m]))
            yv = y[val_m]
            macro = f1_score(yv, pred, labels=CLASSES, average="macro",
                             zero_division=0)
            rows.append({"model": mname, "features": cname,
                         "n_features": X.shape[1],
                         "macro_f1": round(float(macro), 4)})
            key = f"{mname}|{cname}"
            # per-class recall
            rec = recall_score(yv, pred, labels=CLASSES, average=None,
                               zero_division=0)
            per_class[key] = {c: round(float(r), 3) for c, r in zip(CLASSES, rec)}
            # per-severity recall (within each fault type, on val)
            svd = {}
            for ft in ["F1", "F2", "F3", "F4", "F5"]:
                for s in ["mild", "severe", "early", "late"]:
                    mask = val_m & (ftype == ft) & (sev == s)
                    if mask.sum() == 0:
                        continue
                    p = clf.predict(sc.transform(X[mask]))
                    svd[f"{ft}_{s}"] = {
                        "n": int(mask.sum()),
                        "recall": round(float((p == ft).mean()), 3)}
            per_sev[key] = svd
            if cname in ("raw", "raw+residual"):
                confusions[key] = confusion_matrix(
                    yv, pred, labels=CLASSES).tolist()

    table = pd.DataFrame(rows)
    payload = {"macro": table.to_dict("records"), "per_class": per_class,
               "per_severity": per_sev}
    results_hash = hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode()).hexdigest()
    detail = {"per_class_recall": per_class, "per_severity_recall": per_sev,
              "confusions": confusions, "classes": CLASSES,
              "not_scorable": ["f4_supply_severe"],
              "results_sha256": results_hash}
    return table, detail
