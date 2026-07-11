"""Confounder calibration (WEEK2_SPEC section 3, locked decision b).

For each candidate (param, magnitude): a sustained worst-case step at
t = 10 min held for 20 min, 60-min run, across the calibration seed set
(0-9). A magnitude is BENIGN only if zero trips across all seeds. Locked
bounds go to configs/confounders.yaml; any reduction from the roadmap's
+/-10 % C_Af is a DEVIATIONS.md entry with the measured safe limit.

Week-1 prediction under test: C_Af +10 % leaves ~3 % static removal margin
and should run away (dynamic margin ~ 1/3 of static); +5 % (7.4 % static)
is genuinely uncertain. Reproduce: python scripts/calibrate_confounders.py
"""
import json
import sys
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.control.pi import CascadeController, PIController
from safeplant.models.cstr import PlantParams
from safeplant.safety.envelope import EnvelopeLimits
from safeplant.safety.interlock import Interlock
from safeplant.sim.integrator import simulate

(ROOT / "out").mkdir(exist_ok=True)
p = PlantParams.from_yaml(ROOT / "configs/plant_nominal.yaml")
CFG = yaml.safe_load((ROOT / "configs/plant_nominal.yaml").read_text())
LIM = EnvelopeLimits.from_yaml(ROOT / "configs/envelope.yaml")
SIM, NOISY = CFG["simulation"], CFG["sensors"]
SEEDS = list(range(10))                       # calibration set (train seeds)


def make_controller():
    oc, ic = CFG["controller"]["outer"], CFG["controller"]["inner"]
    dt = float(SIM["dt_control"])
    return CascadeController(
        outer=PIController(Kc=oc["Kc"], tau_I=oc["tau_I"], u_bias=oc["bias"],
                           T_sp=oc["T_sp"], u_min=oc["out_min"],
                           u_max=oc["out_max"], dt=dt,
                           T_filter_tau=oc["pv_filter_tau"],
                           sp_ramp_rate=oc["sp_ramp_rate"]),
        inner=PIController(Kc=ic["Kc"], tau_I=ic["tau_I"], u_bias=ic["bias"],
                           T_sp=oc["bias"], u_min=p.q_c_min, u_max=p.q_c_max,
                           dt=dt, T_filter_tau=ic["pv_filter_tau"]),
        slew_rate=CFG["controller"]["slew_rate"])


def survivability(param: str, value: float) -> dict:
    trips, peaks = 0, []
    for seed in SEEDS:
        il = Interlock(LIM, dt=float(SIM["dt_control"]))
        r = simulate(p, SIM, NOISY, make_controller(), il, t_end=60.0,
                     x0=np.array([0.5, 350.0, 300.0]),
                     events=[{"t": 10.0, "param": param, "value": value},
                             {"t": 30.0, "param": param,
                              "value": p.T_f if param == "T_f" else p.C_Af}],
                     seed=seed)
        trips += int(r.tripped.any())
        peaks.append(float(np.abs(r.x[:, 1] - 350.0).max()))
    return {"param": param, "value": value, "n_seeds": len(SEEDS),
            "trips": trips, "peak_dev_max_K": max(peaks),
            "peak_dev_mean_K": float(np.mean(peaks)),
            "benign": trips == 0}


def main():
    candidates = [
        ("T_f", 355.0), ("T_f", 354.0), ("T_f", 353.0), ("T_f", 345.0),
        ("C_Af", 0.90),                                  # -10 % (roadmap)
        ("C_Af", 1.10),                                  # +10 % (predicted runaway)
        ("C_Af", 1.05), ("C_Af", 1.04), ("C_Af", 1.03),  # fallbacks
    ]
    rows = [survivability(par, v) for par, v in candidates]
    for r in rows:
        tag = "BENIGN" if r["benign"] else f"TRIPS {r['trips']}/{r['n_seeds']}"
        print(f"{r['param']:5s} = {r['value']:7.3f}: {tag:12s} "
              f"peak dev max {r['peak_dev_max_K']:7.2f} K, "
              f"mean {r['peak_dev_mean_K']:6.2f} K")
    (ROOT / "out/confounder_calibration.json").write_text(json.dumps(rows, indent=2))
    print("wrote out/confounder_calibration.json")


if __name__ == "__main__":
    main()
