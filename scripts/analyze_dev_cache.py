"""OFFLINE analysis of a dev cache (cache_dev.jsonl). No API calls.

Produces, per condition (raw, raw+residual):
  1. confusion matrix + per-class recall + per-severity recall
  2. dominant misclassification pairs (gold -> predicted), by frequency
  3. representative incorrect windows: window_id, gold, predicted, confidence,
     the model's reason, AND the rendered window the model actually saw
     (re-rendered from the dataset so the reason lines up with the inputs).

    python scripts/analyze_dev_cache.py [--cache out/llm/cache_dev.jsonl]
                                        [--examples 3] [--out out/llm/dev_analysis.txt]
"""
import argparse
import io
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, recall_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.diagnose.windows import CLASSES, extract_windows
from safeplant.diagnose.features import run_residual_matrix
from safeplant.llm_diagnose.fewshot import window_id
from safeplant.llm_diagnose.render import render_window

ap = argparse.ArgumentParser()
ap.add_argument("--cache", default=str(ROOT / "out/llm/cache_dev.jsonl"))
ap.add_argument("--data", default=str(ROOT / "out/dataset/train"))
ap.add_argument("--examples", type=int, default=3)
ap.add_argument("--out", default=str(ROOT / "out/llm/dev_analysis.txt"))
args = ap.parse_args()

cache_path = Path(args.cache)
if not cache_path.exists():
    sys.exit(f"cache not found: {cache_path}\n"
             f"Run scripts/develop_llm_prompt.py --confirm first (writes it), "
             f"or pass --cache <path>.")

records = [json.loads(l) for l in cache_path.read_text().splitlines() if l.strip()]
W = {window_id(w): w for w in extract_windows(args.data)}
LABELS = CLASSES + ["__wrong__"]              # __wrong__ = a failed/invalid response
buf = io.StringIO()

def out(*a):
    print(*a); print(*a, file=buf)

def predicted(rec):
    return rec["fault_class"] if rec.get("status") == "ok" else "__wrong__"

conditions = sorted({r["condition"] for r in records})
out(f"dev cache: {cache_path}  ({len(records)} records, conditions: {conditions})")

for cond in conditions:
    recs = [r for r in records if r["condition"] == cond]
    gold = np.array([r["gold"] for r in recs])
    pred = np.array([predicted(r) for r in recs])
    n_fail = int(sum(r.get("status") != "ok" for r in recs))
    out("\n" + "=" * 78)
    out(f"CONDITION: {cond}   (n={len(recs)}, failures={n_fail})")
    out("=" * 78)

    # --- 1a. confusion matrix (gold rows x predicted cols) ---
    cm = confusion_matrix(gold, pred, labels=LABELS)
    dfm = pd.DataFrame(cm, index=[f"g:{c}" for c in LABELS],
                       columns=[f"p:{c}" for c in LABELS])
    dfm = dfm.loc[(dfm.sum(axis=1) > 0), (dfm.sum(axis=0) > 0)]   # trim empty
    out("\nconfusion matrix (rows=gold, cols=predicted):")
    out(dfm.to_string())

    # --- 1b. per-class recall ---
    rec_c = recall_score(gold, pred, labels=CLASSES, average=None, zero_division=0)
    out("\nper-class recall:")
    for c, r in zip(CLASSES, rec_c):
        supp = int((gold == c).sum())
        out(f"  {c:8s}: {r:.3f}   (support {supp})")

    # --- 1c. per-severity recall ---
    out("\nper-severity recall:")
    for ft in ["F1", "F2", "F3", "F4", "F5"]:
        for sv in ["mild", "severe", "early", "late"]:
            idx = [i for i, r in enumerate(recs)
                   if W[r["window_id"]].fault_type == ft
                   and W[r["window_id"]].severity == sv]
            if not idx:
                continue
            correct = sum(pred[i] == ft for i in idx)
            out(f"  {ft}_{sv:6s}: {correct}/{len(idx)} = {correct/len(idx):.3f}")

    # --- 2. dominant misclassification pairs ---
    pairs = Counter((g, p) for g, p in zip(gold, pred) if g != p)
    out("\ndominant misclassification pairs (gold -> predicted, count):")
    for (g, p), n in pairs.most_common(10):
        out(f"  {g:8s} -> {p:8s} : {n}")

    # --- 3. representative incorrect windows (with reason + inputs) ---
    out(f"\nrepresentative incorrect windows (up to {args.examples} per top pair):")
    resid_cache: dict = {}
    for (g, p), _ in pairs.most_common(6):
        out(f"\n  --- gold {g} misread as {p} ---")
        shown = 0
        for r in recs:
            if shown >= args.examples:
                break
            if r["gold"] != g or predicted(r) != p:
                continue
            w = W[r["window_id"]]
            seg = None
            if cond == "raw+residual":
                if w.run_id not in resid_cache:
                    resid_cache[w.run_id] = run_residual_matrix(args.data, w.run_id)
                seg = resid_cache[w.run_id][w.start_idx:w.start_idx + w.signals.shape[0]]
            rendered = render_window(w.signals, seg, cond)
            out(f"    window {r['window_id']}  conf={r.get('confidence')}")
            out(f"    model reason: {r.get('reason')}")
            out("    window shown to model:")
            out("      " + rendered.replace("\n", "\n      "))
            shown += 1

Path(args.out).parent.mkdir(parents=True, exist_ok=True)
Path(args.out).write_text(buf.getvalue())
out(f"\n(analysis written to {args.out})")
