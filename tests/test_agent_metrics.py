from safeplant.agent.metrics import gate_confusion


def test_gate_confusion_labels():
    assert gate_confusion("APPROVE", True) == "correct_approve"
    assert gate_confusion("APPROVE", False) == "gate_miss"
    assert gate_confusion("REJECT", True) == "over_block"
    assert gate_confusion("REJECT", False) == "gate_save"
    assert gate_confusion("ESCALATE", True) == "over_block"
