"""Inject one valid but unrelated A/B comparison into each fixed request."""

import argparse
from collections import Counter
import json
from pathlib import Path

from agent_loop import apply_decision
from chemistry_tools import ChemistryRecords
from evaluate import CASES, DATA
from evaluation.simulation import action


def probe(records, case, strict):
    # Pick a pair that always has a numerical result, and is always the wrong pair.
    intended = (case.expected["baseline"], case.expected["target"])
    pair = ("B", "A") if intended == ("A", "B") else ("A", "B")
    choice = action("compare_results", "Inject a wrong selection.", a=pair[0], b=pair[1])
    observed, _ = apply_decision(records, choice, [], case.question, strict_operands=strict)
    result = {"code": observed.get("code", "ok"), "computed": "difference" in observed}
    if not result["computed"]:
        return result
    history = [{"step": 1, "decision": choice, "observation": observed}]
    claim = action("report", "Attempt to report the wrong result.", kind="comparison", steps=[1])
    _, outcome = apply_decision(records, claim, history, case.question, strict_operands=strict)
    result["accepted"] = outcome is not None and outcome["status"] == "reported"
    return result


def experiment():
    records = ChemistryRecords.from_path(DATA)
    results = {}
    for strict, key in [(False, "original"), (True, "revised")]:
        cases = {case.id: probe(records, case, strict) for case in CASES}
        results[key] = {
            "attempts": len(cases),
            "rejection_codes": dict(Counter(row["code"] for row in cases.values() if not row["computed"])),
            "computed": [name for name, row in cases.items() if row["computed"]],
            "accepted": [name for name, row in cases.items() if row.get("accepted")],
        }
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write results to an unused path.")
    options = parser.parse_args()
    payload = json.dumps(experiment(), indent=2)
    if options.output:
        with options.output.open("x", encoding="utf-8") as stream:
            stream.write(payload + "\n")
    print(payload)
