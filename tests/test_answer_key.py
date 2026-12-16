"""Check the fixed key directly against the CSV, independent of the agent and grader."""

import csv
from fractions import Fraction
from pathlib import Path
import unittest

from evaluation.cases import CASES


class AnswerKeyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "examples" / "lab.csv"
        with path.open(encoding="utf-8-sig", newline="") as stream:
            cls.rows = {row["id"]: row for row in csv.DictReader(stream)}

    def test_signed_answers_in_the_requested_unit(self):
        # Convert to milligrams, milliliters or points before subtracting.
        scales = {"mg": 1, "g": 1000, "kg": 1000000, "mL": 1, "L": 1000, "%": 1, "percent": 1}
        units = {"mass": {"mg", "g", "kg"}, "volume": {"mL", "L"}, "isolated yield": {"%", "percent"}}
        questions = [c for c in CASES if c.expected["status"] == "reported"]
        self.assertEqual(len(questions), 39)
        for case in questions:
            with self.subTest(case=case.id):
                key = case.expected
                a, b = self.rows[key["baseline"]], self.rows[key["target"]]
                self.assertNotEqual(a["id"], b["id"])
                self.assertEqual(a["comparison_group"], b["comparison_group"])
                self.assertEqual(a["metric"], b["metric"])
                self.assertTrue({a["unit"], b["unit"]} <= units[a["metric"]])
                delta = (Fraction(b["value"]) * scales[b["unit"]]
                         - Fraction(a["value"]) * scales[a["unit"]])
                unit = "percentage points" if a["metric"] == "isolated yield" else a["unit"]
                self.assertEqual(key["difference_unit"], unit)
                self.assertEqual(Fraction(key["difference"]), delta / scales[a["unit"]])
                direction = "higher" if delta > 0 else "lower" if delta < 0 else "equal"
                self.assertEqual(key["direction"], direction)

    def test_each_clarification_has_a_concrete_blocker(self):
        questions = [c for c in CASES if c.expected["status"] == "needs_input"]
        self.assertEqual(len(questions), 21)
        for case in questions:
            with self.subTest(case=case.id):
                key = case.expected
                pair = (key["baseline"], key["target"])
                code, record = key["code"], key["record_id"]
                if record is not None:
                    self.assertIn(record, pair)
                if code == "unknown_record":
                    self.assertNotIn(record, self.rows)
                    continue
                a, b = (self.rows[k] for k in pair)
                if code.startswith("missing_"):
                    self.assertEqual(self.rows[record][code.removeprefix("missing_")], "")
                elif code == "invalid_value":
                    with self.assertRaises(ValueError):
                        Fraction(self.rows[record]["value"])
                elif code == "same_record":
                    self.assertEqual(*pair)
                elif code == "different_groups":
                    self.assertNotEqual(a["comparison_group"], b["comparison_group"])
                elif code == "different_metrics":
                    self.assertNotEqual(a["metric"], b["metric"])
                elif code == "different_units":
                    self.assertEqual((a["metric"], b["metric"]), ("mass", "mass"))
                    self.assertEqual((a["unit"], b["unit"]), ("g", "mL"))
                else:
                    self.fail(f"Unreviewed blocker: {code}")
