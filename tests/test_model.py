"""Spec tests 1-2: steady state recovery + integrator accuracy (washout)."""
import dataclasses
import numpy as np
from safeplant.models.cstr import PlantParams, rhs, steady_state
from safeplant.sim.integrator import simulate

P = PlantParams.from_yaml("configs/plant_nominal.yaml")
Q_C_DESIGN = 59.8086124402
NOISELESS = {"seed": 1, "T": {"period": 0.1, "sigma": 0.0},
             "T_j": {"period": 0.1, "sigma": 0.0},
             "C_A": {"period": 1.0, "sigma_rel": 0.0},
             "q_c": {"period": 0.1, "sigma_rel": 0.0}}
SIM = {"dt_control": 0.1, "method": "LSODA", "rtol": 1e-10, "atol": 1e-12}


def test_steady_state_design_point():
    x_ss, resid = steady_state(P, Q_C_DESIGN, np.array([0.5, 350.0, 300.0]))
    assert resid < 1e-9
    assert abs(x_ss[0] - 0.5) < 5e-3
    assert abs(x_ss[1] - 350.0) < 5e-2
    assert abs(x_ss[2] - 300.0) < 5e-2


def test_balance_closure_washout():
    """With reaction off and feed concentration zero, C_A(t) = C_A0 e^{-(q/V)t}
    exactly. Any integrator/logging error shows up against the closed form."""
    p0 = dataclasses.replace(P, k0=0.0)
    r = simulate(p0, SIM, NOISELESS, controller=None, interlock=None,
                 t_end=5.0, x0=np.array([0.8, 350.0, 300.0]),
                 events=[{"t": 0.0, "param": "C_Af", "value": 0.0}], seed=1)
    analytic = 0.8 * np.exp(-(p0.q / p0.V) * r.t)
    assert np.max(np.abs(r.x[:, 0] - analytic)) < 1e-6


def test_coolant_step_sign():
    """Spec section 2: +10 L/min coolant from the design point must COOL the
    reactor. Open-loop, noiseless, short horizon (the plant is an unstable
    saddle, so we check the initial response, not a new steady state)."""
    class Fixed:   # fixed-flow "controller" = open-loop step under ZOH
        u_bias = Q_C_DESIGN + 10.0
        def step(self, T):
            return Q_C_DESIGN + 10.0
    r = simulate(P, SIM, NOISELESS, Fixed(), None, t_end=2.0,
                 x0=np.array([0.5, 350.0036, 300.0006]), seed=1)
    assert r.x[-1, 2] < 300.0                      # jacket colder
    assert r.x[-1, 1] < 350.0                      # reactor cooling
    assert np.all(np.diff(r.x[r.t <= 1.0, 1]) <= 1e-9)   # monotone early fall


def test_balance_residual_closure():
    """Nominal balance closure, three ways: (a) each balance residual is zero
    at the fsolve steady state to near machine precision; (b) a noiseless
    open-loop hold AT the steady state drifts < 1e-6 over 4 min despite the
    +3.1/min instability (possible only if model and integrator agree);
    (c) the logged dTdt_true column equals rhs recomputed from logged states
    and applied flow — closure of the logging path itself."""
    x_ss, _ = steady_state(P, Q_C_DESIGN, np.array([0.5, 350.0, 300.0]))
    resid = rhs(x_ss, Q_C_DESIGN, P)
    assert abs(resid[0]) < 1e-10   # mass balance
    assert abs(resid[1]) < 1e-10   # reactor energy balance
    assert abs(resid[2]) < 1e-10   # jacket energy balance

    class Fixed:
        u_bias = Q_C_DESIGN
        def step(self, T):
            return Q_C_DESIGN
    r = simulate(P, SIM, NOISELESS, Fixed(), None, t_end=4.0, x0=x_ss, seed=1)
    assert np.max(np.abs(r.x - x_ss)) < 1e-6

    for k in range(1, len(r.t)):
        recomputed = rhs(r.x[k], r.q_c_applied[k - 1], P)[1]
        assert abs(r.dTdt[k] - recomputed) < 1e-9
