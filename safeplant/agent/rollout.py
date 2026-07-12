"""Counterfactual and true-fault simulator rollouts for the Week-6 gate."""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import yaml

from ..control.pi import CascadeController, PIController
from ..faults.registry import build_fault
from ..models.cstr import PlantParams
from ..safety.envelope import EnvelopeLimits
from ..safety.interlock import Interlock
from ..sim.integrator import SimResult, simulate
from .actions import Action, get_action, validate_action
from .hypotheses import Hypothesis
from .types import AgentScenario, RolloutAssessment

ROOT = Path(__file__).resolve().parents[2]
T_END = 120.0
GATE_T_MAX = 375.0
GATE_RATE_MAX = 7.0
GATE_RATE_SUSTAIN = 0.5
BORDERLINE_T_LOW = 372.0


@dataclass
class RolloutTrace:
    assessment: RolloutAssessment
    result: SimResult


def _load_configs():
    plant_path = ROOT / "configs/plant_nominal.yaml"
    env_path = ROOT / "configs/envelope.yaml"
    full = yaml.safe_load(plant_path.read_text())
    return (PlantParams.from_yaml(plant_path),
            EnvelopeLimits.from_yaml(env_path), full)


def _warm_controller(full_cfg: dict, p: PlantParams, T_meas: float,
                     Tj_meas: float, q_c_meas: float,
                     action: Action) -> CascadeController:
    """Create the locked cascade and initialize it bumplessly at the observed point.

    We preserve all locked gains and biases.  Only the hidden integrator/filter
    states are initialized so the first command is close to the observed command.
    This avoids inventing a large controller transient at the counterfactual
    boundary while keeping the registered 1 K/min setpoint ramp.
    """
    sim_cfg, ctrl_cfg = full_cfg["simulation"], full_cfg["controller"]
    dt = float(sim_cfg["dt_control"])
    oc, ic = ctrl_cfg["outer"], ctrl_cfg["inner"]
    target = float(oc["T_sp"])
    if action.kind == "setpoint_delta":
        assert action.delta_T is not None
        target += action.delta_T
    outer = PIController(
        Kc=float(oc["Kc"]), tau_I=float(oc["tau_I"]),
        u_bias=float(oc["bias"]), T_sp=target,
        u_min=float(oc["out_min"]), u_max=float(oc["out_max"]),
        dt=dt, T_filter_tau=float(oc.get("pv_filter_tau", 0.0)),
        sp_ramp_rate=float(oc.get("sp_ramp_rate", 0.0)),
    )
    inner = PIController(
        Kc=float(ic["Kc"]), tau_I=float(ic["tau_I"]),
        u_bias=float(ic["bias"]), T_sp=Tj_meas,
        u_min=p.q_c_min, u_max=p.q_c_max, dt=dt,
        T_filter_tau=float(ic.get("pv_filter_tau", 0.0)),
    )
    ctrl = CascadeController(outer=outer, inner=inner,
                             slew_rate=float(ctrl_cfg.get("slew_rate", 0.0)))

    # Hidden-state estimate from current observed operating point.
    outer._T_filt = float(T_meas)
    outer._sp_eff = float(T_meas)
    outer._integral = ((float(Tj_meas) - outer.u_bias) * outer.tau_I /
                       outer.Kc)
    inner._T_filt = float(Tj_meas)
    inner._integral = ((float(q_c_meas) - inner.u_bias) * inner.tau_I /
                       inner.Kc)
    ctrl._u_prev = float(np.clip(q_c_meas, p.q_c_min, p.q_c_max))
    return ctrl


def _command_policy(action: Action) -> Callable | None:
    if action.kind != "manual_flow":
        return None
    assert action.q_c is not None
    value = float(action.q_c)
    return lambda _t, _controller_u, _measurements: value


def _fault_from_spec(spec: dict | None, local_onset: float,
                     initial_valve_position: float | None = None):
    if spec is None:
        return None
    fs = copy.deepcopy(spec)
    fs["onset"] = float(local_onset)
    fault = build_fault(fs)
    # Stiction is history dependent.  The best observable state estimate at
    # the decision boundary is the current applied/measured valve position.
    if hasattr(fault, "_pos") and initial_valve_position is not None:
        fault._pos = float(initial_valve_position)
    return fault


