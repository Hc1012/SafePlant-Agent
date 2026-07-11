"""Deterministic few-shot selection (WEEK5_SPEC §3, decision c).

Exactly six examples, one per class {nominal, F1..F5}, drawn ONLY from the dev
seeds (0-6). Rule: the class-representative window is the one whose z-scored raw
feature vector is closest to that class's centroid (Euclidean), ties broken by
window_id. The SAME six window IDs are used in both ablation conditions.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..diagnose.features import raw_features
from ..diagnose.windows import CLASSES, extract_windows

DEV_SPLIT = "fit"        # seeds 0-6


def window_id(w) -> str:
    return f"{w.run_id}#{w.start_idx}"


def select_fewshot(split_root: str | Path) -> dict[str, str]:
    W = [w for w in extract_windows(split_root) if w.split == DEV_SPLIT]
    ids = np.array([window_id(w) for w in W])
    labels = np.array([w.label for w in W])
    X = np.array([raw_features(w.signals) for w in W])
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1.0
    Z = (X - mu) / sd
    chosen: dict[str, str] = {}
    for c in CLASSES:
        mask = labels == c
        Zc, idc = Z[mask], ids[mask]
        centroid = Zc.mean(0)
        d = np.linalg.norm(Zc - centroid, axis=1)
        order = np.lexsort((idc, d))          # nearest first; tie-break by id
        chosen[c] = str(idc[order[0]])
    return chosen
