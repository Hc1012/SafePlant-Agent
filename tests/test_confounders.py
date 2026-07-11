"""WEEK2_SPEC test 9: locked bounds + schedule determinism + benignity.
Full 10-seed evidence: out/confounder_calibration.json and the schedule
benignity sweep (DESIGN.md week-2 calibration table); this test keeps a
fast 2-seed guard in CI."""
import yaml
from pathlib import Path

from safeplant.models.cstr import PlantParams
from safeplant.run.scenario import run_scenario
from safeplant.sim.confounders import generate_schedule

BOUNDS = yaml.safe_load(Path("configs/confounders.yaml").read_text())
P = PlantParams.from_yaml("configs/plant_nominal.yaml")


def test_locked_bounds_are_the_calibrated_ones():
    assert BOUNDS["T_f_bounds"] == [-5.0, 4.0]
    assert BOUNDS["C_Af_frac_bounds"] == [-0.10, 0.04]


def test_schedule_determinism_and_bounds():
    cfg = {**BOUNDS, "schedule_seed": 42}
    nom = {"T_f": P.T_f, "C_Af": P.C_Af}
    a = generate_schedule(cfg, 120.0, nom)
    b = generate_schedule(cfg, 120.0, nom)
    assert a == b and len(a) > 0 and len(a) % 2 == 0   # every step reverts
    for e in a:
        if e["param"] == "T_f":
            assert 345.0 - 1e-6 <= e["value"] <= 354.0 + 1e-6
        else:
            assert 0.90 - 1e-6 <= e["value"] <= 1.04 + 1e-6


def test_confounded_nominal_is_benign(tmp_path):
    for seed in (0, 1):
        sc = {"t_end": 120.0, "seed": seed,
              "confounders": {"schedule_seed": 1000 + seed}}
        f = tmp_path / f"n{seed}.yaml"
        f.write_text(yaml.safe_dump(sc))
        r = run_scenario(f, out_root=tmp_path / "runs")
        assert not r["report"]["trip_fired"]
        assert not r["report"]["any_trip_violated"]
