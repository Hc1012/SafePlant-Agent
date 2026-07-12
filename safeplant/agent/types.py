"""Serializable Week-6 records shared by offline components."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class AgentScenario:
    run_id: str
    condition: str
    seed: int
    split: str
    fault_type: str
    severity: str
    onset_time: float | None
    trip_time: float | None
    decision_time: float
    decision_idx: int
    detector_flags: dict[str, bool]
    rf_probabilities: dict[str, float]
    rf_top1: str
    rf_top2: str
    rf_confidence: float
    rf_margin: float
    rendered_window: str
    observed_state: dict[str, float]
    true_state: dict[str, float]
    current_q_c_applied: float
    current_confounders: dict[str, float]
    scenario_yaml: str
    source_fault_spec: dict[str, Any] | None
    no_alarm: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RolloutAssessment:
    scenario_id: str
    hypothesis_id: str
    action_id: str
    trip_fired: bool
    trip_time: float | None
    trip_cause: str | None
    max_T: float
    max_sustained_dTdt: float
    parameter_valid: bool
    hard_pass: bool
    borderline: bool
    T_final: float
    C_A_final: float
    utility: float | None = None
    safe_true_outcome: bool | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
