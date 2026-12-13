"""Regression checks for the optional saved-data audit, independent of simulator packages."""
import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "review_outcomes.py"
spec = importlib.util.spec_from_file_location("review_outcomes", SCRIPT)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.groups = audit.load()

    def test_paired_counts(self):
        expected = [(63, 4, 2, 65), (58, 7, 0, 65), (81, 0, 12, 69),
                    (67, 4, 4, 67), (66, 0, 2, 64)]
        self.assertEqual([audit.summarise(self.groups[k].values()) for k in audit.METHODS],
                         expected)

    def test_rejection_is_not_a_recovery(self):
        cases = [r for r in self.groups["LLM_first"].values()
                 if r["gate_confusion"] == "gate_save"]
        self.assertEqual(len(cases), 31)
        self.assertEqual(sum(r["final_safe"] for r in cases), 4)
        failed = [r for r in cases if r["gate"]["decision"] == "APPROVE" and not r["final_safe"]]
        self.assertEqual(len(failed), 3)
        self.assertTrue(all(audit.classify(r) == 0 for r in failed))

    def test_escalations(self):
        cases = [r for r in self.groups["LLM_first"].values()
                 if r["gate_confusion"] == "gate_save" and r["gate"]["decision"] == "ESCALATE"]
        self.assertEqual(len(cases), 24)
        self.assertFalse(any(r["final_safe"] for r in cases))

    def test_duplicate_and_missing_ids_fail(self):
        import json
        line = json.dumps(next(iter(self.groups["LLM_first"].values())))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            audit.index_rows(line + "\n" + line, ["LLM_first"], 2)
        with self.assertRaisesRegex(ValueError, "expected"):
            audit.index_rows(line, ["LLM_first"], 2)

    def test_outcome_flag_disagreement_fails(self):
        row = next(iter(self.groups["LLM_first"].values())).copy()
        row["final_safe"] = not row["final_safe"]
        with self.assertRaisesRegex(ValueError, "Final outcome"):
            audit.classify(row)

    def test_checkout_line_endings_and_tampering(self):
        import hashlib
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "audit.json"
            manifest = {"files_sha256": {p.name: hashlib.sha256(b"abc\n").hexdigest()}}
            p.write_bytes(b"abc\r\n")
            self.assertEqual(audit.verified_text(p, manifest).strip(), "abc")
            p.write_bytes(b"xyz\n")
            with self.assertRaisesRegex(ValueError, "manifest"):
                audit.verified_text(p, manifest)

    def test_explorer_is_current(self):
        self.assertEqual(audit.build(self.groups), audit.DEMO.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
