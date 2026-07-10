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
