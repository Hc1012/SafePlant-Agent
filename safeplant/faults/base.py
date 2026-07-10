"""Fault interface + ground-truth logging — STUB (week 2).

Week-1 scope note (spec section 6): the fault library (F1 sensor drift,
F2 UA fouling, F3 valve stiction, F4 coolant supply loss, F5 analyser
freeze) lands in week 2. This file exists so week-2 code has a stable
interface to build against and so the repo skeleton matches the spec. The
week-1 headline scenario implements F4 directly as a scenario event
(`q_c_avail_max`); it will be re-expressed as a Fault subclass in week 2.

Design intent for the interface:
- A Fault mutates the simulation environment and/or sensor layer over time
  (onset, evolution) and records its own ground truth.
- Ground truth is written to the run manifest so detection/diagnosis labels
  never have to be reconstructed after the fact.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class GroundTruth:
    fault_name: str
    onset_time: float
    parameters: dict = field(default_factory=dict)


class Fault(ABC):
    """Interface only — implementations arrive in week 2."""

    name: str = "base"

    @abstractmethod
    def apply(self, t: float, env, sensors) -> None:
        """Mutate environment/sensor state at time t (called once per step)."""

    @abstractmethod
    def ground_truth(self) -> GroundTruth:
        """Return the label that evaluation will score against."""
