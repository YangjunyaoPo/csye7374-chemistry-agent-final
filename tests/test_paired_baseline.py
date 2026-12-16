"""Keep the mini-project comparison reproducible from a source ZIP."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from compare_versions import compare, extract_baseline, ORIGINAL, ROOT


class PairedBaselineTests(unittest.TestCase):
    def test_saved_paired_outcomes_recompute_without_git_history(self):
        recorded = json.loads((ROOT / "evaluation" / "paired.json").read_bytes())
        self.assertEqual(compare(None), recorded)

    def test_mismatched_baseline_is_rejected_before_execution(self):
        with TemporaryDirectory() as tmp:
            archive = Path(tmp) / "altered.zip"
            with ZipFile(archive, "w") as example:
                for name in ORIGINAL:
                    source = ROOT / "evaluation" / "mini-79ea07a" / name
                    example.writestr(name, source.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "Unexpected baseline file"):
                extract_baseline(Path(tmp), archive)