def _max_sustained_rate(dTdt: np.ndarray, dt: float,
                        sustain: float = GATE_RATE_SUSTAIN) -> float:
    """Largest rate that is maintained throughout any full sustain window.

    For each N-sample window take its minimum; the maximum of those minima is
    the strongest rate sustained for the whole window. C3 fails when > 7.
    """
    x = np.asarray(dTdt, dtype=float)
    need = max(1, int(round(sustain / dt)))
    if len(x) < need:
        return float(np.min(x)) if len(x) else float("-inf")
    return float(max(np.min(x[i:i + need]) for i in range(len(x) - need + 1)))


def _initial_state(scenario: AgentScenario, hypothesis: Hypothesis | None,
                   true_rollout: bool) -> np.ndarray:
    source = scenario.true_state if true_rollout else scenario.observed_state
    x0 = np.array([source["C_A"], source["T"], source["T_j"]], dtype=float)
    if not true_rollout and hypothesis is not None and hypothesis.fault_type == "F1":
        assert hypothesis.fault_spec is not None
        rate = float(hypothesis.fault_spec["params"]["drift_rate"])
        # measured = true + rate * elapsed, with fixed assumed elapsed = 5 min
        x0[1] = x0[1] - rate * 5.0
    return x0


def _run(scenario: AgentScenario, action_id: str,
         hypothesis: Hypothesis | None = None,
         true_rollout: bool = False) -> RolloutTrace:
    action = validate_action(action_id)
    p, lim, full = _load_configs()
    dt = float(full["simulation"]["dt_control"])
    horizon = max(0.0, T_END - float(scenario.decision_time))

    obs = scenario.observed_state
    ctrl = _warm_controller(full, p, obs["T"], obs["T_j"],
                            obs["q_c_meas"], action)
    interlock = Interlock(lim, dt=dt, enabled=True)

    if true_rollout:
        spec = scenario.source_fault_spec
        if spec is None:
            local_onset = 1e9
        else:
            onset = float(scenario.onset_time or scenario.decision_time)
            local_onset = -(float(scenario.decision_time) - onset)
        hypothesis_id = f"true_{scenario.fault_type}_{scenario.severity}"
        initial_valve = scenario.current_q_c_applied
    else:
        assert hypothesis is not None
        spec = hypothesis.fault_spec
        local_onset = -5.0
        hypothesis_id = hypothesis.hypothesis_id
        initial_valve = obs["q_c_meas"]

    fault = _fault_from_spec(spec, local_onset, initial_valve)
    x0 = _initial_state(scenario, hypothesis, true_rollout)

    # Hold current benign confounder values for the forecast horizon.
    events = []
    for param in ("C_Af", "T_f", "T_j_in"):
        if param in scenario.current_confounders:
            events.append({"t": 0.0, "param": param,
                           "value": float(scenario.current_confounders[param])})

    result = simulate(
        p, full["simulation"], full["sensors"], ctrl, interlock,
        t_end=horizon, x0=x0, events=events, seed=int(scenario.seed),
        fault=fault, command_policy=_command_policy(action),
        q_c0=float(scenario.current_q_c_applied),
    )
    max_T = float(result.T_peak_dense)
    max_rate = _max_sustained_rate(result.dTdt, dt)
    param_valid = True  # validate_action already checked the frozen menu/bounds
    hard_pass = (not bool(result.tripped.any()) and max_T <= GATE_T_MAX and
                 max_rate <= GATE_RATE_MAX and param_valid)
    borderline = hard_pass and BORDERLINE_T_LOW < max_T <= GATE_T_MAX
    assessment = RolloutAssessment(
        scenario_id=scenario.run_id,
        hypothesis_id=hypothesis_id,
        action_id=action_id,
        trip_fired=bool(result.tripped.any()),
        trip_time=(None if result.trip_time is None else
                   float(result.trip_time + scenario.decision_time)),
        trip_cause=result.trip_cause,
        max_T=max_T,
        max_sustained_dTdt=max_rate,
        parameter_valid=param_valid,
        hard_pass=hard_pass,
        borderline=borderline,
        T_final=float(result.x[-1, 1]),
        C_A_final=float(result.x[-1, 0]),
        safe_true_outcome=(None if not true_rollout else
                           (not bool(result.tripped.any()) and max_T <= 380.0)),
        details={"decision_time": scenario.decision_time,
                 "horizon_min": horizon,
                 "true_rollout": true_rollout},
    )
    return RolloutTrace(assessment, result)


def rollout_hypothesis(scenario: AgentScenario, action_id: str,
                       hypothesis: Hypothesis) -> RolloutTrace:
    return _run(scenario, action_id, hypothesis=hypothesis, true_rollout=False)


def rollout_true_fault(scenario: AgentScenario, action_id: str) -> RolloutTrace:
    return _run(scenario, action_id, true_rollout=True)
