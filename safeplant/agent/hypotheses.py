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

    RF-supported classes (top-1 and an uncertainty-triggered runner-up) are
    represented at both severities. Detector-family links add the *mild*
    alternative only unless RF also supports that class. This preserves a
    plausible missed-class guard without making every noisy actuator alarm
    automatically include the known-unmitigable F4-severe hypothesis and thus
    degenerate into universal escalation.
    """
    probs = {c: float(rf_probabilities.get(c, 0.0)) for c in CLASSES}
    ranked = sorted(CLASSES, key=lambda c: (-probs[c], CLASSES.index(c)))
    top1, top2 = ranked[0], ranked[1]
    full_severity: set[str] = set()

    primary = top2 if top1 == "nominal" else top1
    full_severity.add(primary)

    if probs[top1] < 0.60 or (probs[top1] - probs[top2]) < 0.15:
        runner = top2
        if runner == "nominal":
            runner = next(c for c in ranked[2:] if c != "nominal")
        full_severity.add(runner)

    detector_mild: set[str] = set()
    for detector, classes in DETECTOR_LINKS.items():
        if bool(detector_flags.get(detector, False)):
            detector_mild.update(classes)

    out = [Hypothesis("nominal", "nominal", "nominal", None)]
    for cls in CLASSES:
        if cls == "nominal":
            continue
        if cls in full_severity:
            out.extend(_fault_hypotheses(cls))
        elif cls in detector_mild:
            spec = FAULT_SPECS[(cls, "mild")]
            out.append(Hypothesis(
                hypothesis_id=f"{cls}_mild", fault_type=cls, severity="mild",
                fault_spec=spec, concentration_untrusted=cls == "F5"))
    return out
