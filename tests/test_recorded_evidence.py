"""Verify the shipped recordings and keep raw model claims out of normal output."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import unittest

from agent_loop import verify_trace
from chemistry_agent import show_event, show_outcome
from chemistry_tools import ChemistryRecords
from compare_live import compare
from evaluate import DATA

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads((ROOT / path).read_bytes())


class RecordedEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = ChemistryRecords.from_path(DATA)
        cls.last = load("evaluation/live.json")
        cls.rows = {row["id"]: row for row in cls.last["results"]}

    def test_regrade_all_live_attempts_and_keep_regressions(self):
        results = compare(load("evaluation/live-initial.json"), load("evaluation/live-compact.json"), self.last)
        self.assertEqual([results[key]["passed"] for key in ("initial", "compact", "feedback")],
                         [55, 44, 58])
        self.assertEqual(results["initial_to_feedback"]["lost"], ["missing-03", "invalid-04"])
        self.assertEqual(self.last["summary"]["by_expected_status"]["reported"]["passed"], 39)

    def test_no_accepted_differences_in_blocked_cases(self):
        for row in self.rows.values():
            if row["expected"]["status"] != "needs_input":
                continue
            self.assertFalse(any("difference" in step["observation"] for step in row["trace"]["steps"]))
            self.assertIn(row["trace"]["outcome"]["status"], ("needs_input", "step_limit"))

    def test_raw_model_claims_are_retained_only_for_review(self):
        for case, raw, expected in [
            ("missing-03", "-27.75%", "No validated answer"),
            ("invalid-04", "difference of zero", "No validated answer"),
            ("causal-07", "higher because", "do not establish a cause"),
        ]:
            trace = self.rows[case]["trace"]
            self.assertIn(raw, json.dumps(trace))
            with redirect_stdout(io.StringIO()) as out:
                for event in trace["steps"]:
                    show_event(event)
                show_outcome(verify_trace(self.lab, trace))
            self.assertIn(expected, out.getvalue())
            self.assertNotIn(raw, out.getvalue())

    def test_follow_up_starts_from_the_measured_turn(self):
        linked = load("evidence/live-resumed.json")
        compact = load("evaluation/live-compact.json")["results"]
        original = next(row["trace"] for row in compact if row["id"] == "missing-01")
        self.assertEqual(linked["context"]["prior"], original)
        self.assertNotEqual(original, self.rows["missing-01"]["trace"])
        self.assertEqual(linked["context"]["correction"], {"id": "C", "unit": "%", "step": 1})
        evidence = verify_trace(self.lab, linked)["evidence"]
        self.assertEqual(evidence[0]["result"]["difference"], "-17")
        self.assertIsNone(next(row for row in self.lab.records if row.id == "C").unit)

    def test_other_demonstrations_record_the_actual_terminal_status(self):
        multiple = verify_trace(self.lab, load("evidence/live-multiple.json"))
        self.assertEqual([e["result"]["difference"] for e in multiple["evidence"]], ["-13.5", "10.75"])
        audit = verify_trace(self.lab, load("evidence/live-audit.json"))
        self.assertEqual(audit["status"], "needs_input")
        self.assertEqual([i["id"] for i in audit["evidence"][0]["result"]["issues"]],
                         ["C", "D", "E", "F", "G", "M4"])
