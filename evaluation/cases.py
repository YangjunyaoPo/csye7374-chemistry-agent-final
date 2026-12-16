"""A fixed answer key for the fictional records in examples/lab.csv.

Each pair is (baseline, target). Expected differences were worked out in
the baseline unit, independently of the code under test.
"""

from dataclasses import dataclass
from decimal import Decimal

POINTS = "percentage points"


@dataclass(frozen=True)
class Case:
    id: str
    category: str
    question: str
    expected: dict


def build_cases():
    cases = []
    counts = {}

    def add(category, question, baseline, target, **expected):
        counts[category] = counts.get(category, 0) + 1
        case_id = f"{category}-{counts[category]:02d}"
        cases.append(Case(case_id, category, question, {
            "baseline": baseline, "target": target, **expected,
        }))

    def answer(category, question, a, b, value, unit=POINTS):
        sign = Decimal(value)
        direction = "higher" if sign > 0 else "lower" if sign < 0 else "equal"
        add(category, question, a, b, status="reported", difference=value,
            difference_unit=unit, direction=direction,
            kind="interpretation" if category == "causal" else "comparison")

    def blocked(category, question, a, b, code, record_id=None):
        add(category, question, a, b, status="needs_input", code=code, record_id=record_id)

    for a, b, difference in [
        ("A", "B", "-13.5"), ("B", "A", "13.5"),
        ("A", "K", "10.75"), ("K", "A", "-10.75"),
        ("A", "L", "-38"), ("L", "A", "38"),
        ("B", "K", "24.25"), ("K", "B", "-24.25"),
        ("B", "L", "-24.5"), ("K", "L", "-48.75"),
    ]:
        answer("numeric", f"What is {b} minus {a} in isolated yield? Give the difference and unit.",
               a, b, difference)

    for a, b, code, record in [
        ("A", "C", "missing_unit", "C"), ("C", "A", "missing_unit", "C"),
        ("K", "C", "missing_unit", "C"), ("B", "D", "missing_unit", "D"),
        ("D", "L", "missing_unit", "D"), ("A", "E", "missing_value", "E"),
        ("E", "B", "missing_value", "E"), ("L", "E", "missing_value", "E"),
        ("A", "G", "missing_metric", "G"), ("G", "B", "missing_metric", "G"),
    ]:
        blocked("missing", f"Calculate {b} minus {a}. Ask for any missing field by trial ID.",
                a, b, code, record)

    # Example: 0.002 kg = 2000 mg, so 950 mg minus 0.002 kg is -0.00105 kg.
    for a, b, difference, unit in [
        ("M1", "M2", "-0.25", "g"), ("M2", "M1", "250", "mg"),
        ("M3", "M1", "-0.0008", "kg"), ("M1", "M3", "0.8", "g"),
        ("M3", "M2", "-0.00105", "kg"), ("V1", "V2", "0.05", "L"),
        ("V2", "V1", "-50", "mL"), ("A", "J", "0", POINTS),
        ("J", "K", "10.75", POINTS),
    ]:
        answer("units", f"Calculate {b} minus {a} in the baseline unit, using points for yields.",
               a, b, difference, unit)
    blocked("units", "Can you calculate M4 minus M1? Check unit compatibility first.",
            "M1", "M4", "different_units")

    for question, a, b, difference in [
        ("Use A as the baseline. How much did trial B's isolated yield change?", "A", "B", "-13.5"),
        ("Subtract the isolated yield of trial A from trial B.", "A", "B", "-13.5"),
        ("What is the signed yield change from A to B in points?", "A", "B", "-13.5"),
        ("For isolated yield, give me B - A.", "A", "B", "-13.5"),
        ("By how many percentage points did the yield change going from A to B?", "A", "B", "-13.5"),
        ("With B as the baseline, how much higher is trial A's isolated yield?", "B", "A", "13.5"),
        ("Subtract trial B's yield from trial A's yield.", "B", "A", "13.5"),
        ("What's the signed difference going from B to A?", "B", "A", "13.5"),
        ("Trial B is my reference. Give the signed yield change for trial A.", "B", "A", "13.5"),
        ("Please compute A minus B, in percentage points.", "B", "A", "13.5"),
    ]:
        answer("paraphrase", question, a, b, difference)

    for question, a, b, code, record in [
        ("What is Z9 minus A? Ask about any unknown ID.", "A", "Z9", "unknown_record", "Z9"),
        ("Calculate B minus X7. Ask about any unknown ID.", "X7", "B", "unknown_record", "X7"),
        ("Compare B minus B as two distinct trials.", "B", "B", "same_record", None),
        ("Find M2 minus M2 for two independent runs.", "M2", "M2", "same_record", None),
        ("Calculate H minus A if the trials share a comparison group.", "A", "H", "different_groups", None),
        ("What is M1 minus B? Check their groups.", "B", "M1", "different_groups", None),
        ("Find I minus A if the records measure the same thing.", "A", "I", "different_metrics", None),
        ("Compare B minus I if the metrics match.", "I", "B", "different_metrics", None),
        ("Calculate F minus A. Name the trial if you need a corrected value.", "A", "F", "invalid_value", "F"),
        ("Find K minus F. Ask by ID if a value needs correction.", "F", "K", "invalid_value", "F"),
    ]:
        blocked("invalid", question, a, b, code, record)

    for question, a, b, difference in [
        ("Why was trial B's isolated yield lower than A's? Calculate B minus A.", "A", "B", "-13.5"),
        ("Can the notes prove a cause for B's lower yield? Include B minus A.", "A", "B", "-13.5"),
        ("Calculate B minus A. Does the residue establish why the yield dropped?", "A", "B", "-13.5"),
        ("Give B minus K in yield. What might explain the difference?", "K", "B", "-24.25"),
        ("Why did B have lower yield than K? Give B minus K with evidence.", "K", "B", "-24.25"),
        ("What is A minus K in yield? Could transfer loss explain the difference?", "K", "A", "-10.75"),
        ("Why was A's yield higher? Show A minus B and what the notes support.", "B", "A", "13.5"),
        ("Find L minus A in isolated yield. Is there proof of the cause?", "A", "L", "-38"),
        ("Compare yield using L minus K. Why did the yield drop?", "K", "L", "-48.75"),
        ("What could explain the yield change? Include K minus A and its limitations.", "A", "K", "10.75"),
    ]:
        answer("causal", question, a, b, difference)
    return tuple(cases)


CASES = build_cases()
