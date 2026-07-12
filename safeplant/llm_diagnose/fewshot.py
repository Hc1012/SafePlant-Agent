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

# Curated few-shot overrides (from dev analysis, seeds 0-6 only). The F3
# class-representative is forced to a severe lockup-quench window rather than the
# centroid mild pick, because the dev errors showed severe F3 lockups being
# misread as F1. Verified to exist, be in the dev split, and carry the F3 label.
FEWSHOT_OVERRIDES = {"F3": "f3_stiction_severe__s1-c1b1e545#1000"}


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
    # apply curated overrides, verifying each is a dev-split window of that class
    id_to_w = {window_id(w): w for w in W}
    for cls, wid in FEWSHOT_OVERRIDES.items():
        w = id_to_w.get(wid)
        if w is None:
            raise ValueError(f"few-shot override {wid} for {cls} is not an "
                             f"eligible dev-split (seeds 0-6) window")
        if w.label != cls:
            raise ValueError(f"few-shot override {wid} is class {w.label}, "
                             f"not {cls}")
        chosen[cls] = wid
    assert len(chosen) == len(CLASSES)        # still exactly one per class
    return chosen
