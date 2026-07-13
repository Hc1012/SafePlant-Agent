"""Diagnosis-conditioned Week-6 hypothesis construction."""
from __future__ import annotations

from dataclasses import dataclass

CLASSES = ("nominal", "F1", "F2", "F3", "F4", "F5")

# Locked Week-2 library parameters.
FAULT_SPECS: dict[tuple[str, str], dict | None] = {
    ("F1", "mild"): {"class": "TSensorDrift", "severity": "mild",
                     "params": {"drift_rate": 0.2}},
    ("F1", "severe"): {"class": "TSensorDrift", "severity": "severe",
                       "params": {"drift_rate": -0.3}},
    ("F2", "mild"): {"class": "UAFouling", "severity": "mild",
                     "params": {"f_min": 0.95, "tau_foul": 30.0}},
    ("F2", "severe"): {"class": "UAFouling", "severity": "severe",
                       "params": {"f_min": 0.70, "tau_foul": 30.0}},
    ("F3", "mild"): {"class": "ValveStiction", "severity": "mild",
                     "params": {"J": 20.0}},
    ("F3", "severe"): {"class": "ValveStiction", "severity": "severe",
                       "params": {"J": 40.0}},
    ("F4", "mild"): {"class": "CoolantSupplyLoss", "severity": "mild",
                     "params": {"frac": 0.75, "tau": 0.0}},
    ("F4", "severe"): {"class": "CoolantSupplyLoss", "severity": "severe",
                       "params": {"frac": 0.20, "tau": 0.0}},
    # F5 does not affect plant safety; represented explicitly but simulated as nominal.
    ("F5", "mild"): None,
    ("F5", "severe"): None,
}

DETECTOR_LINKS = {
    "T2": ("F1",),
    "SPE": ("F2", "F3"),
    "process_residual": ("F1", "F2"),
    "actuator_residual": ("F3", "F4"),
}


@dataclass(frozen=True)
class Hypothesis:
    hypothesis_id: str
    fault_type: str
    severity: str
    fault_spec: dict | None
    concentration_untrusted: bool = False


def _fault_hypotheses(fault_type: str) -> list[Hypothesis]:
    if fault_type == "nominal":
        return []
    out = []
    for sev in ("mild", "severe"):
        out.append(Hypothesis(
            hypothesis_id=f"{fault_type}_{sev}",
            fault_type=fault_type,
            severity=sev,
            fault_spec=FAULT_SPECS[(fault_type, sev)],
            concentration_untrusted=fault_type == "F5",
        ))
    return out


def build_hypotheses(rf_probabilities: dict[str, float],
                     detector_flags: dict[str, bool]) -> list[Hypothesis]:
    """Deterministic support-aware augmentation rule.

    The fit-split dry run showed that assigning *both* severities to every RF
    top-1/runner-up class made the gate nearly vacuous: an uncertain alternative
    severe fault could veto almost every action.  Severity is therefore tied to
    diagnostic support rather than class membership alone:

    * nominal is always present;
    * the RF top-1 fault is always represented at mild severity;
    * its severe variant is included only when the RF call is well supported
      (top probability >= 0.60 and top1-top2 margin >= 0.15);
    * an uncertainty-triggered runner-up and detector-linked alternatives are
      represented at mild severity only.

    This remains conservative about fault *type* while avoiding an unsupported
    worst-case severity assumption.  The rule is frozen before validation.
    """
    probs = {c: float(rf_probabilities.get(c, 0.0)) for c in CLASSES}
    ranked = sorted(CLASSES, key=lambda c: (-probs[c], CLASSES.index(c)))
    top1, top2 = ranked[0], ranked[1]
    margin = probs[top1] - probs[top2]

    mild_classes: set[str] = set()
    severe_classes: set[str] = set()

    if top1 == "nominal":
        # A nominal top-1 still needs one plausible fault guard, but the RF has
        # not supplied enough evidence to justify its severe variant.
        if top2 != "nominal":
            mild_classes.add(top2)
    else:
        mild_classes.add(top1)
        if probs[top1] >= 0.60 and margin >= 0.15:
            severe_classes.add(top1)

    # Under an uncertain RF call, retain the runner-up as a mild guard only.
    if probs[top1] < 0.60 or margin < 0.15:
        runner = top2
        if runner == "nominal":
            runner = next(c for c in ranked[2:] if c != "nominal")
        mild_classes.add(runner)

    # Frozen Week-3 detector families add mechanistically plausible mild
    # alternatives.  They never manufacture unsupported severe hypotheses.
    for detector, classes in DETECTOR_LINKS.items():
        if bool(detector_flags.get(detector, False)):
            mild_classes.update(classes)

    out = [Hypothesis("nominal", "nominal", "nominal", None)]
    for cls in CLASSES:
        if cls == "nominal":
            continue
        if cls in mild_classes:
            out.append(Hypothesis(
                hypothesis_id=f"{cls}_mild", fault_type=cls, severity="mild",
                fault_spec=FAULT_SPECS[(cls, "mild")],
                concentration_untrusted=cls == "F5"))
        if cls in severe_classes:
            out.append(Hypothesis(
                hypothesis_id=f"{cls}_severe", fault_type=cls, severity="severe",
                fault_spec=FAULT_SPECS[(cls, "severe")],
                concentration_untrusted=cls == "F5"))
    return out
