from safeplant.agent.hypotheses import build_hypotheses


def ids(h):
    return [x.hypothesis_id for x in h]


def test_confident_rf_adds_top1_both_severities_plus_nominal():
    p = {"nominal": .05, "F1": .7, "F2": .1, "F3": .05, "F4": .05, "F5": .05}
    assert ids(build_hypotheses(p, {})) == ["nominal", "F1_mild", "F1_severe"]


def test_uncertainty_and_detector_flags_augment_deterministically():
    p = {"nominal": .35, "F1": .30, "F2": .20, "F3": .1, "F4": .04, "F5": .01}
    h = ids(build_hypotheses(p, {"actuator_residual": True, "SPE": True}))
    assert h == [
        "nominal", "F1_mild", "F1_severe", "F2_mild",
        "F3_mild", "F4_mild",
    ]
