"""Spec test 3: controller acceptance behaviours (see docs/DESIGN.md for the
revised, physically-achievable targets and why the originals changed)."""
import numpy as np
import yaml
from safeplant.models.cstr import PlantParams
from safeplant.control.pi import PIController, CascadeController
from safeplant.sim.integrator import simulate

P = PlantParams.from_yaml("configs/plant_nominal.yaml")
CFG = yaml.safe_load(open("configs/plant_nominal.yaml"))
SIM, NOISY = CFG["simulation"], CFG["sensors"]
X0 = np.array([0.5, 350.0, 300.0])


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
                           T_sp=oc["bias"], u_min=P.q_c_min, u_max=P.q_c_max,
                           dt=dt, T_filter_tau=ic["pv_filter_tau"]),
        slew_rate=CFG["controller"]["slew_rate"])


def test_holds_design_point_under_noise():
    r = simulate(P, SIM, NOISY, make_controller(), None, t_end=60.0, x0=X0, seed=7)
    w = r.t > 20
    assert abs(r.x[w, 1].mean() - 350.0) < 0.5
    assert r.x[w, 1].std() < 1.2


def test_setpoint_tracking_ramped():
    c = make_controller(); c.outer.T_sp = 352.0
    r = simulate(P, SIM, NOISY, c, None, t_end=40.0, x0=X0, seed=7)
    assert r.x[:, 1].max() - 352.0 < 2.0          # overshoot
    assert abs(r.x[r.t > 30, 1].mean() - 352.0) < 0.5
    c = make_controller(); c.outer.T_sp = 345.0
    r = simulate(P, SIM, NOISY, c, None, t_end=40.0, x0=X0, seed=7)
    assert 345.0 - r.x[:, 1].min() < 2.0          # undershoot
    assert abs(r.x[r.t > 30, 1].mean() - 345.0) < 0.5


def test_feed_temperature_disturbance_rejection():
    r = simulate(P, SIM, NOISY, make_controller(), None, t_end=60.0, x0=X0,
                 events=[{"t": 10.0, "param": "T_f", "value": 355.0}], seed=7)
    assert np.abs(r.x[:, 1] - 350.0).max() <= 3.0
    assert abs(r.x[r.t > 45, 1].mean() - 350.0) < 0.5


def test_antiwindup_mechanism_unit():
    """Direct test of conditional integration + cascade unwinding: a pinned
    valve must not wind the integrators. (Why not a closed-loop windup demo?
    On this plant sustained MV saturation IS the pre-runaway regime — see
    docs/DESIGN.md 'dynamic supply-temperature margin'.)"""
    ic = CFG["controller"]["inner"]
    pi = PIController(Kc=ic["Kc"], tau_I=ic["tau_I"], u_bias=ic["bias"],
                      T_sp=300.0, u_min=0.0, u_max=200.0, dt=0.1)
    for _ in range(50):                       # jacket stuck 5 K hot -> pin high
        u = pi.step(305.0)
    assert u == 200.0
    assert abs(pi._integral) <= 0.5 * 0.1 * 2     # frozen, not wound
    u_back = [pi.step(300.0) for _ in range(3)]   # PV returns to setpoint
    assert abs(u_back[-1] - ic["bias"]) < 5.0     # no windup kick

    c = make_controller()                      # cascade external anti-windup
    for _ in range(100):                       # reactor stuck hot, valve pinned
        c.step(360.0, 293.5)
    assert abs(c.outer._integral) < 5.0        # outer integral stays bounded


def test_coolant_supply_upset_recovery():
    """+2 K supply-temperature upset (near the measured dynamic margin):
    elevated coolant duty for 20 min, then clean recovery, no overshoot."""
    r = simulate(P, SIM, NOISY, make_controller(), None, t_end=70.0, x0=X0,
                 events=[{"t": 10.0, "param": "T_j_in", "value": 292.0},
                         {"t": 30.0, "param": "T_j_in", "value": 290.0}], seed=7)
    assert r.x[:, 1].max() < 353.0
    assert abs(r.x[r.t > 50, 1].mean() - 350.0) < 0.5
