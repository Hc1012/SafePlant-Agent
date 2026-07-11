"""Classical multivariate SPC baseline (WEEK3_SPEC §2): PCA + Hotelling T²
+ SPE/Q, with empirical control limits.

Fit on nominal only. The retained-component rule (>= 95 % variance) is FROZEN:
if it retains all five components and empties the SPE residual subspace, that
is reported as a finding, not patched (correction 2).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

import numpy as np


@dataclass
class MSPCModel:
    var_threshold: float = 0.95
    # fitted state
    mean_: np.ndarray = field(default=None)
    std_: np.ndarray = field(default=None)
    eigvals_: np.ndarray = field(default=None)   # descending, correlation-matrix
    loadings_: np.ndarray = field(default=None)  # (p, p), columns = PCs
    k_: int = 0                                   # retained components
    var_explained_: float = 0.0                  # cumulative at k_
    T2_limit_: float = float("nan")
    SPE_limit_: float = float("nan")
    per_sample_pct_: float = float("nan")

    def fit(self, Z: np.ndarray) -> "MSPCModel":
        Z = np.asarray(Z, dtype=float)
        self.mean_ = Z.mean(axis=0)
        self.std_ = Z.std(axis=0, ddof=1)
        self.std_[self.std_ == 0] = 1.0
        Zs = (Z - self.mean_) / self.std_
        C = np.cov(Zs, rowvar=False)              # correlation matrix (standardized)
        vals, vecs = np.linalg.eigh(C)
        order = np.argsort(vals)[::-1]
        self.eigvals_ = vals[order]
        self.loadings_ = vecs[:, order]
        cum = np.cumsum(self.eigvals_) / np.sum(self.eigvals_)
        # smallest k reaching the frozen threshold (FROZEN — not tuned)
        self.k_ = int(np.searchsorted(cum, self.var_threshold) + 1)
        self.k_ = min(self.k_, Z.shape[1])
        self.var_explained_ = float(cum[self.k_ - 1])
        return self

    def statistics(self, Z: np.ndarray):
        """Return (T2, SPE) per sample. SPE is identically zero when k_ == p."""
        Zs = (np.asarray(Z, dtype=float) - self.mean_) / self.std_
        P = self.loadings_[:, : self.k_]          # (p, k)
        lam = self.eigvals_[: self.k_]
        scores = Zs @ P                           # (n, k)
        T2 = np.sum(scores**2 / lam, axis=1)
        recon = scores @ P.T
        resid = Zs - recon
        SPE = np.sum(resid**2, axis=1)
        return T2, SPE

    def set_limits(self, T2_cal: np.ndarray, SPE_cal: np.ndarray,
                   per_sample_pct: float) -> "MSPCModel":
        """Per-sample limits from an empirical percentile of calibration-nominal
        statistics. Persistence (the N-gate) is applied downstream."""
        self.per_sample_pct_ = float(per_sample_pct)
        self.T2_limit_ = float(np.percentile(T2_cal, per_sample_pct))
        self.SPE_limit_ = float(np.percentile(SPE_cal, per_sample_pct))
        return self

    # ---- identity / provenance ----------------------------------------
    def spe_is_degenerate(self) -> bool:
        return self.k_ >= len(self.eigvals_)

    def model_hash(self) -> str:
        payload = {
            "var_threshold": self.var_threshold,
            "mean": np.round(self.mean_, 10).tolist(),
            "std": np.round(self.std_, 10).tolist(),
            "eigvals": np.round(self.eigvals_, 10).tolist(),
            "loadings": np.round(np.abs(self.loadings_), 10).tolist(),  # sign-agnostic
            "k": self.k_,
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode()).hexdigest()

    def summary(self) -> dict:
        return {"k_retained": self.k_, "n_components": len(self.eigvals_),
                "var_explained_at_k": round(self.var_explained_, 4),
                "eigenvalues": np.round(self.eigvals_, 4).tolist(),
                "spe_degenerate": self.spe_is_degenerate(),
                "T2_limit": self.T2_limit_, "SPE_limit": self.SPE_limit_,
                "per_sample_pct": self.per_sample_pct_,
                "model_hash": self.model_hash()}
