"""Week 5 offline tests: renderer determinism + structured-output parsing +
failure policy. Fully synthetic — no API, no dataset."""
import numpy as np

from safeplant.llm_diagnose.render import (render_raw_section, render_window)
from safeplant.llm_diagnose.parse import parse_message, scored_prediction
from safeplant.llm_diagnose.schema import SCHEMA_NAME, DIAGNOSIS_SCHEMA


def _win(seed=0):
    return np.random.default_rng(seed).normal(size=(50, 5))

def _seg(seed=0):
    return np.random.default_rng(seed).normal(size=(50, 4))


def test_render_deterministic():
    w = _win(1)
    assert render_window(w, None, "raw") == render_window(w, None, "raw")

def test_raw_portion_identical_residual_only_in_both():
    w, s = _win(2), _seg(2)
    raw = render_window(w, None, "raw")
    both = render_window(w, s, "raw+residual")
    assert both.startswith(raw)                      # raw portion byte-identical
    assert "Physics residuals" not in raw
    assert "Physics residuals" in both

def test_schema_constrains_class_enum():
    assert DIAGNOSIS_SCHEMA["properties"]["fault_class"]["enum"] == \
        ["nominal", "F1", "F2", "F3", "F4", "F5"]
    assert DIAGNOSIS_SCHEMA["additionalProperties"] is False


def _tool_resp(cls, stop="tool_use"):
    return {"stop_reason": stop, "model": "claude-sonnet-5",
            "content": [{"type": "tool_use", "name": SCHEMA_NAME,
                         "input": {"fault_class": cls, "confidence": 0.7,
                                   "reason": "test"}}]}

def test_parse_valid_toolcall():
    p = parse_message(_tool_resp("F2"))
    assert p.status == "ok" and p.fault_class == "F2"
    assert scored_prediction(p) == "F2"

def test_parse_invalid_class_scored_wrong():
    p = parse_message(_tool_resp("F9"))
    assert p.status == "invalid_class" and p.fault_class is None
    assert scored_prediction(p) == "__wrong__"        # never matches a gold label

def test_parse_truncation_and_refusal_scored_wrong():
    assert parse_message({"stop_reason": "max_tokens", "content": []}).status == "truncation"
    assert parse_message({"stop_reason": "refusal", "content": []}).status == "refusal"
    assert scored_prediction(parse_message({"stop_reason": "max_tokens",
                                            "content": []})) == "__wrong__"

def test_parse_missing_tool_is_unusable():
    resp = {"stop_reason": "end_turn",
            "content": [{"type": "text", "text": "I think it is F2"}]}
    assert parse_message(resp).status == "unusable"    # text-only, no structured output
