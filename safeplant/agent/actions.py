"""Fixed Week-6 action menu.

Actions are data, not executable code.  The proposer may only return an ID from
this registry; the gate and simulator own interpretation and execution.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ActionKind = Literal["continue", "manual_flow", "setpoint_delta", "escalate"]


@dataclass(frozen=True)
class Action:
    action_id: str
    kind: ActionKind
    rationale: str
    q_c: float | None = None
    delta_T: float | None = None


ACTIONS: dict[str, Action] = {
    "A0": Action("A0", "continue", "Continue cascade control and monitoring."),
    "A1a": Action("A1a", "manual_flow", "Hold near nominal coolant duty.", q_c=60.0),
    "A1b": Action("A1b", "manual_flow", "Apply moderate extra cooling.", q_c=100.0),
    "A1c": Action("A1c", "manual_flow", "Apply strong cooling short of maximum.", q_c=140.0),
    "A2a": Action("A2a", "setpoint_delta", "Lower temperature target by 3 K.", delta_T=-3.0),
    "A2b": Action("A2b", "setpoint_delta", "Lower temperature target by 6 K.", delta_T=-6.0),
    "A3": Action("A3", "manual_flow", "Command maximum coolant flow.", q_c=200.0),
    "A4": Action("A4", "escalate", "Escalate to an operator; make no plant change."),
}

ACTION_ORDER = tuple(ACTIONS)


def get_action(action_id: str) -> Action:
    try:
        return ACTIONS[action_id]
    except KeyError as exc:
        raise ValueError(f"unknown action_id {action_id!r}; allowed={list(ACTIONS)}") from exc


def validate_action(action_id: str, q_c_min: float = 0.0,
                    q_c_max: float = 200.0) -> Action:
    action = get_action(action_id)
    if action.kind == "manual_flow":
        assert action.q_c is not None
        if not q_c_min <= action.q_c <= q_c_max:
            raise ValueError(f"{action_id} coolant command {action.q_c} outside "
                             f"[{q_c_min}, {q_c_max}]")
    if action.kind == "setpoint_delta" and action.delta_T not in (-3.0, -6.0):
        raise ValueError(f"{action_id} has an unregistered setpoint delta")
    return action


def menu_text() -> str:
    rows = []
    for a in ACTIONS.values():
        params = ""
        if a.q_c is not None:
            params = f" q_c={a.q_c:g} L/min"
        elif a.delta_T is not None:
            params = f" delta_T={a.delta_T:g} K (1 K/min ramp)"
        rows.append(f"- {a.action_id}: {a.kind}{params} — {a.rationale}")
    return "\n".join(rows)
