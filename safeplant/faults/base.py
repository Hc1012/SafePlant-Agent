"""Fault interface + ground truth — Week 2 (revision of the week-1 stub).

Interface revision (approved, DEVIATIONS.md D5): one `apply()` cannot
cleanly express sensor, plant, and actuator faults, so the interface is
three no-op hooks; each concrete fault overrides exactly one.

Integrator call order per control step (FIXED — tests depend on it):
    scenario events -> fault.on_step -> true-rate computation ->
    sensor sampling -> fault.transform_measurement -> controller ->
    interlock (true state, sees NO fault hooks) ->
    fault.transform_actuation (skipped when tripped: the trip valve is a
    separate path, SIS independence) -> availability clamp -> integrate.

The single exception to interlock independence is F4 (coolant supply loss),
which acts on the *physical* availability `env.q_c_avail_max` — a utility
constraint that binds everyone, interlock included. That is the point of F4.

Ground truth is recorded at injection time (manifest `fault` block +
per-step `fault_active`/`fault_value` parquet columns), never reconstructed
from trajectories.
"""
from __future__ import annotations

from abc import ABC
from dataclasses import dataclass, field


@dataclass
class GroundTruth:
    fault_id: str
    fault_class: str
    onset_time: float
    parameters: dict = field(default_factory=dict)
    severity: str | None = None


class Fault(ABC):
    """Base class. Subclasses set `fault_id` and override exactly one hook."""

    fault_id: str = "F0"

    def __init__(self, onset: float, severity: str | None = None, **params):
        self.onset = float(onset)
        self.severity = severity
        self.params = params

    # ---- hooks (no-ops by default) ------------------------------------
    def on_step(self, t: float, env) -> None:
        """Plant/utility faults: mutate the environment (F2, F4)."""

    def transform_measurement(self, t: float, name: str, value: float) -> float:
        """Sensor faults: corrupt a measurement AFTER the noise draw (F1, F5).
        Called every step for every measured channel, including pre-onset
        (so hold-last faults can record the healthy value)."""
        return value

    def transform_actuation(self, t: float, u_cmd: float) -> float:
        """Actuator faults: distort command -> applied target (F3).
        Never called for the interlock's trip command."""
        return u_cmd

    # ---- ground truth ---------------------------------------------------
    def active(self, t: float) -> bool:
        return t >= self.onset

    def value(self, t: float) -> float | None:
        """Optional per-class magnitude (drift bias in K, fouling factor f).
        None -> logged as NaN."""
        return None

    def ground_truth(self) -> GroundTruth:
        return GroundTruth(fault_id=self.fault_id,
                           fault_class=type(self).__name__,
                           onset_time=self.onset,
                           parameters=dict(self.params),
                           severity=self.severity)
