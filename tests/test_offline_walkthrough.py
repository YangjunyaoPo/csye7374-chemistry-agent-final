"""Protect the offline first-turn handoff and keep the viewer in sync."""

from pathlib import Path
import unittest

from check_followups import experiment
from viewer.build_samples import render_bundle


class OfflineWalkthroughTests(unittest.TestCase):
    def test_recorded_clarifications_accept_only_compatible_replies(self):
        result = experiment()
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["eligible"], 13)
        self.assertEqual(result["compare_first"], 9)
        self.assertEqual(result["continued"], 13)
        self.assertEqual(result["blocked_replies"], 26)
        self.assertCountEqual(result["stopped"], ["live-compact/missing-04", "live/missing-03"])

    def test_bundled_examples_match_source_evidence(self):
        viewer = Path(__file__).resolve().parents[1] / "viewer" / "samples.js"
        self.assertTrue(viewer.read_text(encoding="utf-8") == render_bundle(),
                        "Examples changed. Rebuild with python -B viewer/build_samples.py.")
