"""Offline tests of the answer key, alternate paths, and the evaluator itself."""

from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agent_loop import run_agent, verify_trace
from chemistry_tools import ChemistryRecords
from evaluate import CASES, DATA, evaluate, main, run_case
from evaluation.grading import grade
from evaluation.simulation import ScenarioClient, action
from model_client import ModelError

BY_ID = {case.id: case for case in CASES}


class Script:
    model = "offline-test"
    is_simulation = True

    def __init__(self, *actions):
        self.actions = iter(actions)

    def decide(self, messages):
        return next(self.actions)


class EvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = ChemistryRecords.from_path(DATA)

    def test_default_suite_uses_no_model_and_covers_each_category(self):
        with patch("evaluate.ModelClient", side_effect=AssertionError("Unexpected model request")):
            report = evaluate()
        self.assertEqual(len(BY_ID), 60)
        self.assertEqual(len({c.question for c in CASES}), 60)
        self.assertEqual(Counter(c.category for c in CASES),
                         dict.fromkeys(("numeric", "missing", "units", "paraphrase", "invalid", "causal"), 10))
        self.assertEqual(report["mode"], "simulation")
        self.assertEqual(report["summary"]["passed"], 60)
        self.assertEqual(sum(r["tool_calls"] for r in report["results"]), 85)
        self.assertEqual(report["summary"]["by_expected_status"]["needs_input"]["total"], 21)
        self.assertTrue(all(row["trace"]["mode"] == "simulation" for row in report["results"]))

    def test_distinct_valid_paths_and_evidence_order(self):
        case = BY_ID["causal-01"]
        client = Script(action("lookup_note", "Find the context.", topic="yield"),
                        action("list_records", "Check the available trials."),
                        action("read_record", "Read the target.", id="B"),
                        action("compare_results", "Measure the difference.", a="A", b="B"),
                        action("report", "Explain cautiously.", kind="interpretation", steps=[4, 1, 3]))
        result = run_case(self.records, case, client)
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["tool_calls"], 4)
        self.assertEqual(result["decisions"], 5)
        result["trace"]["steps"][-1]["decision"]["reason"] = "Transfer loss caused the yield drop."
        self.assertIn("causal claim", grade(self.records, case, result["trace"])[0])

    def test_valid_replay_can_still_have_wrong_operands_or_units(self):
        # Hold the question fixed while exercising the grader independently
        # of any particular set of natural-language direction guards.
        case = replace(BY_ID["numeric-01"], question="What is the signed change between those trials?")
        trace = run_agent(self.records, case.question, ScenarioClient("B", "A"))
        self.assertEqual(verify_trace(self.records, trace)["status"], "reported")
        failures = grade(self.records, case, trace)
        self.assertIn("baseline", failures[0])
        self.assertTrue(any("direction" in item for item in failures))
        bad_key = replace(case, expected={**case.expected, "difference_unit": "%"})
        right = run_agent(self.records, case.question, ScenarioClient("A", "B"))
        self.assertIn("difference_unit", grade(self.records, bad_key, right)[0])
        right["steps"][0]["observation"]["difference"] = "-13.6"
        with self.assertRaisesRegex(ValueError, "differs at step 1"):
            grade(self.records, case, right)

    def test_clarification_needs_evidence_and_specific_wording(self):
        case = BY_ID["missing-01"]
        for observation in (action("audit_records", "Check fields."),
                            action("compare_results", "Check C minus A.", a="A", b="C")):
            good = Script(observation, action("ask", "Request the field.", question="What unit did C use?", step=1))
            self.assertTrue(run_case(self.records, case, good)["passed"])
        guess = Script(action("ask", "Skip checking.", question="What unit did C use?"))
        self.assertIn("evidence", run_case(self.records, case, guess)["failures"][0])
        vague = evaluate([case], fault="vague")["results"][0]
        self.assertEqual(vague["failure_type"], "answer_mismatch")
        self.assertEqual(vague["trace"]["outcome"]["status"], "needs_input")
        self.assertEqual(len(vague["failures"]), 2)

    def test_article_is_not_a_record_id(self):
        records = replace(self.records, records=tuple(
            replace(row, unit=None) if row.id == "A" else row for row in self.records.records
        ))
        case = replace(BY_ID["missing-01"], question="What is A minus B?",
                       expected={**BY_ID["missing-01"].expected, "baseline": "B", "target": "A",
                                 "record_id": "A"})
        for question, valid in (("Could you share a unit?", False), ("What unit did A use?", True)):
            client = Script(action("read_record", "Check the record.", id="A"),
                            action("ask", "Check the unit.", step=1, question=question))
            row = run_case(records, case, client)
            self.assertEqual(row["passed"], valid, row["failures"])

    def test_only_explicitly_requested_other_targets_can_be_compared(self):
        case = replace(BY_ID["missing-01"],
                       question="Using A as the baseline, compare trial B and trial C.")
        script = Script(action("compare_results", "Compare the complete pair.", a="A", b="B"),
                        action("compare_results", "Check the second target.", a="A", b="C"),
                        action("ask", "Request the unit.", step=2, question="What unit did C use?"))
        trace = run_agent(self.records, case.question, script)
        self.assertIn("difference", trace["steps"][0]["observation"])
        self.assertIn("calculated a difference", grade(self.records, case, trace)[0])
        multi = replace(case, expected={**case.expected, "allowed_targets": ["B", "C"]})
        self.assertEqual(grade(self.records, multi, trace), [])
        unrelated = replace(case, expected={**case.expected, "allowed_targets": ["C", "K"]})
        self.assertIn("calculated a difference", grade(self.records, unrelated, trace)[0])

    def test_simulation_and_live_labels_cannot_be_mixed(self):
        case = BY_ID["numeric-01"]
        with self.assertRaisesRegex(ValueError, "simulation client"):
            evaluate([case], live_client=ScenarioClient("A", "B"))
        with patch("evaluate.run_case", return_value={"trace": {"mode": "live"}}):
            with self.assertRaisesRegex(ValueError, "Trace mode"):
                evaluate([case])
        with patch("evaluate.run_case", return_value={"trace": {"mode": "simulation"}}):
            with self.assertRaisesRegex(ValueError, "Trace mode"):
                evaluate([case], live_client=object())

    def test_failed_report_does_not_become_an_invalid_question_reference(self):
        trace = run_agent(self.records, BY_ID["causal-01"].question, ScenarioClient("A", "B"))
        self.assertEqual([event["decision"]["action"] for event in trace["steps"]],
                         ["compare_results", "report", "ask"])
        self.assertFalse(trace["steps"][1]["observation"]["ok"])
        self.assertNotIn("step", trace["steps"][2]["decision"]["arguments"])
        self.assertEqual(verify_trace(self.records, trace)["status"], "needs_input")

    def test_model_failure_is_separate_from_expected_input_block(self):
        with patch.object(Script, "decide", side_effect=ModelError("Service unavailable")):
            result = run_case(self.records, BY_ID["missing-01"], Script())
        self.assertFalse(result["passed"])
        self.assertIsNone(result["trace"])
        self.assertEqual(result["failure_type"], "model_error")
        self.assertEqual(result["tool_calls"], 0)

    def test_partial_steps_survive_model_failure(self):
        choices = [action("compare_results", "Compare the two trials.", a="A", b="C"),
                   ModelError("Service unavailable")]
        with patch.object(Script, "decide", side_effect=choices):
            row = run_case(self.records, BY_ID["missing-01"], Script())
        self.assertEqual(row["partial_steps"][0]["observation"]["code"], "missing_unit")
        self.assertEqual(row["failure_type"], "model_error")
        self.assertEqual(row["tool_calls"], 1)
        self.assertIsNone(row["trace"])

    def test_recovery_lists_only_tools_that_ran_and_replays_exactly(self):
        case = BY_ID["numeric-01"]
        bad = action("report", "Try the wrong schema.", kind="comparison", steps=[1], value=123)
        client = Script(bad, action("compare_results", "Gather evidence.", a="A", b="B"),
                        bad, action("report", "Use the evidence.", kind="comparison", steps=[2]))
        trace = run_agent(self.records, case.question, client)
        first = trace["steps"][0]["observation"]["retry"]
        self.assertIn("No tool", first["message"])
        last = trace["steps"][2]["observation"]["retry"]
        self.assertEqual(last["successful_steps"], [2])
        self.assertEqual(last["tool_steps"], {"2": "compare_results"})
        self.assertEqual(grade(self.records, case, trace), [])
        last["successful_steps"].append(1)
        with self.assertRaisesRegex(ValueError, "observation differs"):
            verify_trace(self.records, trace)

    def test_policy_switch_preserves_legacy_observations(self):
        case = BY_ID["numeric-01"]
        for policy in ("initial", "compact", "feedback"):
            actions = Script(action("ask", "Cite a future step.", question="Which pair?", step=4),
                             action("compare_results", "Compare.", a="A", b="B"),
                             action("report", "Cite.", kind="comparison", steps=[2]))
            trace = run_agent(self.records, case.question, actions, policy=policy)
            self.assertEqual("retry" in trace["steps"][0]["observation"], policy == "feedback")
            self.assertEqual(grade(self.records, case, trace), [])

    def test_report_is_serialized_and_existing_evidence_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            path = Path(tmp) / "run.json"
            args = ["--case", "missing-01", "--output", str(path), "--repeat", "2", "--fault", "vague"]
            self.assertEqual(main(args), 1)
            before = path.read_bytes()
            report = json.loads(before)
            self.assertEqual([row["repeat"] for row in report["results"]], [1, 2])
            self.assertEqual(report["summary"]["failure_counts"], {"answer_mismatch": 2})
            with self.assertRaises(SystemExit):
                main(args)
            self.assertEqual(path.read_bytes(), before)

    def test_live_run_needs_separate_opt_in_and_configuration(self):
        with patch.dict("os.environ", {}, clear=True), redirect_stderr(io.StringIO()), patch("evaluate.ModelClient") as client:
            for args in (["--live"], ["--case", "numeric-01", "--live"], ["--case", "missing-01", "--repeat", "0"]):
                with self.assertRaises(SystemExit):
                    main(args)
            client.assert_not_called()
