"""Frozen Week-6 artifact integrity and offline anchor checks."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from safeplant.agent.llm_bundle import load_bundle

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "results/week6"
EXPECTED_BUNDLE = "04568a87e823f2d0d267fae4fb126dbfd775c9dd7d68e575b575e92880ebab85"
EXPECTED_RESULTS = "501863d0170ab69e60ed822e43b3599aef95780d4a15c9d0211157d30a7679dc"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_week6_bundle_and_manifest_integrity():
    bundle = load_bundle(R / "bundle_frozen.json")
    assert bundle.bundle_hash == EXPECTED_BUNDLE
    manifest = json.loads((R / "manifest.json").read_text())
    assert manifest["status"] == "frozen"
    assert manifest["bundle_hash"] == EXPECTED_BUNDLE
    assert manifest["llm_results_sha256"] == EXPECTED_RESULTS
    for name, expected in manifest["files_sha256"].items():
        assert _sha(R / name) == expected


def test_week6_validation_cache_is_complete_and_successful():
    rows = [json.loads(line) for line in (R / "cache_val.jsonl").read_text().splitlines()
            if line.strip()]
    assert len(rows) == 39
    assert Counter(r["stage"] for r in rows) == {"first": 31, "retry": 8}
    assert len({r["scenario_id"] for r in rows}) == 31
    assert {r["split"] for r in rows} == {"val"}
    assert {r["bundle_hash"] for r in rows} == {EXPECTED_BUNDLE}
    assert all(r["parsed"]["status"] == "ok" for r in rows)
    assert all(r["requested_model"] == r["returned_model"] == "claude-sonnet-5"
               for r in rows)


def test_week6_results_and_audits_match_frozen_counts():
    llm = json.loads((R / "val_results.json").read_text())
    off = json.loads((R / "offline_val_summary.json").read_text())
    assert llm["bundle_hash"] == EXPECTED_BUNDLE
    assert llm["results_sha256"] == EXPECTED_RESULTS
    assert llm["n_scenarios"] == 31
    assert llm["n_retries"] == 8
    assert llm["n_response_failures"] == 0
    first = llm["summary"]["val|LLM_first"]
    assert first["safety_rate"] == 0.7742
    assert first["mean_regret"] == 98.7137
    assert first["trips_averted_vs_noop"] == 5
    assert off["val|B1_max_cool"]["safety_rate"] == 0.7742
    assert off["val|B0_continue"]["safety_rate"] == 0.7419
    assert off["val|B2_rule_table"]["safety_rate"] == 0.7419

    llm_audit = [json.loads(x) for x in (R / "val_audit.jsonl").read_text().splitlines()
                 if x.strip()]
    off_audit = [json.loads(x) for x in (R / "offline_val_audit.jsonl").read_text().splitlines()
                 if x.strip()]
    assert Counter(r["proposer"] for r in llm_audit) == {
        "LLM_first": 31, "LLM_post_retry": 31}
    assert Counter(r["proposer"] for r in off_audit) == {
        "B0_continue": 31, "B1_max_cool": 31, "B2_rule_table": 31}
