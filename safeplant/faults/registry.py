"""Registry: scenario YAML `fault.class` -> Fault class."""
from .library import (AnalyserFreeze, CoolantSupplyLoss, TSensorDrift,
                      UAFouling, ValveStiction)

FAULTS = {c.__name__: c for c in
          (TSensorDrift, UAFouling, ValveStiction, CoolantSupplyLoss,
           AnalyserFreeze)}


def build_fault(spec: dict):
    """spec: {class, onset, severity?, params?} -> Fault instance."""
    cls = FAULTS[spec["class"]]
    return cls(onset=float(spec["onset"]), severity=spec.get("severity"),
               **(spec.get("params") or {}))
