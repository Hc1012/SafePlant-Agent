"""Week 5: prompt-caching wiring is correct and content-preserving (OFFLINE —
no API). Verifies cache_control breakpoints on tools+system and that the usage
extractor reads all four token fields."""
from safeplant.llm_diagnose.client import _build_body, _usage
from safeplant.llm_diagnose.schema import DIAGNOSIS_SCHEMA, SCHEMA_NAME


class _Bundle:
    schema_name = SCHEMA_NAME
    schema_description = "desc"
    schema = DIAGNOSIS_SCHEMA
    settings = {"model": "claude-sonnet-5", "max_tokens": 1024}


def test_cache_control_on_tools_and_system():
    b = _build_body("SYSTEM TEXT", "USER TEXT", _Bundle())
    # system is a single text block with a 5-minute ephemeral cache breakpoint
    assert isinstance(b["system"], list) and len(b["system"]) == 1
    assert b["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert b["system"][0]["text"] == "SYSTEM TEXT"          # content unchanged
    # the (last) tool carries a cache breakpoint too
    assert b["tools"][-1]["cache_control"] == {"type": "ephemeral"}
    assert b["tools"][-1]["input_schema"] == DIAGNOSIS_SCHEMA  # schema unchanged


def test_no_temperature_and_forced_tool_preserved():
    b = _build_body("s", "u", _Bundle())
    assert "temperature" not in b                            # protocol unchanged
    assert b["tool_choice"] == {"type": "tool", "name": SCHEMA_NAME}
    assert b["messages"] == [{"role": "user", "content": "u"}]


def test_usage_extractor_reads_all_four_fields():
    resp = {"usage": {"input_tokens": 12, "cache_creation_input_tokens": 1600,
                      "cache_read_input_tokens": 0, "output_tokens": 34}}
    u = _usage(resp)
    assert u == {"input_tokens": 12, "cache_creation_input_tokens": 1600,
                 "cache_read_input_tokens": 0, "output_tokens": 34}
    # missing fields default to 0 (e.g. a pure cache-read response)
    assert _usage({"usage": {"cache_read_input_tokens": 1600}}) == {
        "input_tokens": 0, "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 1600, "output_tokens": 0}
