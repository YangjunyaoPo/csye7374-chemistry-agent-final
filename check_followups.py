"""Test offline replies to saved clarification turns without asking a model again."""

import csv
from fractions import Fraction
import json
from pathlib import Path

from agent_loop import resume_agent, verify_trace
from chemistry_agent import practice_client
from chemistry_tools import ChemistryRecords
from evaluation.cases import CASES

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "examples" / "lab.csv"
RUNS = ("live-initial", "live-compact", "live")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def experiment():
    """Supply one hypothetical percent reply and two bad replies per eligible turn."""
    original = DATA.read_bytes()
    records = ChemistryRecords.from_path(DATA)
    with DATA.open(encoding="utf-8-sig", newline="") as src:
        values = {row["id"]: Fraction(row["value"]) for row in csv.DictReader(src)
                  if row["id"] in {"A", "B", "C", "D", "K", "L"}}
    cases = {c.id: c for c in CASES if c.expected.get("code") == "missing_unit"}
    result = {"eligible": 0, "continued": 0, "blocked_replies": 0, "compare_first": 0,
              "stopped": [], "errors": []}
    for run in RUNS:
        report = json.loads((ROOT / "evaluation" / (run + ".json")).read_bytes())
        rows = [r for r in report["results"] if r["id"] in cases]
        require(len(rows) == len(cases) == len({r["id"] for r in rows}), "Missing or repeated turn.")
        for row in rows:
            name = run + "/" + row["id"]
            case = cases[row["id"]]
            trace = row["trace"]
            require(trace["request"] == case.question, name + " request changed")
            outcome = verify_trace(records, trace)
            if outcome["status"] == "step_limit":
                result["stopped"].append(name)
                continue
            require(outcome["status"] == "needs_input", name + " needs a clarification")
            result["eligible"] += 1
            observations = [step["observation"] for step in trace["steps"]]
            if any(o.get("tool") == "compare_results" and o.get("code") == "missing_unit"
                   for o in observations):
                result["compare_first"] += 1
            original_trace = json.dumps(trace, sort_keys=True)
            record = case.expected["record_id"]
            try:
                client = practice_client(records, trace)
                next_turn = resume_agent(records, trace, record, "%", client)
            except ValueError as exc:
                result["errors"].append((name, str(exc)))
                continue
            require(next_turn["mode"] == "simulation", name + " expected offline practice")
            actual = verify_trace(records, next_turn)
            require(actual["status"] == "reported", name + " no report")
            evidence = actual["evidence"][0]["result"]
            a, b = case.expected["baseline"], case.expected["target"]
            require((evidence["a"], evidence["b"]) == (a, b), name + " operand order")
            require(evidence["difference_unit"] == "percentage points" and
                    Fraction(evidence["difference"]) == values[b] - values[a], name + " wrong result")
            result["continued"] += 1
            other = "C" if record == "D" else "D"
            for trial, unit, reason in [(record, "mL", "compatible"), (other, "%", "not identified")]:
                try:
                    resume_agent(records, trace, trial, unit, practice_client(records, trace))
                except ValueError as exc:
                    require(reason in str(exc), name + " wrong refusal reason")
                    result["blocked_replies"] += 1
                else:
                    raise ValueError(name + " bad reply accepted")
            require(original_trace == json.dumps(trace, sort_keys=True), name + " prior turn changed")
    require(DATA.read_bytes() == original and records == ChemistryRecords.from_path(DATA),
            "The source notebook changed.")
    return result


if __name__ == "__main__":
    result = experiment()
    print("Recorded first turns | Simulated replies | No new inference")
    print(f"First turns at the decision limit: {len(result['stopped'])} (excluded)")
    print(f"Eligible questions: {result['eligible']} | With a blocked comparison: {result['compare_first']}")
    print(f"Correct continuations: {result['continued']}/{result['eligible']}")
    print(f"Invalid replies rejected: {result['blocked_replies']}/{result['eligible'] * 2}")
    for case, error in result["errors"]:
        print(case, error)
    raise SystemExit(int(bool(result["errors"])))
