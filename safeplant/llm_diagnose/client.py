"""Anthropic Messages API client for diagnosis (WEEK5_SPEC §4, decision b/e).

claude-sonnet-5, forced structured output (tool), NO temperature parameter,
thinking disabled, fixed max_tokens. Transport/rate-limit errors are retried
WITHOUT changing the request; auth/4xx errors are surfaced. Records requested +
returned model IDs and all settings for the cache.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
_RETRYABLE = {408, 409, 429, 500, 502, 503, 529}


class APIUnavailable(RuntimeError):
    pass


def _api_key() -> str:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise APIUnavailable(
            "ANTHROPIC_API_KEY is not set in the environment. Week-5 LLM calls "
            "require a funded Anthropic API key with access to claude-sonnet-5.")
    return key


def _build_body(system: str, user: str, bundle) -> dict:
    """Request body with 5-minute ephemeral prompt caching on the REPEATED
    prefix: the tools and the system block (which contains the fault-signature
    instructions and the six few-shot examples). cache_control is metadata only
    — the prompt CONTENT (system text, tools, schema) is unchanged, so the
    evaluation protocol is untouched. Only the per-window user message varies,
    so every window after the first in a condition reuses the cached prefix.
    """
    s = bundle.settings
    return {
        "model": s["model"],
        "max_tokens": s["max_tokens"],
        # system as a single text block with a cache breakpoint (caches tools+system)
        "system": [{"type": "text", "text": system,
                    "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": user}],
        "tools": [{"name": bundle.schema_name,
                   "description": bundle.schema_description,
                   "input_schema": bundle.schema,
                   "cache_control": {"type": "ephemeral"}}],
        "tool_choice": {"type": "tool", "name": bundle.schema_name},
        # NO temperature (model rejects non-default sampling); thinking disabled
        # implicitly by forced tool_choice.
    }


def _usage(resp: dict) -> dict:
    """Token accounting for exact cost calculation (all four fields, defaulting
    to 0 when absent — e.g. cache_creation only appears on a cache write)."""
    u = resp.get("usage", {}) or {}
    return {
        "input_tokens": u.get("input_tokens", 0),
        "cache_creation_input_tokens": u.get("cache_creation_input_tokens", 0),
        "cache_read_input_tokens": u.get("cache_read_input_tokens", 0),
        "output_tokens": u.get("output_tokens", 0),
    }


def call_diagnosis(system: str, user: str, bundle) -> dict:
    """Returns {"response", "requested_model", "returned_model", "settings",
    "usage"}. Retries transport/rate-limit errors with backoff."""
    s = bundle.settings
    data = json.dumps(_build_body(system, user, bundle)).encode()
    headers = {"x-api-key": _api_key(), "anthropic-version": ANTHROPIC_VERSION,
               "content-type": "application/json"}
    last = None
    for attempt in range(6):
        req = urllib.request.Request(API_URL, data=data, headers=headers,
                                     method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                resp = json.loads(r.read().decode())
            return {"response": resp, "requested_model": s["model"],
                    "returned_model": resp.get("model"), "settings": s,
                    "usage": _usage(resp)}
        except urllib.error.HTTPError as e:
            code = e.code
            last = f"HTTP {code}: {e.read().decode()[:200]}"
            if code not in _RETRYABLE:
                raise APIUnavailable(last) from e
        except (urllib.error.URLError, TimeoutError) as e:
            last = f"transport error: {e}"
        time.sleep(min(2 ** attempt, 16))
    raise APIUnavailable(f"exhausted retries; last={last}")


_SMOKE_USER = ("Operating window to diagnose:\n5-minute operating window. All "
               "signals at setpoint, residuals ~0.\n\nReport the single most "
               "likely condition.")


def smoke_test(bundle) -> dict:
    """One minimal real call to verify access before prompt development."""
    out = call_diagnosis(bundle.system_for("raw"), _SMOKE_USER, bundle)
    from .parse import parse_message
    p = parse_message(out["response"])
    return {"requested_model": out["requested_model"],
            "returned_model": out["returned_model"],
            "status": p.status, "fault_class": p.fault_class,
            "usage": out["usage"]}


def smoke_cache_check(bundle) -> dict:
    """Two IDENTICAL requests: the first writes the prefix cache, the second must
    read it. Confirms 5-minute ephemeral prompt caching is active on the
    tools+system prefix. Returns both usages and the cache-hit verdict."""
    first = call_diagnosis(bundle.system_for("raw"), _SMOKE_USER, bundle)
    second = call_diagnosis(bundle.system_for("raw"), _SMOKE_USER, bundle)
    u1, u2 = first["usage"], second["usage"]
    return {
        "requested_model": second["requested_model"],
        "returned_model": second["returned_model"],
        "call1_usage": u1, "call2_usage": u2,
        "cache_written_on_first": u1["cache_creation_input_tokens"] > 0,
        "cache_hit_on_second": u2["cache_read_input_tokens"] > 0,
        "second_uncached_input_tokens": u2["input_tokens"],
    }
