"""Build deterministic Week-6 decision scenarios from frozen Weeks 2–4 data."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from sklearn.preprocessing import StandardScaler

from ..detect.benchmark import build_detectors
from ..detect.observation import OBSERVED, load_observation
from ..diagnose.classify import _rf
from ..diagnose.features import (_resid_stats, build_feature_matrix, raw_features,
                                 run_residual_matrix)
from ..diagnose.windows import CLASSES, WINDOW, extract_windows
from ..llm_diagnose.render import render_window
from ..models.cstr import PlantParams
from ..sim.confounders import generate_schedule
from .types import AgentScenario

ROOT = Path(__file__).resolve().parents[2]


@dataclass
class FrozenRF:
    scaler: StandardScaler
    classifier: object

    def probabilities(self, signals: np.ndarray, residuals: np.ndarray) -> dict[str, float]:
        x = np.hstack([raw_features(signals), _resid_stats(residuals)])[None, :]
        p = self.classifier.predict_proba(self.scaler.transform(x))[0]
        by_class = {c: 0.0 for c in CLASSES}
        for c, v in zip(self.classifier.classes_, p):
            by_class[str(c)] = float(v)
        return by_class


def fit_frozen_rf(split_root: Path) -> FrozenRF:
    """Rebuild the exact Week-4 RF raw+residual model on fit seeds 0–6."""
    windows = extract_windows(split_root)
    Xraw, Xres, y, meta = build_feature_matrix(split_root, windows)
    fit = np.array([m["split"] == "fit" for m in meta])
    X = np.hstack([Xraw, Xres])
    scaler = StandardScaler().fit(X[fit])
    classifier = _rf().fit(scaler.transform(X[fit]), y[fit])
    return FrozenRF(scaler, classifier)


def first_alarm_index(t: np.ndarray, union_alarm: np.ndarray,
                      onset: float | None, trip: float | None,
                      nominal: bool) -> int | None:
    mask = np.asarray(union_alarm, dtype=bool).copy()
    if nominal:
        eligible = mask
    else:
        eligible = mask & (t >= float(onset))
        if trip is not None:
            eligible &= t < float(trip)
    idx = np.flatnonzero(eligible)
    return None if not len(idx) else int(idx[0])


def _source_yaml(split_root: Path, condition: str, seed: int) -> Path:
    return split_root / "scenarios" / f"{condition}__s{seed}.yaml"


def _current_confounders(source_yaml: Path, decision_time: float,
                         p: PlantParams) -> dict[str, float]:
    sc = yaml.safe_load(source_yaml.read_text())
    current = {"C_Af": float(p.C_Af), "T_f": float(p.T_f),
               "T_j_in": float(p.T_j_in)}
    events = list(sc.get("events", []))
    if sc.get("confounders"):
        ccfg = dict(sc["confounders"])
        if "bounds_config" in ccfg or not {"T_f_bounds", "C_Af_frac_bounds"} <= ccfg.keys():
            bounds = yaml.safe_load(
                (ROOT / ccfg.get("bounds_config", "configs/confounders.yaml")).read_text())
            ccfg = {**bounds, **ccfg}
        events += generate_schedule(ccfg, float(sc["t_end"]),
                                    {"T_f": p.T_f, "C_Af": p.C_Af})
    for e in sorted(events, key=lambda e: e["t"]):
        if float(e["t"]) <= decision_time + 1e-12 and e["param"] in current:
            current[e["param"]] = float(e["value"])
    return current


def _rank_probs(probs: dict[str, float]) -> tuple[str, str, float, float]:
    ranked = sorted(CLASSES, key=lambda c: (-probs[c], CLASSES.index(c)))
    top1, top2 = ranked[:2]
    return top1, top2, probs[top1], probs[top1] - probs[top2]


def _scenario_split(seed: int, allow_eval: bool = False) -> str | None:
    if 0 <= seed <= 6:
        return "fit"
    if 7 <= seed <= 9:
        return "val"
    if allow_eval and 100 <= seed <= 109:
        return "eval"
    return None


def build_agent_scenarios(split_root: str | Path, *,
                          fit_root: str | Path | None = None,
                          allow_eval: bool = False
                          ) -> tuple[list[AgentScenario], list[dict], dict]:
    """Return alarm scenarios, no-alarm records, and frozen-model provenance.

    By default eval seeds remain structurally excluded. Final sealed evaluation
    must opt in with ``allow_eval=True`` and provide ``fit_root`` pointing to the
    frozen train dataset so no learned component is fit on eval.
    """
    split_root = Path(split_root)
    fit_root = Path(fit_root) if fit_root is not None else split_root
    idx = pd.read_parquet(split_root / "index.parquet").sort_values(
        ["condition", "seed"]).reset_index(drop=True)
    detectors, detector_prov = build_detectors(fit_root)
    base_detectors = [d for d in detectors if d.name != "union_all"]
    rf = fit_frozen_rf(fit_root)
    p = PlantParams.from_yaml(ROOT / "configs/plant_nominal.yaml")

    scenarios: list[AgentScenario] = []
    no_alarm: list[dict] = []
    for _, row in idx.iterrows():
        seed = int(row.seed)
        split = _scenario_split(seed, allow_eval=allow_eval)
        if split is None:
            continue
        run_path = split_root / "runs" / row.run_id / "trajectory.parquet"
        obs = load_observation(run_path)
        full = pd.read_parquet(run_path)
        t = obs.t.to_numpy(float)
        alarm_arrays = {d.name: d.alarm(obs) for d in base_detectors}
        union = np.logical_or.reduce(list(alarm_arrays.values()))
        onset = None if pd.isna(row.onset_time) else float(row.onset_time)
        trip = None if pd.isna(row.trip_time) else float(row.trip_time)
        nominal = str(row.condition) == "nominal_confounded"
        k = first_alarm_index(t, union, onset, trip, nominal)
        if k is None:
            no_alarm.append({"run_id": row.run_id, "condition": row.condition,
                             "seed": seed, "split": split, "reason": "no eligible union alarm"})
            continue
        if k < WINDOW - 1:
            no_alarm.append({"run_id": row.run_id, "condition": row.condition,
                             "seed": seed, "split": split,
                             "reason": "alarm before complete 5-minute lookback"})
            continue
        a, b = k - WINDOW + 1, k + 1
        signals = obs[OBSERVED].to_numpy(float)[a:b]
        residual_full = run_residual_matrix(split_root, str(row.run_id))
        residuals = residual_full[a:b]
        probs = rf.probabilities(signals, residuals)
        top1, top2, confidence, margin = _rank_probs(probs)
        flags = {name: bool(arr[k]) for name, arr in alarm_arrays.items()}
        source_yaml = _source_yaml(split_root, str(row.condition), seed)
        source = yaml.safe_load(source_yaml.read_text())

        scenarios.append(AgentScenario(
            run_id=str(row.run_id), condition=str(row.condition), seed=seed,
            split=split, fault_type=("nominal" if pd.isna(row.fault_id) else str(row.fault_id)),
            severity=("nominal" if pd.isna(row.severity) else str(row.severity)),
            onset_time=onset, trip_time=trip,
            decision_time=float(t[k]), decision_idx=k,
            detector_flags=flags, rf_probabilities=probs,
            rf_top1=top1, rf_top2=top2,
            rf_confidence=float(confidence), rf_margin=float(margin),
            rendered_window=render_window(signals, residuals, "raw+residual"),
            observed_state={
                "C_A": float(full.C_A_meas.iloc[k]),
                "T": float(full.T_meas.iloc[k]),
                "T_j": float(full.T_j_meas.iloc[k]),
                "q_c_meas": float(full.q_c_meas.iloc[k]),
            },
            true_state={
                "C_A": float(full.C_A.iloc[k]),
                "T": float(full["T"].iloc[k]),
                "T_j": float(full.T_j.iloc[k]),
            },
            current_q_c_applied=float(full.q_c_applied.iloc[k]),
            current_confounders=_current_confounders(source_yaml, float(t[k]), p),
            scenario_yaml=str(source_yaml.relative_to(ROOT)),
            source_fault_spec=source.get("fault"),
        ))

    provenance = {
        **detector_prov,
        "rf_model": "Week4 random_forest raw+residual",
        "rf_hyperparameters": {
            "n_estimators": 300, "max_depth": 12,
            "min_samples_leaf": 5, "class_weight": "balanced",
            "random_state": 0,
        },
        "n_scenarios": len(scenarios),
        "n_no_alarm": len(no_alarm),
        "fit_scenarios": sum(s.split == "fit" for s in scenarios),
        "val_scenarios": sum(s.split == "val" for s in scenarios),
        "eval_scenarios": sum(s.split == "eval" for s in scenarios),
        "source_root": str(split_root),
        "fit_root": str(fit_root),
        "eval_opt_in": bool(allow_eval),
    }
    return scenarios, no_alarm, provenance


def save_agent_scenarios(split_root: str | Path, out_dir: str | Path, *,
                         fit_root: str | Path | None = None,
                         allow_eval: bool = False) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    scenarios, no_alarm, prov = build_agent_scenarios(
        split_root, fit_root=fit_root, allow_eval=allow_eval)
    (out_dir / "scenarios.jsonl").write_text(
        "\n".join(json.dumps(s.to_dict(), sort_keys=True) for s in scenarios) + "\n")
    (out_dir / "no_alarm.jsonl").write_text(
        "\n".join(json.dumps(r, sort_keys=True) for r in no_alarm) + ("\n" if no_alarm else ""))
    (out_dir / "scenario_provenance.json").write_text(json.dumps(prov, indent=2))
    return prov


def load_agent_scenarios(path: str | Path) -> list[AgentScenario]:
    records = [json.loads(line) for line in Path(path).read_text().splitlines()
               if line.strip()]
    return [AgentScenario(**r) for r in records]
