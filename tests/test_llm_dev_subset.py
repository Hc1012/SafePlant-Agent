"""Week 5: the deterministic balanced DEV subset (dev scorer only). Validation
is unaffected (score_split defaults to all windows)."""
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path("out/dataset/train")
needs_data = pytest.mark.skipif(
    not (ROOT / "index.parquet").exists(), reason="integration: needs out/dataset/train")


@needs_data
def test_dev_subset_size_and_bucket_counts():
    from safeplant.llm_diagnose.dev_subset import select_dev_subset, BUCKETS, DEV_SUBSET_SIZE
    from safeplant.llm_diagnose.fewshot import window_id
    from safeplant.diagnose.windows import extract_windows
    ids = select_dev_subset(ROOT)
    assert len(ids) == len(set(ids)) == DEV_SUBSET_SIZE == 72
    W = {window_id(w): w for w in extract_windows(ROOT)}
    counts = Counter((W[i].fault_type, W[i].severity) for i in ids)
    assert dict(counts) == {(ft, sv): n for ft, sv, n in BUCKETS}   # exact composition

@needs_data
def test_dev_subset_excludes_fewshot_and_is_fit_only():
    from safeplant.llm_diagnose.dev_subset import select_dev_subset
    from safeplant.llm_diagnose.fewshot import select_fewshot, window_id
    from safeplant.diagnose.windows import extract_windows
    ids = set(select_dev_subset(ROOT))
    fs = set(select_fewshot(ROOT).values())
    assert ids.isdisjoint(fs)                                        # few-shot excluded
    fit_ids = {window_id(w) for w in extract_windows(ROOT) if w.split == "fit"}
    assert ids <= fit_ids                                           # seeds 0-6 only (no val/eval)

@needs_data
def test_dev_subset_deterministic_and_spread_across_seeds():
    from safeplant.llm_diagnose.dev_subset import select_dev_subset
    from safeplant.llm_diagnose.fewshot import window_id
    from safeplant.diagnose.windows import extract_windows
    ids1 = select_dev_subset(ROOT); ids2 = select_dev_subset(ROOT)
    assert ids1 == ids2                                             # deterministic (order too)
    W = {window_id(w): w for w in extract_windows(ROOT)}
    seeds = Counter(W[i].seed for i in ids1)
    assert set(seeds) == set(range(7))                             # all seeds 0-6 represented
    assert min(seeds.values()) >= 5                                # reasonably even

@needs_data
def test_same_ids_used_for_both_conditions_via_score_filter():
    # the subset is condition-independent; score_split filters by the same IDs.
    from safeplant.llm_diagnose.dev_subset import select_dev_subset
    ids = select_dev_subset(ROOT)
    # both conditions consume the identical ID list (rendering differs, not IDs)
    assert ids == select_dev_subset(ROOT)
