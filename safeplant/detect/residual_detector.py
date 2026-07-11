"""Residual monitors (WEEK3_SPEC §3-5), calibrated under the SAME locked split
as the MSPC baseline: fit residual baseline on nominal seeds 0-6, calibrate
limits+persistence on 7-8, report FAR on seed 9. No fault run touches a limit.

Process monitor: Mahalanobis² of the 3-vector process residual against its
nominal mean/covariance (so the thin mass-balance channel, std ~5e-3, is
properly weighted). Actuator monitor: standardized squared scalar residual.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..models.cstr import PlantParams
from .dataset_access import (CAL_SEEDS, FAR_REPORT_SEEDS, FIT_SEEDS, runs_for)
from .observation import load_observation
from .residuals import actuator_residual, process_residual
from .rule import (FAR_BUDGET, PER_SAMPLE_PCT, calibrate_persistence,
                   gated_alarm)

NOMINAL = "nominal_confounded"


@dataclass
class ResidualMonitors:
    p: PlantParams
    proc_mean_: np.ndarray = field(default=None)
    proc_cov_inv_: np.ndarray = field(default=None)
    act_mean_: float = 0.0
    act_var_: float = 1.0
    proc_limit_: float = float("nan")
    act_limit_: float = float("nan")
    persistence_N_: int = 1

    # ---- statistics ----------------------------------------------------
    def proc_stat(self, df) -> np.ndarray:
        r = process_residual(df, self.p)[1:]              # drop undefined row 0
        d = r - self.proc_mean_
        m = np.einsum("ij,jk,ik->i", d, self.proc_cov_inv_, d)  # Mahalanobis²
        return np.concatenate([[0.0], m])                 # realign to length n

    def act_stat(self, df) -> np.ndarray:
        ra = actuator_residual(df)
        return (ra - self.act_mean_) ** 2 / self.act_var_

    # ---- fit + calibrate on the locked split ---------------------------
    def fit(self, split_root: Path) -> "ResidualMonitors":
        R = []
        A = []
        for path in runs_for(split_root, NOMINAL, FIT_SEEDS):
            df = load_observation(path)
            R.append(process_residual(df, self.p)[1:])
            A.append(actuator_residual(df))
        R = np.vstack(R)
        A = np.concatenate(A)
        self.proc_mean_ = R.mean(axis=0)
        self.proc_cov_inv_ = np.linalg.inv(np.cov(R, rowvar=False))
        self.act_mean_ = float(A.mean())
        self.act_var_ = float(A.var(ddof=1))
        return self

    def set_limits_and_calibrate(self, split_root: Path,
                                 per_sample_pct=PER_SAMPLE_PCT,
                                 far_budget=FAR_BUDGET) -> dict:
        # per-sample limits from FIT-nominal statistics (a priori percentile)
        fit_proc = np.concatenate(
            [self.proc_stat(load_observation(p))
             for p in runs_for(split_root, NOMINAL, FIT_SEEDS)])
        fit_act = np.concatenate(
            [self.act_stat(load_observation(p))
             for p in runs_for(split_root, NOMINAL, FIT_SEEDS)])
        self.proc_limit_ = float(np.percentile(fit_proc, per_sample_pct))
        self.act_limit_ = float(np.percentile(fit_act, per_sample_pct))

        # persistence N calibrated on nominal 7-8 (union of the two monitors)
        cal = [(self.proc_stat(load_observation(p)),
                self.act_stat(load_observation(p)))
               for p in runs_for(split_root, NOMINAL, CAL_SEEDS)]
        self.persistence_N_ = calibrate_persistence(
            cal, self.proc_limit_, self.act_limit_, far_budget)

        # report FAR on held-out nominal seed 9 (report only), per monitor
        fl = tot = pfl = afl = 0
        for path in runs_for(split_root, NOMINAL, FAR_REPORT_SEEDS):
            df = load_observation(path)
            u, ap, aa = gated_alarm(self.proc_stat(df), self.act_stat(df),
                                    self.proc_limit_, self.act_limit_,
                                    self.persistence_N_)
            fl += int(u.sum()); tot += len(u)
            pfl += int(ap.sum()); afl += int(aa.sum())
        return {"persistence_N": self.persistence_N_,
                "far_union": fl / tot, "far_process": pfl / tot,
                "far_actuator": afl / tot, "far_budget": far_budget,
                "far_within_budget": (fl / tot) <= far_budget}

    def monitor_hash(self) -> str:
        payload = {"proc_mean": np.round(self.proc_mean_, 8).tolist(),
                   "proc_cov_inv": np.round(self.proc_cov_inv_, 6).tolist(),
                   "act_mean": round(self.act_mean_, 8),
                   "act_var": round(self.act_var_, 8),
                   "proc_limit": round(self.proc_limit_, 6),
                   "act_limit": round(self.act_limit_, 6),
                   "N": self.persistence_N_}
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
