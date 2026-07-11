"""Week 5: bundle/freeze integrity, few-shot leakage guard, cache round-trip,
harness reuse. Dataset-dependent parts skip on a bare checkout."""
from pathlib import Path

import pytest

from safeplant.llm_diagnose.cache import ResponseCache, cache_key

ROOT = Path("out/dataset/train")
needs_data = pytest.mark.skipif(
    not (ROOT / "index.parquet").exists(),
    reason="integration: needs out/dataset/train")


def test_cache_round_trip(tmp_path):
    c = ResponseCache(tmp_path / "cache.jsonl")
    key = cache_key("run#100", "raw", "abcdef123456")
    assert not c.has(key)
    c.put(key, {"gold": "F2", "fault_class": "F2", "status": "ok"})
    assert c.has(key) and c.get(key)["fault_class"] == "F2"
    # reload from disk reproduces the entry (reproducibility anchor)
    c2 = ResponseCache(tmp_path / "cache.jsonl")
    assert c2.get(key)["gold"] == "F2"


@needs_data
def test_fewshot_six_one_per_class_from_dev_only():
    from safeplant.llm_diagnose.fewshot import select_fewshot, window_id
    from safeplant.diagnose.windows import CLASSES, extract_windows
    fs = select_fewshot(ROOT)
    assert sorted(fs) == sorted(CLASSES) and len(fs) == 6   # one per class
    dev_ids = {window_id(w) for w in extract_windows(ROOT) if w.split == "fit"}
    assert all(wid in dev_ids for wid in fs.values())        # dev split only


@needs_data
def test_bundle_hash_deterministic_and_conditions_differ():
    from safeplant.llm_diagnose.bundle import build_bundle
    b1 = build_bundle(ROOT); b2 = build_bundle(ROOT)
    assert b1.bundle_hash == b2.bundle_hash                   # deterministic
    assert "PHYSICS RESIDUALS" not in b1.system_for("raw")
    assert "PHYSICS RESIDUALS" in b1.system_for("raw+residual")
    # same six few-shot window IDs used in both conditions
    assert [e["window_id"] for e in b1.fewshot] == [e["window_id"] for e in b2.fewshot]


@needs_data
def test_no_validation_or_eval_window_in_fewshot():
    from safeplant.llm_diagnose.bundle import build_bundle
    from safeplant.llm_diagnose.fewshot import window_id
    from safeplant.diagnose.windows import extract_windows
    b = build_bundle(ROOT)
    val_ids = {window_id(w) for w in extract_windows(ROOT) if w.split == "val"}
    fs_ids = {e["window_id"] for e in b.fewshot}
    assert fs_ids.isdisjoint(val_ids)                        # no val leakage
    # eval seeds are excluded from windows entirely (sealed)
    assert all("s10" not in wid and "s100" not in wid for wid in fs_ids)


@needs_data
def test_harness_reuse_f4_severe_absent():
    from safeplant.diagnose.windows import extract_windows, not_scorable_conditions
    W = extract_windows(ROOT)
    assert "f4_supply_severe" in not_scorable_conditions(W)
    assert not any(w.condition == "f4_supply_severe" for w in W)


@needs_data
def test_frozen_bundle_load_and_tamper_rejection(tmp_path):
    from safeplant.llm_diagnose.bundle import build_bundle, save_bundle, load_bundle
    import json
    b = build_bundle(ROOT)
    p = tmp_path / "bundle.json"; save_bundle(b, p)
    assert load_bundle(p).bundle_hash == b.bundle_hash        # round-trip verifies
    d = json.loads(p.read_text()); d["base_system"] += " tampered"
    (tmp_path / "t.json").write_text(json.dumps(d))
    with pytest.raises(ValueError):                            # freeze-integrity guard
        load_bundle(tmp_path / "t.json")
