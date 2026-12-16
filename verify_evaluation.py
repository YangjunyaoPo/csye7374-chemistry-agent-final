"""Recompute the evidence and grading for a saved evaluation without a model."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

from agent_loop import POLICIES, TOOLS
from chemistry_tools import ChemistryRecords
from evaluate import CASES, DATA, ROOT, summarize
from evaluation.grading import grade


def require(condition, message):
    if not condition:
        raise ValueError(message)


def same(a, b):
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def verify_report(report, *, full=False):
    """Check a report against the current data, case definitions and tool behavior.

    Timing, model identity, and the cause of a transport failure cannot be established
    by replay. An incomplete attempt contributes a failure and never a verified pass.
    """
    records = ChemistryRecords.from_path(DATA)
    key = sha256((ROOT / "evaluation/cases.py").read_bytes()).hexdigest()
    cases = {c.id: c for c in CASES}
    require(report["format"] == "chemistry-evaluation-v1", "Unknown evaluation format.")
    require(report["dataset_sha256"] == records.source_sha256, "Data fingerprint changed.")
    require(report["answer_key_sha256"] == key, "Answer key fingerprint changed.")
    require(report["mode"] in ("live", "simulation"), "Unknown mode.")
    policy = report.get("policy", "initial")
    # The intermediate build logged its then-default policy as "current".
    policy = "compact" if policy == "current" else policy
    require(policy in POLICIES, "Unknown decision policy.")
    expected_format = POLICIES[policy]
    require(isinstance(report["model"], str) and report["model"].strip(), "Missing model.")
    rows = report["results"]
    require(isinstance(rows, list) and rows, "No attempts.")
    attempts = set()
    incomplete = 0
    for row in rows:
        name = row["id"]
        case = cases.get(name)
        require(case is not None, f"Unknown case: {name}.")
        number = row["repeat"]
        require(type(number) is int and number >= 1, f"{name}: invalid repetition.")
        require((name, number) not in attempts, f"{name}: duplicate attempt.")
        attempts.add((name, number))
        require(row["category"] == case.category and row["question"] == case.question
                and same(row["expected"], case.expected), f"{name}: case does not match the answer key.")
        duration = row["duration_ms"]
        require(type(duration) in (int, float) and math.isfinite(duration) and duration >= 0,
                f"{name}: invalid time.")
        trace = row["trace"]
        if trace is None:
            require(row["passed"] is False and row["failure_type"] == "model_error" and row["failures"],
                    f"{name}: missing trace cannot earn credit.")
            incomplete += 1
            continue
        require(trace["mode"] == report["mode"] and trace["model"] == report["model"],
                f"{name}: inconsistent trace identity.")
        require(trace["format"] == expected_format, f"{name}: inconsistent policy version.")
        require("context" not in trace, f"{name}: extra inputs in a single-turn evaluation.")
        failures = grade(records, case, trace)
        calls = sum(event["observation"].get("tool") in TOOLS for event in trace["steps"])
        require(same(row["decisions"], len(trace["steps"])) and same(row["tool_calls"], calls),
                f"{name}: decision or tool count changed.")
        require(row["passed"] is (not failures) and row["failures"] == failures and
                row["failure_type"] == ("answer_mismatch" if failures else None),
                f"{name}: saved grade differs from replay.")
    if full:
        require(attempts == {(name, 1) for name in cases}, "Expected one attempt for every fixed case.")
    summary = summarize(rows)
    require(same(report["summary"], summary), "Summary differs from the attempts.")
    categories = {
        category: summarize([row for row in rows if row["category"] == category])
        for category in {row["category"] for row in rows}
    }
    require(same(report["categories"], categories), "Category totals differ from the attempts.")
    return summary, incomplete


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--full", action="store_true", help="Require all 60 cases exactly once.")
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        summary, incomplete = verify_report(report, full=args.full)
    except (KeyError, ValueError, TypeError, AttributeError, IndexError, OSError, RecursionError) as exc:
        print(f"Verification failed: {exc}", file=sys.stderr)
        return 1
    total = summary["total"]
    print(f"{report['mode']} | {summary['passed']}/{total} passed | "
          f"{total-incomplete} traces recomputed | {incomplete} incomplete attempts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
