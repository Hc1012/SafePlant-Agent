"""Final-eval opt-in, leakage boundary, and manifest machinery."""
from __future__ import annotations

import json
from pathlib import Path

from safeplant.agent.scenarios import _scenario_split
from safeplant.diagnose.windows import _split_of
from safeplant.final_eval import write_release_manifest


def test_eval_split_requires_explicit_opt_in():
    assert _split_of(100) is None
    assert _split_of(109) is None
    assert _split_of(100, include_eval=True) == "eval"
    assert _split_of(109, include_eval=True) == "eval"
    assert _scenario_split(100) is None
    assert _scenario_split(100, allow_eval=True) == "eval"


def test_release_manifest_hashes_files_but_not_itself(tmp_path: Path):
    (tmp_path / "a.txt").write_text("alpha")
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested/b.txt").write_text("beta")
    m = write_release_manifest(tmp_path, status="test", extra={"x": 1})
    assert m["status"] == "test" and m["x"] == 1
    assert set(m["files_sha256"]) == {"a.txt", "nested/b.txt"}
    on_disk = json.loads((tmp_path / "release_manifest.json").read_text())
    assert on_disk == m
