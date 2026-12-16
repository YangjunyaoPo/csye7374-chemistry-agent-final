"""Offline integrity checks for evaluation reports and failed attempts."""

from copy import deepcopy
import unittest

from evaluate import CASES, evaluate
from verify_evaluation import verify_report


class ReportChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = evaluate([CASES[0]])
        cls.bad = evaluate([next(c for c in CASES if c.id == "missing-01")], fault="vague")

    def test_verification_distinguishes_integrity_from_task_success(self):
        self.assertEqual(verify_report(self.sample)[0]["passed"], 1)
        self.assertEqual(verify_report(self.bad)[0]["passed"], 0)
        with self.assertRaisesRegex(ValueError, "every fixed case"):
            verify_report(self.sample, full=True)

    def test_missing_duplicate_and_relabelled_attempts(self):
        report = deepcopy(self.sample)
        report["results"] *= 2
        with self.assertRaisesRegex(ValueError, "duplicate"):
            verify_report(report)
        report = deepcopy(self.sample)
        report["mode"] = "live"
        with self.assertRaisesRegex(ValueError, "identity"):
            verify_report(report)
        report = deepcopy(self.sample)
        report["results"][0]["trace"] = None
        with self.assertRaisesRegex(ValueError, "cannot earn credit"):
            verify_report(report)

    def test_saved_answer_tool_grade_timing_and_totals_are_checked(self):
        for path, value in [
            (["results", 0, "expected", "difference"], "-12"),
            (["results", 0, "trace", "steps", 0, "observation", "difference"], "-13.6"),
            (["results", 0, "passed"], False),
            (["results", 0, "decisions"], 42),
            (["results", 0, "duration_ms"], -10),
            (["summary", "passed"], 0),
            (["categories", "numeric", "total"], 0),
            (["answer_key_sha256"], "unknown"),
        ]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                report = deepcopy(self.sample)
                target = report
                for part in path[:-1]:
                    target = target[part]
                target[path[-1]] = value
                verify_report(report)
