"""Locked helpers for the final sealed evaluation on seeds 100--109.

Nothing in this module is used by training, development, or validation.  The
entry-point script opts into eval explicitly only after docs/FINAL_EVAL_SPEC.md
has been frozen.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, f1_score, recall_score
from sklearn.preprocessing import StandardScaler

from .agent.offline_eval import run_offline, save_offline_results
from .agent.scenarios import save_agent_scenarios
from .detect.benchmark import build_detectors
from .detect.dataset_access import runs_for, trip_time_for
from .detect.observation import load_observation
from .detect.rule import pre_trip_mask
from .diagnose.classify import _rf
from .diagnose.features import build_feature_matrix
from .diagnose.windows import CLASSES, _TYPE, extract_windows


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dataset_summary(eval_root: str | Path) -> dict:
    eval_root = Path(eval_root)
    manifest = json.loads((eval_root / "dataset_manifest.json").read_text())
    idx = pd.read_parquet(eval_root / "index.parquet")
    return {
        **manifest,
        "trip_count": int(idx.trip_fired.sum()),
        "trip_counts_by_condition": {
            str(k): int(v) for k, v in
            idx.groupby("condition").trip_fired.sum().sort_index().items()
        },
        "outcome_counts_by_condition": {
            str(cond): {
                "n": int(len(g)),
                "trips": int(g.trip_fired.sum()),
                "mean_peak_T": round(float(g.T_peak_dense.mean()), 6),
            }
            for cond, g in idx.groupby("condition", sort=True)
        },
    }


def score_detection_eval(train_root: str | Path,
                         eval_root: str | Path) -> tuple[pd.DataFrame, dict]:
    """Apply train-fitted frozen detectors to eval with paired same-seed scoring."""
    train_root, eval_root = Path(train_root), Path(eval_root)
    idx = pd.read_parquet(eval_root / "index.parquet")
    conditions = [c for c in sorted(idx.condition.unique())
                  if c != "nominal_confounded"]
    seeds = sorted(int(s) for s in idx.seed.unique())
    detectors, prov = build_detectors(train_root)
    rows: list[dict] = []

    for cond in conditions:
        sub = idx[idx.condition == cond]
        onset = (float(sub.onset_time.iloc[0])
                 if not pd.isna(sub.onset_time.iloc[0]) else 0.0)
        n_trip = int(sub.trip_fired.sum())
        for d in detectors:
            det = 0
            lats: list[float] = []
            beats = fault_only = fault_earlier = nom_alarm = 0
            for seed in seeds:
                fpath = runs_for(eval_root, cond, [seed])[0]
                npath = runs_for(eval_root, "nominal_confounded", [seed])[0]
                fdf, ndf = load_observation(fpath), load_observation(npath)
                t = fdf.t.to_numpy(float)
                nt = ndf.t.to_numpy(float)
                tt = trip_time_for(eval_root, fpath)
                horizon = pre_trip_mask(t, tt) & (t >= onset)
                nhorizon = pre_trip_mask(nt, tt) & (nt >= onset)
                fa, na = d.alarm(fdf), d.alarm(ndf)
                f_fired = np.where(fa & horizon)[0]
                n_fired = np.where(na & nhorizon)[0]
                if len(f_fired):
                    det += 1
                    t_det = float(t[f_fired[0]])
                    lats.append(t_det - onset)
                    if tt is not None and t_det < tt:
                        beats += 1
                if len(n_fired):
                    nom_alarm += 1
                if len(f_fired) and not len(n_fired):
                    fault_only += 1
                elif len(f_fired) and len(n_fired) and t[f_fired[0]] < nt[n_fired[0]]:
                    fault_earlier += 1
            rows.append({
                "method": d.name,
                "family": d.family,
                "condition": cond,
                "far_train_seed9": round(float(d.far_seed9), 4),
                "detect_rate": f"{det}/{len(seeds)}",
                "matched_nominal_alarm": f"{nom_alarm}/{len(seeds)}",
                "fault_only": f"{fault_only}/{len(seeds)}",
                "fault_earlier": f"{fault_earlier}/{len(seeds)}",
                "fault_advantage": f"{fault_only + fault_earlier}/{len(seeds)}",
                "median_latency_min": (round(float(np.median(lats)), 1)
                                       if lats else None),
                "beats_trip": (f"{beats}/{n_trip}" if n_trip > 0 else "N/A"),
                "n_trip_runs": n_trip,
            })
    table = pd.DataFrame(rows)
    results_hash = hashlib.sha256(table.to_csv(index=False).encode()).hexdigest()
    return table, {
        **prov,
        "score_root": str(eval_root),
        "fit_root": str(train_root),
        "eval_seeds": seeds,
        "results_sha256": results_hash,
    }


def score_diagnosis_eval(train_root: str | Path,
                         eval_root: str | Path) -> dict:
    """Fit the frozen Week-4 RF on train 0--6 and score eligible eval windows."""
    train_root, eval_root = Path(train_root), Path(eval_root)
    train_w = extract_windows(train_root)
    eval_w = [w for w in extract_windows(eval_root, include_eval=True)
              if w.split == "eval"]
    Xtr_raw, Xtr_res, ytr, mtr = build_feature_matrix(train_root, train_w)
    Xev_raw, Xev_res, yev, mev = build_feature_matrix(eval_root, eval_w)
    fit = np.array([m["split"] == "fit" for m in mtr])
    Xtr = np.hstack([Xtr_raw, Xtr_res])
    Xev = np.hstack([Xev_raw, Xev_res])
    scaler = StandardScaler().fit(Xtr[fit])
    clf = _rf().fit(scaler.transform(Xtr[fit]), ytr[fit])
    pred = clf.predict(scaler.transform(Xev))

    macro = f1_score(yev, pred, labels=CLASSES, average="macro", zero_division=0)
    rec = recall_score(yev, pred, labels=CLASSES, average=None, zero_division=0)
    per_sev: dict[str, dict] = {}
    for ft in ["F1", "F2", "F3", "F4", "F5"]:
        for sev in ["mild", "severe", "early", "late"]:
            mask = np.array([m["fault_type"] == ft and m["severity"] == sev
                             for m in mev])
            if not mask.any():
                continue
            per_sev[f"{ft}_{sev}"] = {
                "n": int(mask.sum()),
                "recall": round(float((pred[mask] == ft).mean()), 3),
            }

    support: dict[str, int] = {}
    for w in eval_w:
        key = f"{w.condition}|{w.severity}"
        support[key] = support.get(key, 0) + 1
    have = {w.condition for w in eval_w}
    not_scorable = sorted(c for c, (ft, _) in _TYPE.items()
                          if ft != "nominal" and c not in have)
    payload = {
        "model": "random_forest",
        "features": "raw+residual",
        "fit_seeds": list(range(7)),
        "eval_seeds": list(range(100, 110)),
        "n_eval_windows": int(len(yev)),
        "macro_f1": round(float(macro), 4),
        "per_class_recall": {c: round(float(r), 3)
                             for c, r in zip(CLASSES, rec)},
        "per_severity_recall": per_sev,
        "confusion": confusion_matrix(yev, pred, labels=CLASSES).tolist(),
        "classes": CLASSES,
        "support_by_condition_severity": dict(sorted(support.items())),
        "not_scorable": not_scorable,
    }
    payload["results_sha256"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return payload


def build_eval_scenarios(train_root: str | Path, eval_root: str | Path,
                         out_dir: str | Path) -> dict:
    return save_agent_scenarios(eval_root, out_dir, fit_root=train_root,
                                allow_eval=True)


def run_eval_baselines(scenarios_path: str | Path,
                       out_dir: str | Path) -> tuple[list[dict], dict]:
    records, summary = run_offline(scenarios_path, split="eval")
    save_offline_results(records, summary, out_dir)
    return records, summary


def write_release_manifest(final_dir: str | Path, *, status: str,
                           extra: dict | None = None) -> dict:
    final_dir = Path(final_dir)
    exclude = {"release_manifest.json"}
    hashes = {
        str(p.relative_to(final_dir)).replace("\\", "/"): sha256_file(p)
        for p in sorted(final_dir.rglob("*"))
        if p.is_file() and p.name not in exclude
    }
    manifest = {"status": status, "files_sha256": hashes, **(extra or {})}
    (final_dir / "release_manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest
