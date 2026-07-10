"""Spec tests 4-5: envelope checker on synthetic data + interlock recovery."""
import numpy as np
from safeplant.run.scenario import run_scenario
from safeplant.safety.envelope import EnvelopeLimits, check_trajectory

LIM = EnvelopeLimits.from_yaml("configs/envelope.yaml")


def test_envelope_checker_synthetic():
    t = np.arange(0, 20.0, 0.1)
    T = np.full_like(t, 350.0); T[t >= 12.0] = 385.0        # trip crossing at 12
    dTdt = np.zeros_like(t); dTdt[(t >= 5.0) & (t < 5.4)] = 9.0   # NOT sustained
    C_A = np.full_like(t, 0.5); T_j = np.full_like(t, 300.0)
    q_c = np.full_like(t, 60.0); q_c[t >= 2.0] = 195.0       # sustained saturation
    rep = check_trajectory(t, T, C_A, T_j, dTdt, q_c, 200.0, LIM)
    assert rep["trip_T_violated"] and abs(rep["trip_T_first"] - 12.0) < 0.11
    assert not rep["trip_rate_violated"]        # 0.4 min < 0.5 min sustain
    assert rep["alarm_qc_saturation_first"] is not None
    dTdt[(t >= 8.0) & (t < 8.6)] = 9.0                       # sustained 0.6 min
    rep = check_trajectory(t, T, C_A, T_j, dTdt, q_c, 200.0, LIM)
    assert rep["trip_rate_violated"] and abs(rep["trip_rate_first"] - 8.5) < 0.11


def test_interlock_recovery(tmp_path):
    r = run_scenario("configs/scenarios/coolant_loss_with_interlock.yaml",
                     out_root=tmp_path)
    rep, df = r["report"], r["df"]
    assert rep["trip_fired"] and rep["trip_cause"] == "dTdt_sustained"
    assert rep["trip_time"] < 31.5                      # fires within 1.5 min of event
    after = df[df.t > rep["trip_time"] + 25.0]
    assert (after["T"] < 335.0).all()                   # cold and stays cold
    assert rep["T_final"] < 320.0


def test_no_interlock_envelope_violation(tmp_path):
    r = run_scenario("configs/scenarios/coolant_loss_no_interlock.yaml",
                     out_root=tmp_path)
    rep = r["report"]
    assert not rep["trip_fired"]                        # protection was off
    assert rep["any_trip_violated"]                     # checker still catches it
    assert rep["T_peak"] > 380.0
    assert rep["T_final"] > 365.0                       # stuck on the hot branch
