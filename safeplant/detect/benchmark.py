"""Detection benchmark (WEEK3_SPEC §4, Part C).

Assembles the frozen detectors from both families and scores them on all train
fault conditions. Every detection number is reported ALONGSIDE the detector's
held-out FAR so a rate is never read as a clean catch. Scoring is truncated at
the trip; the `beats_trip` metric uses the actual number of tripping runs as
its denominator (N/A when a condition never trips).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from ..models.cstr import PlantParams
from .baseline import fit_baseline
from .dataset_access import runs_for, trip_time_for
from .observation import load_observation
from .residual_detector import ResidualMonitors
from .rule import persistence_alarm, pre_trip_mask

DT = 0.1


@dataclass
class Detector:
    name: str
    family: str
    alarm: Callable          # df -> bool array (per-sample gated alarm)
    far_seed9: float         # held-out FAR (reported alongside detections)


def build_detectors(split_root: Path) -> tuple[list[Detector], dict]:
    """Fit both families on the locked split; return frozen detectors + a
    provenance dict. Part A (MSPC) is used EXACTLY as committed."""
    split_root = Path(split_root)
    p = PlantParams.from_yaml(Path("configs/plant_nominal.yaml"))

    fitA = fit_baseline(split_root)
    m, Na = fitA["model"], fitA["persistence_N"]

    mon = ResidualMonitors(p).fit(split_root)
    farB = mon.set_limits_and_calibrate(split_root)
    Nb = mon.persistence_N_

    def far9(alarm) -> float:
        fl = tot = 0
        for path in runs_for(split_root, "nominal_confounded", [9]):
            a = alarm(load_observation(path))
            fl += int(a.sum()); tot += len(a)
        return fl / tot

    def mk_t2(df):
        T2, _ = m.statistics(df[["C_A_meas", "T_meas", "T_j_meas", "u_cmd",
                                 "q_c_meas"]].to_numpy(float))
        return persistence_alarm(T2 > m.T2_limit_, Na)

    def mk_spe(df):
        _, SPE = m.statistics(df[["C_A_meas", "T_meas", "T_j_meas", "u_cmd",
                                  "q_c_meas"]].to_numpy(float))
        return persistence_alarm(SPE > m.SPE_limit_, Na)

    def mk_proc(df):
        return persistence_alarm(mon.proc_stat(df) > mon.proc_limit_, Nb)

    def mk_act(df):
        return persistence_alarm(mon.act_stat(df) > mon.act_limit_, Nb)

    base_dets = [
        Detector("T2", "MSPC", mk_t2, far9(mk_t2)),
        Detector("SPE", "MSPC", mk_spe, far9(mk_spe)),
        Detector("process_residual", "residual", mk_proc, far9(mk_proc)),
        Detector("actuator_residual", "residual", mk_act, far9(mk_act)),
    ]

    def mk_union(df):
        a = np.zeros(len(df), dtype=bool)
        for d in base_dets:
            a = a | d.alarm(df)
        return a
    dets = base_dets + [Detector("union_all", "combined", mk_union, far9(mk_union))]

    prov = {"mspc_model_hash": m.model_hash(), "mspc_N": Na,
            "residual_monitor_hash": mon.monitor_hash(), "residual_N": Nb,
            "mspc_far9": fitA["far_union"], "residual_far9": farB["far_union"]}
    return dets, prov


def score(split_root: Path, conditions: list[str]) -> tuple[pd.DataFrame, dict]:
    split_root = Path(split_root)
    idx = pd.read_parquet(split_root / "index.parquet")
    dets, prov = build_detectors(split_root)
    seeds = sorted(idx.seed.unique())
    rows = []
    for cond in conditions:
        sub = idx[idx.condition == cond]
        onset = float(sub.onset_time.iloc[0]) if not pd.isna(
            sub.onset_time.iloc[0]) else 0.0
        n_trip = int(sub.trip_fired.sum())
        for d in dets:
            det = 0
            lats = []
            beats = 0
            for seed in seeds:
                path = runs_for(split_root, cond, [seed])[0]
                df = load_observation(path)
                t = df.t.to_numpy(float)
                tt = trip_time_for(split_root, path)
                a = d.alarm(df)
                mask = pre_trip_mask(t, tt) & (t >= onset)   # pre-trip, post-onset
                fired = np.where(a & mask)[0]
                if len(fired):
                    det += 1
                    t_det = t[fired[0]]
                    lats.append(t_det - onset)
                    if tt is not None and t_det < tt:
                        beats += 1
            rows.append({
                "method": d.name, "family": d.family, "condition": cond,
                "far_seed9": round(d.far_seed9, 4),
                "detect_rate": f"{det}/{len(seeds)}",
                "median_latency_min": round(float(np.median(lats)), 1) if lats else None,
                "beats_trip": (f"{beats}/{n_trip}" if n_trip > 0 else "N/A"),
                "n_trip_runs": n_trip,
            })
    table = pd.DataFrame(rows)
    results_hash = hashlib.sha256(
        table.to_csv(index=False).encode()).hexdigest()
    prov["results_sha256"] = results_hash
    return table, prov
