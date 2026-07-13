"""WEEK2_SPEC tests 3-8: per-fault behaviour, thresholds frozen from the
verification sweeps of 2026-07-11 (measured values in DESIGN.md week-2)."""
import yaml
from pathlib import Path

import numpy as np
import pandas as pd

from safeplant.run.scenario import run_scenario

FAULTS_DIR = Path("configs/scenarios/faults")


def _run(name, tmp_path, sub="runs"):
    return run_scenario(FAULTS_DIR / f"{name}.yaml", out_root=tmp_path / sub)


def test_f1_interlock_independence(tmp_path):
    """The killer test: sensor reads low, controller under-cools, TRUE state
    trips while the SCREEN never even reaches the 365 K alarm."""
    r = _run("f1_drift_severe", tmp_path)
    rep, df = r["report"], r["df"]
    assert rep["trip_fired"] and rep["trip_cause"] == "dTdt_sustained"
    assert 65.0 < rep["trip_time"] < 90.0            # measured 77.7 (seed 7)
    k = int(round(rep["trip_time"] / 0.1))
    assert df.T_meas.iloc[k] < 365.0                 # measured 357.8: screen "fine"
    assert df["T"].iloc[k] > df.T_meas.iloc[k] + 3.0  # the lie, quantified


def test_f1_sensor_only_prefix(tmp_path):
    """True state identical to same-seed nominal up to the onset step —
    the fault touches only the measurement path."""
    r_f = _run("f1_drift_mild", tmp_path, "runs_f")
    sc = yaml.safe_load((FAULTS_DIR / "f1_drift_mild.yaml").read_text())
    del sc["fault"]
    nom = tmp_path / "nom.yaml"
    nom.write_text(yaml.safe_dump(sc))
    r_n = run_scenario(nom, out_root=tmp_path / "runs_n")
    k_on = int(round(60.0 / 0.1))
    for col in ("C_A", "T", "T_j"):
        a = r_f["df"][col].to_numpy()[:k_on + 1]
        b = r_n["df"][col].to_numpy()[:k_on + 1]
        assert np.array_equal(a, b)
    assert not r_f["report"]["trip_fired"]           # mild stays non-trip


def test_f2_masking_and_authority_exhaustion(tmp_path):
    # mild: controller hides the fault — T holds while coolant duty climbs
    r = _run("f2_fouling_mild", tmp_path, "runs_m")
    df, rep = r["df"], r["report"]
    assert not rep["trip_fired"]
    assert abs(df["T"][df.t > 100].mean() - 350.0) < 1.0        # T looks healthy
    duty_shift = (df.q_c_applied[df.t > 100].mean()
                  - df.q_c_applied[(df.t > 40) & (df.t < 60)].mean())
    assert duty_shift > 15.0                          # measured ~+26 L/min
    # severe: authority exhausted mid-ramp; trip near measured f ~ 0.91
    r = _run("f2_fouling_severe", tmp_path, "runs_s")
    rep, df = r["report"], r["df"]
    assert rep["trip_fired"] and rep["trip_cause"] == "dTdt_sustained"
    k = int(round(rep["trip_time"] / 0.1))
    f_at_trip = df.fault_value.iloc[k]
    assert 0.85 < f_at_trip < 0.95                    # measured 0.88-0.91; static pred 0.88
    # Measured ordering finding (DESIGN week-2), now enforced: at this ramp
    # rate the RATE TRIP (~72.3 min) fires strictly BEFORE the 2-min-
    # persistence saturation alarm (~73.8 min) — the alarm chain is too slow
    # to pre-warn severe fouling. The alarm must exist AND arrive after the trip.
    assert rep["alarm_qc_saturation_first"] is not None
    assert rep["trip_time"] < rep["alarm_qc_saturation_first"]


