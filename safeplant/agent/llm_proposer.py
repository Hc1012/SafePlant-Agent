"""Cached Anthropic-backed Week-6 proposer. No actuation imports."""
from __future__ import annotations

from pathlib import Path

from ..llm_diagnose.cache import ResponseCache, cache_key
from ..llm_diagnose.client import call_diagnosis
from .llm_parse import parse_message
from .propose import Proposal


def propose_cached(scenario, bundle, cache_path: str | Path,
                   stage: str = "first", rejection_reason: str | None = None):
    cache = ResponseCache(cache_path)
    key = cache_key(scenario.run_id, stage, bundle.bundle_hash)
    existing = cache.get(key)
    if existing is not None:
        p = existing["parsed"]
        proposal = (Proposal(p["action_id"], p["rationale"], p["confidence"])
                    if p["status"] == "ok" else
                    Proposal("A4", "Unusable model response; escalate safely.", 0.0))
        return proposal, existing

    system = bundle.system()
    user = bundle.user_for(scenario, rejection_reason)
    out = call_diagnosis(system, user, bundle)
    parsed = parse_message(out["response"])
    record = {
        "scenario_id": scenario.run_id,
        "stage": stage,
        "split": scenario.split,
        "bundle_hash": bundle.bundle_hash,
        "requested_model": out["requested_model"],
        "returned_model": out["returned_model"],
        "settings": out["settings"],
        "system": system,
        "user": user,
        "response": out["response"],
        "parsed": {"action_id": parsed.action_id,
                   "confidence": parsed.confidence,
                   "rationale": parsed.rationale,
                   "status": parsed.status},
        "usage": out["usage"],
    }
    cache.put(key, record)
    proposal = (Proposal(parsed.action_id, parsed.rationale or "", parsed.confidence)
                if parsed.status == "ok" else
                Proposal("A4", "Unusable model response; escalate safely.", 0.0))
    return proposal, {"key": key, **record}
