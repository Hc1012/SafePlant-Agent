"""Deterministic balanced DEV scoring subset (dev only; validation unchanged).

72 windows from the fit split (seeds 0-6), balanced by class/severity, EXCLUDING
the six few-shot window IDs, distributed deterministically across seeds 0-6 by
round-robin. The same window IDs are used in both ablation conditions (the IDs
are condition-independent; only the rendering differs). This is the DEV "training
loss" sample — the full validation on seeds 7-9 stays at all 320 windows.

Composition (72):
  nominal 12 | F1 6+6 | F2 6+6 | F3 6+6 | F4 12 (mild; severe not scorable)
  | F5 6 early + 6 late
"""
from __future__ import annotations

from pathlib import Path

from .fewshot import select_fewshot, window_id
from ..diagnose.windows import extract_windows

DEV_SPLIT = "fit"
SEEDS = list(range(7))                      # 0..6

# (fault_type, severity, count)
BUCKETS = [
    ("nominal", "nominal", 12),
    ("F1", "mild", 6), ("F1", "severe", 6),
    ("F2", "mild", 6), ("F2", "severe", 6),
    ("F3", "mild", 6), ("F3", "severe", 6),
    ("F4", "mild", 12),
    ("F5", "early", 6), ("F5", "late", 6),
]
DEV_SUBSET_SIZE = sum(n for *_, n in BUCKETS)     # 72


def _round_robin(by_seed: dict[int, list[str]], n: int, start: int = 0) -> list[str]:
    """Pick n IDs, one per seed cycling from `start` in ascending order (wrapping),
    skipping exhausted seeds — a deterministic even spread across seeds 0-6.
    `start` is rotated per bucket so the light seed differs each time."""
    order = [(start + k) % 7 for k in range(7)]
    idx = {s: 0 for s in SEEDS}
    picked: list[str] = []
    while len(picked) < n:
        progressed = False
        for s in order:
            if len(picked) >= n:
                break
            lst = by_seed.get(s, [])
            if idx[s] < len(lst):
                picked.append(lst[idx[s]]); idx[s] += 1; progressed = True
        if not progressed:
            break                                  # eligible pool exhausted
    return picked


def select_dev_subset(split_root: str | Path) -> list[str]:
    split_root = Path(split_root)
    fewshot_ids = set(select_fewshot(split_root).values())
    W = [w for w in extract_windows(split_root) if w.split == DEV_SPLIT]
    chosen: list[str] = []
    for k, (ftype, sev, n) in enumerate(BUCKETS):
        elig = [w for w in W if w.fault_type == ftype and w.severity == sev
                and window_id(w) not in fewshot_ids]
        by_seed: dict[int, list[str]] = {}
        for w in sorted(elig, key=window_id):       # deterministic within seed
            by_seed.setdefault(w.seed, []).append(window_id(w))
        picked = _round_robin(by_seed, n, start=k % 7)   # rotate start per bucket
        if len(picked) < n:
            raise ValueError(
                f"dev bucket {ftype}/{sev} needs {n} but only {len(picked)} "
                f"eligible windows exist (after few-shot exclusion)")
        chosen.extend(picked)
    assert len(chosen) == DEV_SUBSET_SIZE == len(set(chosen))
    return chosen


def dev_plan(split_root: str | Path) -> dict:
    ids = select_dev_subset(split_root)
    return {"n_windows": len(ids), "buckets": BUCKETS,
            "calls_per_condition": len(ids), "conditions": 2,
            "dev_api_calls": len(ids) * 2}
