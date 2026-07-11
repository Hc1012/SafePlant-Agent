"""Scenario runner: YAML in, parquet log + provenance manifest out.

A result that cannot name its config hash does not exist. Every run writes:
  out/runs/<run_id>/trajectory.parquet
  out/runs/<run_id>/manifest.json
  out/runs/<run_id>/envelope_report.json
"""
from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from ..control.pi import CascadeController, PIController
from ..faults.registry import build_fault
from ..sim.confounders import generate_schedule
from ..models.cstr import PlantParams
from ..safety.envelope import EnvelopeLimits, check_trajectory
from ..safety.interlock import Interlock
from ..sim.integrator import simulate

ROOT = Path(__file__).resolve().parents[2]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_sha() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
            stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


def _git_dirty() -> bool | None:
    try:
        out = subprocess.check_output(
            ["git", "status", "--porcelain"], cwd=ROOT, text=True,
            stderr=subprocess.DEVNULL)
        return bool(out.strip())
    except Exception:
        return None


def run_scenario(scenario_path: str | Path, out_root: Path | None = None) -> dict:
    scenario_path = Path(scenario_path)
    sc = yaml.safe_load(scenario_path.read_text())

    plant_cfg_path = ROOT / sc.get("plant_config", "configs/plant_nominal.yaml")
    env_cfg_path = ROOT / sc.get("envelope_config", "configs/envelope.yaml")
    full_cfg = yaml.safe_load(plant_cfg_path.read_text())

    p = PlantParams.from_yaml(plant_cfg_path)
    lim = EnvelopeLimits.from_yaml(env_cfg_path)
    sim_cfg = full_cfg["simulation"]
    sensor_cfg = full_cfg["sensors"]
    ctrl_cfg = full_cfg["controller"]

    seed = int(sc.get("seed", sensor_cfg.get("seed", 0)))

    controller = None
    if sc.get("controller_enabled", True):
        dt = float(sim_cfg["dt_control"])
        oc, ic = ctrl_cfg["outer"], ctrl_cfg["inner"]
        controller = CascadeController(
            outer=PIController(Kc=float(oc["Kc"]), tau_I=float(oc["tau_I"]),
                               u_bias=float(oc["bias"]), T_sp=float(oc["T_sp"]),
                               u_min=float(oc["out_min"]), u_max=float(oc["out_max"]),
                               dt=dt, T_filter_tau=float(oc.get("pv_filter_tau", 0.0)),
                               sp_ramp_rate=float(oc.get("sp_ramp_rate", 0.0))),
            inner=PIController(Kc=float(ic["Kc"]), tau_I=float(ic["tau_I"]),
                               u_bias=float(ic["bias"]), T_sp=float(oc["bias"]),
                               u_min=p.q_c_min, u_max=p.q_c_max, dt=dt,
                               T_filter_tau=float(ic.get("pv_filter_tau", 0.0))),
            slew_rate=float(ctrl_cfg.get("slew_rate", 0.0)))

    interlock = Interlock(lim, dt=float(sim_cfg["dt_control"]),
                          enabled=bool(sc.get("interlock_enabled", True)))

    x0 = np.array(sc.get("x0", [full_cfg["design_point"]["C_A"],
                                full_cfg["design_point"]["T"],
                                full_cfg["design_point"]["T_j"]]), dtype=float)

    fault = build_fault(sc["fault"]) if sc.get("fault") else None

    events = list(sc.get("events", []))
    confounder_events: list[dict] = []
    if sc.get("confounders"):
        ccfg = dict(sc["confounders"])
        if "bounds_config" in ccfg or not {"T_f_bounds", "C_Af_frac_bounds"} <= ccfg.keys():
            bounds = yaml.safe_load(
                (ROOT / ccfg.get("bounds_config", "configs/confounders.yaml")
                 ).read_text())
            ccfg = {**bounds, **ccfg}
        confounder_events = generate_schedule(
            ccfg, float(sc["t_end"]), {"T_f": p.T_f, "C_Af": p.C_Af})
        events = sorted(events + confounder_events, key=lambda e: e["t"])

    res = simulate(p, sim_cfg, sensor_cfg, controller, interlock,
                   t_end=float(sc["t_end"]), x0=x0,
                   events=events, seed=seed, fault=fault)

    report = check_trajectory(res.t, res.x[:, 1], res.x[:, 0], res.x[:, 2],
                              res.dTdt, res.u_cmd, p.q_c_max, lim)  # authority alarm watches the COMMAND
    report["T_peak_dense"] = res.T_peak_dense       # max over solver-internal
    report["t_peak_dense"] = res.t_peak_dense       # steps, not 0.1-min samples
    report["trip_fired"] = bool(res.tripped.any())
    report["trip_time"] = res.trip_time
    report["trip_cause"] = res.trip_cause

    df = pd.DataFrame({
        "t": res.t,
        "C_A": res.x[:, 0], "T": res.x[:, 1], "T_j": res.x[:, 2],
        "dTdt_true": res.dTdt,
        "C_A_meas": res.meas["C_A"], "T_meas": res.meas["T"],
        "T_j_meas": res.meas["T_j"], "q_c_meas": res.meas["q_c"],
        "u_cmd": res.u_cmd, "q_c_applied": res.q_c_applied,
        "feed_factor": res.feed_factor, "tripped": res.tripped,
        "fault_active": (res.fault_active if res.fault_active is not None
                         else np.zeros(len(res.t), dtype=bool)),
        "fault_value": (res.fault_value if res.fault_value is not None
                        else np.full(len(res.t), np.nan)),
    })

    run_id = f"{scenario_path.stem}-{uuid.uuid4().hex[:8]}"
    out_dir = (out_root or (ROOT / "out/runs")) / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    parquet_path = out_dir / "trajectory.parquet"
    df.to_parquet(parquet_path, index=False)

    manifest = {
        "run_id": run_id,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scenario_file": str(scenario_path.relative_to(ROOT)
                             if scenario_path.is_relative_to(ROOT)
                             else scenario_path),
        "scenario_sha256": _sha256(scenario_path),
        "plant_config_sha256": _sha256(plant_cfg_path),
        "envelope_config_sha256": _sha256(env_cfg_path),
        "seed": seed,
        "fault": (None if fault is None else {
            "fault_id": fault.fault_id,
            "class": type(fault).__name__,
            "onset_time": fault.onset,
            "parameters": dict(fault.params),
            "severity": fault.severity,
        }),
        "confounders": (None if not sc.get("confounders") else {
            "schedule_seed": int(sc["confounders"]["schedule_seed"]),
            "events": confounder_events,
        }),
        "git_sha": _git_sha(),
        "git_dirty": _git_dirty(),
        "trajectory_sha256": _sha256(parquet_path),    # the actual file bytes
        "trajectory_data_sha256": hashlib.sha256(      # format-independent
            df.to_csv(index=False, float_format="%.12g").encode()).hexdigest(),
        "versions": {
            "python": platform.python_version(),
            "numpy": np.__version__, "pandas": pd.__version__,
            "scipy": __import__("scipy").__version__,
            "pyyaml": yaml.__version__,
            "pyarrow": __import__("pyarrow").__version__,
        },
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    (out_dir / "envelope_report.json").write_text(json.dumps(report, indent=2))
    return {"run_dir": str(out_dir), "manifest": manifest,
            "report": report, "df": df}
