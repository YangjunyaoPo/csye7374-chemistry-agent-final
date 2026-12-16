"""Exercise mistakes a model may make before it sees an observation."""

from copy import deepcopy
import unittest

from agent_loop import apply_decision, comparison_scope, run_agent, verify_trace
from chemistry_tools import ChemistryRecords
from evaluate import DATA
from evaluate_guards import experiment
from evaluation.simulation import ScenarioClient, action


class OperandChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.book = ChemistryRecords.from_path(DATA)

    def test_one_injected_wrong_pair_per_question(self):
        results = experiment()
        self.assertEqual(results["original"]["accepted"], ["paraphrase-09", "invalid-01", "invalid-02"])
        self.assertEqual(results["revised"]["computed"], [])
        self.assertEqual(results["revised"]["rejection_codes"], {"direction_mismatch": 60})

    def test_unknown_trial_cannot_be_replaced_by_a_known_trial(self):
        for question, expected in [
            ("Calculate Q42 minus A.", ("A", "Q42")),
            ("Give the yield change from Z to trial B.", ("Z", "B")),
            ("Compare trial L with trial B using X98 as the baseline.", None),
            ("Subtract trial XX32 from trial B.", ("XX32", "B")),
        ]:
            with self.subTest(question=question):
                choice = action("compare_results", "Try an available pair.", a="A", b="B")
                obs, outcome = apply_decision(self.book, choice, [], question)
                self.assertFalse(obs["ok"])
                self.assertNotIn("difference", obs)
                self.assertIsNone(outcome)
                if expected:
                    self.assertEqual(obs["expected_arguments"], dict(zip(("a", "b"), expected)))
                    choice["arguments"] = obs["expected_arguments"]
                    retry, _ = apply_decision(self.book, choice, [], question)
                    self.assertEqual(retry["code"], "unknown_record")

    def test_reference_baseline_and_source_order(self):
        for noun in ("reference", "baseline"):
            question = f"Trial K is our {noun}. Give the signed change for trial L."
            trace = run_agent(self.book, question, ScenarioClient("L", "K"))
            self.assertEqual(trace["steps"][0]["observation"]["code"], "direction_mismatch")
            outcome = verify_trace(self.book, trace)
            self.assertEqual(outcome["evidence"][0]["result"]["difference"], "-48.75")

    def test_historical_trace_preserves_its_original_policy(self):
        text = "Trial B is my reference. Give the signed yield change for trial A."
        before = run_agent(self.book, text, ScenarioClient("A", "B"), policy="initial")
        self.assertEqual(verify_trace(self.book, before)["evidence"][0]["result"]["difference"], "-13.5")
        after = run_agent(self.book, text, ScenarioClient("A", "B"))
        self.assertEqual(verify_trace(self.book, after)["evidence"][0]["result"]["difference"], "13.5")
        edited = deepcopy(before)
        edited["format"] = after["format"]
        with self.assertRaisesRegex(ValueError, "differs"):
            verify_trace(self.book, edited)

    def test_normal_prose_does_not_supply_a_baseline(self):
        for q in ("Can you record a result?", "How does yield change from year to year?"):
            self.assertFalse(comparison_scope(self.book, q)[0])
