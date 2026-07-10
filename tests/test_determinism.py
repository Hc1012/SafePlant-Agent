"""Spec test 6: identical (config, seed) -> bit-identical trajectory."""
from safeplant.run.scenario import run_scenario


def test_same_seed_identical_hash(tmp_path):
    h = [run_scenario("configs/scenarios/nominal.yaml",
                      out_root=tmp_path)["manifest"]["trajectory_sha256"]
         for _ in range(2)]
    assert h[0] == h[1]


def test_different_seed_differs(tmp_path):
    import yaml
    from pathlib import Path
    sc = yaml.safe_load(Path("configs/scenarios/nominal.yaml").read_text())
    sc["seed"] = 99
    alt = tmp_path / "nominal_alt.yaml"
    alt.write_text(yaml.safe_dump(sc))
    h1 = run_scenario("configs/scenarios/nominal.yaml",
                      out_root=tmp_path)["manifest"]["trajectory_sha256"]
    h2 = run_scenario(alt, out_root=tmp_path)["manifest"]["trajectory_sha256"]
    assert h1 != h2
