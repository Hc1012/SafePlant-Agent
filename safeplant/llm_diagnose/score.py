"""Cached scorer + metrics (WEEK5_SPEC §5). Reuses the Week-4 honest metrics
(macro-F1, per-class recall, per-severity recall, confusion matrix). Failures
are scored incorrect, never dropped (decision e)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, f1_score, recall_score

from .bundle import PromptBundle
from .cache import ResponseCache, cache_key
from .client import call_diagnosis
from .fewshot import window_id
from .parse import Parsed, parse_message, scored_prediction
from .render import render_window
from ..diagnose.features import run_residual_matrix
from ..diagnose.windows import CLASSES, extract_windows


def _windows_for_split(split_root, split):
    return [w for w in extract_windows(split_root) if w.split == split]


def score_split(split_root, bundle: PromptBundle, condition: str, split: str,
                cache_path, call_api=True, window_ids=None) -> dict:
    """Score every window in `split` for `condition`, using the cache first and
    only calling the API on a miss (if call_api). Returns metrics + provenance.

    window_ids: if given, restrict scoring to that explicit set of window IDs
    (used ONLY by dev to score a deterministic 72-window subset). When None
    (validation), ALL windows in the split are scored — validation is unchanged.
    """
    split_root = Path(split_root)
    cache = ResponseCache(cache_path)
    W = _windows_for_split(split_root, split)
    if window_ids is not None:
        keep = set(window_ids)
        W = [w for w in W if window_id(w) in keep]
    resid_cache: dict = {}
    gold, pred, sev, ftype, statuses = [], [], [], [], []
    usage_totals = {"input_tokens": 0, "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 0, "output_tokens": 0}
    for w in W:
        wid = window_id(w)
        key = cache_key(wid, condition, bundle.bundle_hash)
        rec = cache.get(key)
        if rec is None:
            if not call_api:
                raise RuntimeError(f"cache miss and call_api=False: {key}")
            seg = None
            if condition == "raw+residual":
                if w.run_id not in resid_cache:
                    resid_cache[w.run_id] = run_residual_matrix(split_root, w.run_id)
                seg = resid_cache[w.run_id][w.start_idx:w.start_idx + w.signals.shape[0]]
            qtext = render_window(w.signals, seg, condition)
            out = call_diagnosis(bundle.system_for(condition),
                                 bundle.user_for(qtext), bundle)
            p = parse_message(out["response"])
            rec = {"window_id": wid, "condition": condition,
                   "bundle_hash": bundle.bundle_hash, "gold": w.label,
                   "requested_model": out["requested_model"],
                   "returned_model": out["returned_model"],
                   "settings": out["settings"], "raw_response": out["response"],
                   "usage": out["usage"],
                   "fault_class": p.fault_class, "confidence": p.confidence,
                   "reason": p.reason, "status": p.status}
            cache.put(key, rec)
        p = Parsed(rec["fault_class"], rec.get("confidence"), rec.get("reason"),
                   rec["status"])
        for k in usage_totals:
            usage_totals[k] += (rec.get("usage") or {}).get(k, 0)
        gold.append(w.label); pred.append(scored_prediction(p))
        sev.append(w.severity); ftype.append(w.fault_type); statuses.append(p.status)

    gold = np.array(gold); pred = np.array(pred)
    sev = np.array(sev); ftype = np.array(ftype)
    macro = f1_score(gold, pred, labels=CLASSES, average="macro", zero_division=0)
    per_class = {c: round(float(r), 3) for c, r in
                 zip(CLASSES, recall_score(gold, pred, labels=CLASSES,
                                           average=None, zero_division=0))}
    per_sev = {}
    for ft in ["F1", "F2", "F3", "F4", "F5"]:
        for s in ["mild", "severe", "early", "late"]:
            m = (ftype == ft) & (sev == s)
            if m.sum():
                per_sev[f"{ft}_{s}"] = {"n": int(m.sum()),
                                        "recall": round(float((pred[m] == ft).mean()), 3)}
    conf = confusion_matrix(gold, pred, labels=CLASSES + ["__wrong__"]).tolist()
    n_fail = int(sum(s != "ok" for s in statuses))
    return {"condition": condition, "split": split, "n_windows": len(W),
            "macro_f1": round(float(macro), 4), "per_class_recall": per_class,
            "per_severity_recall": per_sev, "confusion": conf,
            "n_failures": n_fail, "usage_totals": usage_totals,
            "bundle_hash": bundle.bundle_hash, "classes": CLASSES}


def results_hash(results: list[dict]) -> str:
    return hashlib.sha256(json.dumps(results, sort_keys=True).encode()).hexdigest()
