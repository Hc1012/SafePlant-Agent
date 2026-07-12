"""Week 5 frozen-artifact integrity. The committed cache + frozen bundle are the
reproducibility anchor for the LLM validation; these tests keep them honest.
The artifact-only test runs from a bare checkout; the rest skip without the
dataset."""
import json
from pathlib import Path

import pytest

ART = Path("results/week5")
ROOT = Path("out/dataset/train")
needs_data = pytest.mark.skipif(
    not (ROOT / "index.parquet").exists(),
    reason="integration: needs out/dataset/train")

FROZEN_HASH = "0b19437bc9c6f9183a696974836449910fe137494fae1077bd18b4d0a33aef90"
RESULTS_HASH = "e5d7b0b856d785f331a85c8226f75a2f147eb3f0112bc716e463e1a6f32a19b5"


def test_frozen_bundle_artifact_integrity():
    """The committed frozen bundle passes hash verification (tamper guard) and
    carries the recorded Week-5 hash. Needs no dataset."""
    from safeplant.llm_diagnose.bundle import load_bundle
    b = load_bundle(ART / "bundle_frozen.json")     # raises on hash mismatch
    assert b.bundle_hash == FROZEN_HASH
    assert b.settings["model"] == "claude-sonnet-5"
    assert "temperature" not in b.settings


def test_val_cache_shape_and_zero_failures():
    """640 records (320 x 2 conditions), all on the frozen hash, all ok."""
    recs = [json.loads(l) for l in (ART / "cache_val.jsonl").read_text().splitlines() if l.strip()]
    assert len(recs) == 640
    assert {r["condition"] for r in recs} == {"raw", "raw+residual"}
    assert all(r["bundle_hash"] == FROZEN_HASH for r in recs)
    assert all(r["status"] == "ok" for r in recs)
    assert len({r["window_id"] for r in recs}) == 320


@needs_data
def test_repo_regenerates_frozen_bundle_hash():
    """build_bundle() on the committed code + dataset reproduces the frozen
    Week-5 bundle byte-exactly (generator is in sync with the frozen artifact)."""
    from safeplant.llm_diagnose.bundle import build_bundle
    assert build_bundle(ROOT).bundle_hash == FROZEN_HASH


@needs_data
def test_cache_rescore_reproduces_results_hash():
    """Offline re-scoring from the committed cache (no API) reproduces the
    committed validation results hash exactly — the anchor property."""
    from safeplant.llm_diagnose.bundle import load_bundle
    from safeplant.llm_diagnose.score import score_split, results_hash
    b = load_bundle(ART / "bundle_frozen.json")
    results = [score_split(ROOT, b, cond, "val", ART / "cache_val.jsonl",
                           call_api=False)
               for cond in ("raw", "raw+residual")]
    assert results_hash(results) == RESULTS_HASH
    assert all(r["n_failures"] == 0 for r in results)
