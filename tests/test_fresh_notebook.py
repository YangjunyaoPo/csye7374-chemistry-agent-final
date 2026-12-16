"""Offline clarification checks on six fictional records outside the 60-question study."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_loop import resume_agent, run_agent, verify_trace
from chemistry_agent import practice_client
from chemistry_tools import ChemistryRecords
from evaluation.simulation import ScenarioClient


NOTEBOOK = b"""id,title,comparison_group,metric,value,unit,notes
Y7,First crop,harvest,isolated yield,64.25,%,
Y8,Second crop,harvest,isolated yield,72.50,,
S7,First solid,solids,mass,1.45,g,
S8,Second solid,solids,mass,1120,,
P7,First portion,portions,volume,600,,
P8,Second portion,portions,volume,0.82,L,
"""


class FreshNotebookTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "fresh.csv"
        self.path.write_bytes(NOTEBOOK)
        self.book = ChemistryRecords.from_path(self.path)

    def tearDown(self):
        self.assertEqual(self.path.read_bytes(), NOTEBOOK)
        self.assertEqual(self.book, ChemistryRecords.from_path(self.path))

    def blocked(self, baseline, target, missing):
        prior = run_agent(self.book, f"Calculate {target} minus {baseline}.",
                          ScenarioClient(baseline, target))
        outcome = verify_trace(self.book, prior)
        self.assertEqual(outcome["status"], "needs_input")
        self.assertIn(missing, outcome["question"])
        self.assertIn("unit", outcome["question"].lower())
        self.assertFalse(any("difference" in event["observation"] for event in prior["steps"]))
        return prior

    def check_reply(self, baseline, target, missing, unit, expected, expected_unit):
        prior = self.blocked(baseline, target, missing)
        original = deepcopy(prior)
        resumed = resume_agent(self.book, prior, missing, unit, practice_client(self.book, prior))
        outcome = verify_trace(self.book, resumed)
        self.assertEqual(outcome["status"], "reported")
        self.assertEqual(resumed["mode"], "simulation")
        self.assertEqual(prior, original)
        self.assertEqual(resumed["context"]["prior"], original)
        result = outcome["evidence"][0]["result"]
        self.assertEqual((result["a"], result["b"]), (baseline, target))
        self.assertEqual((result["difference"], result["difference_unit"]), (expected, expected_unit))

    def test_yield_in_percentage_points(self):
        self.check_reply("Y7", "Y8", "Y8", "%", "8.25", "percentage points")

    def test_mass_in_grams(self):
        # 1,120 mg = 1.12 g, so the second solid weighs 0.33 g less.
        self.check_reply("S7", "S8", "S8", "mg", "-0.33", "g")

    def test_reply_sets_the_volume_baseline_unit(self):
        # 0.82 L = 820 mL. The reply identifies the baseline as 600 mL.
        self.check_reply("P7", "P8", "P7", "mL", "220", "mL")

    def test_reject_volume_unit_for_mass(self):
        prior = self.blocked("S7", "S8", "S8")
        with self.assertRaisesRegex(ValueError, "compatible"):
            resume_agent(self.book, prior, "S8", "mL", practice_client(self.book, prior))

    def test_reject_reply_for_another_incomplete_record(self):
        prior = self.blocked("Y7", "Y8", "Y8")
        with self.assertRaisesRegex(ValueError, "not identified"):
            resume_agent(self.book, prior, "S8", "mg", practice_client(self.book, prior))

    def test_reject_changed_source_before_resuming(self):
        prior = self.blocked("P7", "P8", "P7")
        changed = self.path.with_name("changed.csv")
        changed.write_bytes(NOTEBOOK.replace(b",600,", b",650,"))
        other = ChemistryRecords.from_path(changed)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            resume_agent(other, prior, "P7", "mL", practice_client(other, prior))
