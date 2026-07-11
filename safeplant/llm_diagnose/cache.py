"""Response cache — the reproducibility anchor (WEEK5_SPEC §4).

Every (window_id, condition, bundle_hash) maps to a record holding the requested
and returned model IDs, all settings, the prompt, the raw response, and the
parsed result. Stored as JSONL; committed so a validation run is fully auditable
and re-scorable without the API.
"""
from __future__ import annotations

import json
from pathlib import Path


def cache_key(window_id: str, condition: str, bundle_hash: str) -> str:
    return f"{bundle_hash[:12]}|{condition}|{window_id}"


class ResponseCache:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._store: dict[str, dict] = {}
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                if line.strip():
                    rec = json.loads(line)
                    self._store[rec["key"]] = rec

    def has(self, key: str) -> bool:
        return key in self._store

    def get(self, key: str) -> dict | None:
        return self._store.get(key)

    def put(self, key: str, record: dict) -> None:
        record = {"key": key, **record}
        self._store[key] = record
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            f.write(json.dumps(record, sort_keys=True) + "\n")

    def __len__(self):
        return len(self._store)
