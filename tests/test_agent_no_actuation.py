import inspect

import pytest

import safeplant.agent.propose as propose
from safeplant.agent.execute import execute
from safeplant.agent.gate import GateDecision


def test_proposer_module_has_no_executor_or_plant_import():
    source = inspect.getsource(propose)
    assert ".execute" not in source
    assert "safeplant.sim" not in source
    assert "safeplant.models" not in source


def test_executor_rejects_unsealed_decision():
    fake = GateDecision(
        decision="APPROVE", proposal_verdict="APPROVE",
        proposed_action_id="A0", executed_action_id="A0", reason="fake",
        fallback_used=False,
    )
    with pytest.raises(PermissionError):
        execute(fake, None)