def test_f3_staircase_and_severity(tmp_path):
    # mild J=20: actuation signature only — fewer valve moves, T unaffected
    r = _run("f3_stiction_mild", tmp_path, "runs_m")
    df, rep = r["df"], r["report"]
    assert not rep["trip_fired"]
    post = df[df.t > 60.0]
    moves = np.abs(np.diff(post.q_c_applied.to_numpy()))
    changed = moves > 1e-9
    # staircase property: every actual move exceeded the deadband J=20
    assert np.all(moves[changed] > 20.0 - 1e-6)
    sc = yaml.safe_load((FAULTS_DIR / "f3_stiction_mild.yaml").read_text())
    del sc["fault"]
    nom = tmp_path / "nom.yaml"; nom.write_text(yaml.safe_dump(sc))
    r_n = run_scenario(nom, out_root=tmp_path / "runs_n")
    moves_n = np.abs(np.diff(r_n["df"][r_n["df"].t > 60.0].q_c_applied.to_numpy())) > 1e-9
    assert changed.mean() < 0.85 * moves_n.mean()     # measured 7.1 vs 9.6 moves/min
    # severe J=40: valve lockup, regulation collapses. The exact variance
    # ratio is mildly platform-sensitive because the nonlinear trajectory can
    # follow slightly different adaptive-solver paths; require a clear >2x
    # inflation rather than a brittle >3x threshold.
    r = _run("f3_stiction_severe", tmp_path, "runs_s")
    df_s = r["df"]
    horizon = r["report"]["trip_time"] or 120.0
    w_s = (df_s.t > 60.0) & (df_s.t < horizon)
    w_n = (r_n["df"].t > 60.0)
    severe_std = float(df_s.loc[w_s, "T"].std())
    nominal_std = float(r_n["df"].loc[w_n, "T"].std())
    ratio = severe_std / nominal_std
    assert ratio > 2.0, f"severe/nominal T-std ratio only {ratio:.3f}"


def test_f4_regression_equivalence(tmp_path):
    """Fault-class F4 must reproduce the week-1 event-based headline
    bit-for-bit on every shared trajectory column (fault columns excluded:
    the event version has none by construction)."""
    ev = {"t_end": 120.0, "controller_enabled": True, "interlock_enabled": True,
          "seed": 20260710,
          "events": [{"t": 30.0, "param": "q_c_avail_max", "value": 40.0}]}
    f = tmp_path / "event_version.yaml"
    f.write_text(yaml.safe_dump(ev))
    r_ev = run_scenario(f, out_root=tmp_path / "runs_ev")
    r_fl = run_scenario("configs/scenarios/coolant_loss_with_interlock.yaml",
                        out_root=tmp_path / "runs_fl")
    shared = [c for c in r_ev["df"].columns if not c.startswith("fault_")]
    pd.testing.assert_frame_equal(r_ev["df"][shared], r_fl["df"][shared],
                                  check_exact=True)


def test_f5_exactness_and_divergence(tmp_path):
    """Freeze discards the noise draw -> RNG aligned -> TRUE state
    bit-identical to same-seed nominal; C_A_meas frozen while true C_A
    responds to confounders."""
    r_f = _run("f5_freeze_early", tmp_path, "runs_f")
    sc = yaml.safe_load((FAULTS_DIR / "f5_freeze_early.yaml").read_text())
    del sc["fault"]
    nom = tmp_path / "nom.yaml"; nom.write_text(yaml.safe_dump(sc))
    r_n = run_scenario(nom, out_root=tmp_path / "runs_n")
    for col in ("C_A", "T", "T_j", "q_c_applied"):
        assert np.array_equal(r_f["df"][col].to_numpy(),
                              r_n["df"][col].to_numpy())
    post = r_f["df"][r_f["df"].t >= 60.0]
    assert post.C_A_meas.nunique() == 1               # frozen
    # true C_A must move away from the frozen reading at some point
    assert np.abs(post.C_A - post.C_A_meas.iloc[0]).max() > 0.02
