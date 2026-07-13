from pathlib import Path

import pytest

from safeplant.agent.hypotheses import build_hypotheses
from safeplant.agent.rollout import rollout_hypothesis
from safeplant.agent.scenarios import load_agent_scenarios


def test_counterfactual_rollout_is_deterministic():
    scenarios_path = Path("out/agent/scenarios.jsonl")
    if not scenarios_path.exists():
        pytest.skip(
            "requires generated agent scenarios; run "
            "python scripts/build_agent_scenarios.py first"
        )

    scenarios = load_agent_scenarios(scenarios_path)
    s = scenarios[0]
    h = build_hypotheses(s.rf_probabilities, s.detector_flags)[0]
    a = rollout_hypothesis(s, "A0", h).assessment
    b = rollout_hypothesis(s, "A0", h).assessment
    assert a.to_dict() == b.to_dict()
