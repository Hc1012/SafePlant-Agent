"""Read-only checks of the distributed browser data."""
import json
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


def test_replay():
    files = sorted(DOCS.glob("trace-*.js"))
    assert len(files) == 7
    for f in files:
        row = json.loads(f.read_text().strip().removeprefix("replays.push(").removesuffix(");"))
        assert len(row["methods"]) == 5
        assert len(row["traces"]) == 7
        for proposal, _, final, _ in row["methods"].values():
            assert final in row["traces"]
            assert proposal == "A4" or proposal in row["traces"]
        for trace in row["traces"].values():
            t = [point[0] for point in trace["points"]]
            assert t[0] == 0 and t == sorted(set(t))
            assert abs(t[-1] + row["alarm"] - 120) < 0.01
            assert trace["ok"] == (trace["trip"] is None and trace["peak"] <= 380)


def test_unresolved():
    rows = json.loads((DOCS / "fallback-audit.json").read_text())
    assert len(rows) == len({x["run"] for x in rows}) == 27
    alternatives = [x for x in rows if x["passing"]]
    assert len(alternatives) == 9
    assert all(x["escalated"] and "A3" in x["passing"] for x in alternatives)
    assert sum("A1b" in x["passing"] for x in alternatives) == 8
