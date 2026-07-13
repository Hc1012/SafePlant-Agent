import json

import pytest

from safeplant.agent.llm_bundle import build_bundle, load_bundle, save_bundle
from safeplant.agent.llm_parse import parse_message


def _response(action="A0", confidence=.8, rationale="Continue monitoring."):
    return {"stop_reason": "tool_use", "content": [{
        "type": "tool_use", "name": "propose_safeplant_action",
        "input": {"action_id": action, "confidence": confidence,
                  "rationale": rationale},
    }]}


def test_agent_bundle_roundtrip_and_tamper_guard(tmp_path):
    b = build_bundle()
    p = tmp_path / "bundle.json"
    save_bundle(b, p)
    assert load_bundle(p).bundle_hash == b.bundle_hash
    d = json.loads(p.read_text())
    d["base_system"] += " tamper"
    p.write_text(json.dumps(d))
    with pytest.raises(ValueError):
        load_bundle(p)


def test_agent_structured_parse():
    p = parse_message(_response())
    assert p.status == "ok" and p.action_id == "A0"
    assert parse_message(_response(action="X")).status == "invalid_action"
    long = "word " * 41
    assert parse_message(_response(rationale=long)).status == "rationale_too_long"


def test_agent_prompt_prefers_gate_tested_A0_over_automatic_escalation():
    system = build_bundle().base_system
    assert "A0 is not blind continuation" in system
    assert "Do not choose A4 solely because RF classes" in system
    assert "Reserve A4 for a clear fast/severe unmitigable case" in system
