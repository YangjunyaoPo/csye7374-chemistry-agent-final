"""Regression checks for the CSV log, audit results and exact unit handling."""

import hashlib
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from chemistry_tools import ChemistryInputError, ChemistryRecords, MAX_BYTES, MAX_RECORDS


LAB = Path(__file__).resolve().parents[1] / "examples" / "lab.csv"
HEADER = "id,title,comparison_group,metric,value,unit,notes\n"


class FinalDataTests(unittest.TestCase):
    def setUp(self):
        self.lab = ChemistryRecords.from_path(LAB)

    def load(self, raw):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.CSV"
            path.write_bytes(raw if isinstance(raw, bytes) else raw.encode("utf-8"))
            return ChemistryRecords.from_path(path)

    def compare(self, a, b, records=None):
        return (records or self.lab).run("compare_results", {"a": a, "b": b})

    def test_csv_preserves_digest_line_numbers_and_quoted_fields(self):
        raw = '\ufefftitle,id,comparison_group,metric,value,unit,notes\r\n"Mix, A",A,task,mass,2.00,g,"Dry, stable"\r\n'
        book = self.load(raw)
        result = book.run("read_record", {"id": "A"})
        self.assertEqual(result["source_sha256"], hashlib.sha256(raw.encode("utf-8")).hexdigest())
        self.assertEqual(result["source_ref"], "/rows/2")
        self.assertEqual(result["record"]["title"], "Mix, A")
        self.assertEqual(result["record"]["notes"], ["Dry, stable"])
        self.assertEqual(result["record"]["result"]["value"], "2.00")
        self.assertEqual(book.run("audit_records", {})["issues"], [])

    def test_bad_structure_is_rejected_before_comparison(self):
        row = "A,Sample,task,mass,0,g,\n"
        many = "".join(f"R{i},Sample,task,mass,0,g,\n" for i in range(MAX_RECORDS + 1))
        for label, raw in {
            "empty": "", "header alone": HEADER,
            "missing header": HEADER.replace(",notes", "") + row,
            "duplicate header": HEADER.replace("unit", "value") + row,
            "extra column": HEADER + row.rstrip() + ",x",
            "short row": HEADER + row.rstrip(",\n"),
            "duplicate ID": HEADER + row + row,
            "missing ID": HEADER + row[1:],
            "unclosed quote": HEADER + 'A,"Title,task,mass,1,g,',
            "multiline cell": HEADER + 'A,"Title\ncontinued",task,mass,1,g,',
            "injected line": HEADER + 'A,Title,task,mass,1,g,"ok\r\nB,Forged,task,mass,2,g,"',
            "non UTF-8": b"\xff", "too large": b"0" * (MAX_BYTES + 1),
            "too many rows": HEADER + many,
        }.items():
            with self.subTest(label=label), self.assertRaises(ChemistryInputError):
                self.load(raw)

    def test_audit_finds_missing_invalid_and_incompatible_fields(self):
        result = self.lab.run("audit_records", {})
        self.assertEqual(result["record_count"], 18)
        self.assertEqual(
            [(issue["id"], issue["source_ref"], issue["field"], issue["code"])
             for issue in result["issues"]],
            [("C", "/rows/4", "unit", "missing_unit"),
             ("D", "/rows/5", "unit", "missing_unit"),
             ("E", "/rows/6", "value", "missing_value"),
             ("F", "/rows/7", "value", "invalid_value"),
             ("G", "/rows/8", "metric", "missing_metric"),
             ("M4", "/rows/17", "unit", "incompatible_unit")])
        self.assertEqual(self.lab.run("audit_records", {"id": "A"})["code"], "invalid_arguments")
        self.assertEqual(self.compare("A", "E")["code"], "missing_value")
        self.assertEqual(self.compare("A", "F")["code"], "invalid_value")
        self.assertEqual(self.compare("A", "G")["code"], "missing_metric")
        self.assertEqual(self.compare("A", "H")["code"], "different_groups")
        self.assertEqual(self.compare("A", "I")["code"], "different_metrics")

    def test_converts_target_to_baseline_unit_and_preserves_original_reading(self):
        for a, b, converted, expected, unit in (
            ("M1", "M2", "0.95", "-0.25", "g"), ("M2", "M1", "1200", "250", "mg"),
            ("M1", "M3", "2", "0.8", "g"), ("M3", "M1", "0.0012", "-0.0008", "kg"),
            ("M2", "M3", "2000", "1050", "mg"), ("M3", "M2", "0.00095", "-0.00105", "kg"),
            ("V1", "V2", "0.8", "0.05", "L"), ("V2", "V1", "750", "-50", "mL"),
            ("A", "J", "78", "0", "percentage points"), ("J", "B", "64.5", "-13.5", "percentage points"),
        ):
            with self.subTest(a=a, b=b):
                result = self.compare(a, b)
                self.assertEqual((result["converted_b"], result["difference"], result["difference_unit"]),
                                 (converted, expected, unit))
        result = self.compare("M1", "M2")
        self.assertEqual((result["value_a"], result["unit_a"], result["value_b"], result["unit_b"]),
                         ("1.20", "g", "950", "mg"))
        self.assertNotIn("converted_b", self.compare("A", "B"))

    def test_conversion_retains_all_decimal_places_at_input_limits(self):
        big = "9" * 40 + "e60"
        book = self.load(HEADER + f"A,Baseline,t,mass,1e-60,mg,\nB,Target,t,mass,{big},kg,")
        result = self.compare("A", "B", book)
        self.assertEqual(Fraction(result["difference"]), Fraction(big) * 1_000_000 - Fraction(1, 10**60))

    def test_legacy_replay_keeps_original_comparison_contract(self):
        result = self.lab.run("compare_results", {"a": "M1", "b": "M2"}, legacy=True)
        self.assertEqual(result["code"], "different_units")
        self.assertEqual(result["message"], "The recorded units differ. No conversion is configured.")
        self.assertNotIn("converted_b", result)
        self.assertEqual(self.lab.run("audit_records", {}, legacy=True)["code"], "unknown_tool")
        odd = self.load(HEADER + "A,First,t,mass,3,mL,\nB,Second,t,mass,1,mL,")
        self.assertEqual(self.compare("A", "B", odd)["code"], "different_units")
        old = odd.run("compare_results", {"a": "A", "b": "B"}, legacy=True)
        self.assertEqual((old["difference"], old["difference_unit"]), ("-2", "mL"))

    def test_no_cross_dimension_or_case_guessing(self):
        for a, b in (("M4", "M1"), ("M1", "M4")):
            self.assertEqual(self.compare(a, b)["code"], "different_units")
        for unit in ("ml", "ML", "g", "mg"):
            with self.subTest(unit=unit):
                book = self.load(HEADER + f"A,First,t,volume,3,mL,\nB,Second,t,volume,1,{unit},")
                result = self.compare("A", "B", book)
                self.assertEqual(result["code"], "different_units")
                self.assertNotIn("difference", result)

    def test_unit_confirmation_changes_only_a_fresh_view(self):
        before = LAB.read_bytes()
        self.assertEqual(self.compare("A", "C")["missing_unit_ids"], ["C"])
        fixed = self.lab.with_unit("C", "%")
        self.assertEqual(fixed.source_sha256, self.lab.source_sha256)
        self.assertEqual(self.compare("A", "C", fixed)["difference"], "-17")
        self.assertEqual(self.compare("C", "D", fixed)["missing_unit_ids"], ["D"])
        self.assertEqual(self.compare("A", "C")["code"], "missing_unit")
        self.assertEqual(LAB.read_bytes(), before)
        with self.assertRaises(ChemistryInputError):
            fixed.with_unit("C", "percent")
        for key, unit in (("X", "%"), ("A", "%"), ("C", ""), ("C", "g"), ("C", "Percent"), ("C", None)):
            with self.subTest(key=key, unit=unit), self.assertRaises(ChemistryInputError):
                self.lab.with_unit(key, unit)
