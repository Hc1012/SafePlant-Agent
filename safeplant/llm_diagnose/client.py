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


def call_diagnosis(system: str, user: str, bundle) -> dict:
    """Returns {"response": <api dict>, "requested_model", "returned_model",
    "settings"}. Retries transport/rate-limit errors with backoff."""
    s = bundle.settings
    body = {
        "model": s["model"],
        "max_tokens": s["max_tokens"],
        "system": system,
        "messages": [{"role": "user", "content": user}],
        "tools": [{"name": bundle.schema_name,
                   "description": bundle.schema_description,
                   "input_schema": bundle.schema}],
        "tool_choice": {"type": "tool", "name": bundle.schema_name},
        # NO temperature (model rejects non-default sampling); thinking disabled
        # implicitly by forced tool_choice.
    }
    data = json.dumps(body).encode()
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
                    "returned_model": resp.get("model"), "settings": s}
        except urllib.error.HTTPError as e:
            code = e.code
            last = f"HTTP {code}: {e.read().decode()[:200]}"
            if code not in _RETRYABLE:
                raise APIUnavailable(last) from e
        except (urllib.error.URLError, TimeoutError) as e:
            last = f"transport error: {e}"
        time.sleep(min(2 ** attempt, 16))
    raise APIUnavailable(f"exhausted retries; last={last}")


def smoke_test(bundle) -> dict:
    """One minimal real call to verify access before prompt development."""
    out = call_diagnosis(
        bundle.system_for("raw"),
        "Operating window to diagnose:\n5-minute operating window. All signals "
        "at setpoint, residuals ~0.\n\nReport the single most likely condition.",
        bundle)
    from .parse import parse_message
    p = parse_message(out["response"])
    return {"requested_model": out["requested_model"],
            "returned_model": out["returned_model"],
            "status": p.status, "fault_class": p.fault_class}
