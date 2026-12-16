"""Evaluate the classroom agent serially. Run without arguments for the offline suite."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import mean
import sys
from time import perf_counter

from agent_loop import POLICIES, TOOLS, run_agent
from chemistry_tools import ChemistryRecords
from evaluation.cases import CASES
from evaluation.grading import grade
from evaluation.simulation import ScenarioClient
from model_client import ModelClient, ModelError

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "examples" / "lab.csv"


def run_case(records, case, client, repeat=1, *, policy="feedback"):
    events = []
    trace = None
    failure_type = None
    started = perf_counter()
    try:
        trace = run_agent(records, case.question, client, on_step=events.append, policy=policy)
    except ModelError as exc:
        failure_type = "model_error"
        failures = [str(exc)]
    elapsed = round((perf_counter() - started) * 1000, 3)
    if trace is not None:
        try:
            failures = grade(records, case, trace)
            if failures:
                failure_type = "answer_mismatch"
        except ValueError as exc:
            failure_type = "verification_error"
            failures = [str(exc)]
    tool_calls = sum(event["observation"].get("tool") in TOOLS for event in events)
    return {
        "id": case.id, "category": case.category, "question": case.question,
        "expected": case.expected, "repeat": repeat, "duration_ms": elapsed,
        "decisions": len(events), "tool_calls": tool_calls,
        "passed": not failures, "failures": failures, "failure_type": failure_type,
        "trace": trace,
        **({"partial_steps": events} if trace is None else {}),
    }


def summarize(rows):
    total = len(rows)
    passed = sum(item["passed"] for item in rows)
    by_task = {}
    for status in ("reported", "needs_input"):
        subset = [row for row in rows if row["expected"]["status"] == status]
        by_task[status] = {"total": len(subset), "passed": sum(row["passed"] for row in subset)}
    return {
        "total": total, "passed": passed, "failed": total - passed, "pass_rate": passed / total,
        "mean_tool_calls": round(mean(row["tool_calls"] for row in rows), 3),
        "mean_duration_ms": round(mean(row["duration_ms"] for row in rows), 3),
        "by_expected_status": by_task,
        "failure_counts": dict(Counter(row["failure_type"] for row in rows if not row["passed"])),
    }


def evaluate(cases=CASES, *, live_client=None, repeat=1, fault=None, policy="feedback", on_result=None):
    mode = "live" if live_client is not None else "simulation"
    if live_client is not None and getattr(live_client, "is_simulation", False):
        raise ValueError("A simulation client cannot produce a live evaluation.")
    records = ChemistryRecords.from_path(DATA)
    results = []
    for attempt in range(1, repeat + 1):
        for case in cases:
            client = live_client
            if client is None:
                client = ScenarioClient(case.expected["baseline"], case.expected["target"],
                                        explain=case.category == "causal", fault=fault)
            row = run_case(records, case, client, attempt, policy=policy)
            if row["trace"] is not None and row["trace"].get("mode") != mode:
                raise ValueError(f"Trace mode conflicts with the {mode} evaluation for {case.id}.")
            results.append(row)
            if on_result is not None:
                on_result(row)
    categories = {}
    for category in dict.fromkeys(case.category for case in cases):
        categories[category] = summarize([r for r in results if r["category"] == category])
    return {
        "format": "chemistry-evaluation-v1",
        "policy": policy,
        "mode": mode,
        "model": live_client.model if live_client is not None else ScenarioClient.model,
        "dataset_sha256": records.source_sha256,
        "answer_key_sha256": sha256((ROOT / "evaluation" / "cases.py").read_bytes()).hexdigest(),
        "fault": fault, "summary": summarize(results), "categories": categories, "results": results,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--case", metavar="ID", help="One case, e.g. missing-01")
    scope.add_argument("--category", choices=sorted({c.category for c in CASES}))
    scope.add_argument("--all", action="store_true", help="Select every case explicitly")
    parser.add_argument("--repeat", type=int, default=1, help="Serial passes through the selection")
    parser.add_argument("--live", action="store_true", help="Use the configured chat model")
    parser.add_argument("--policy", choices=list(POLICIES), default="feedback",
                        help="Select initial, compact or feedback instructions and pair checks.")
    parser.add_argument("--fault", choices=["vague"], help="Negative control for missing-01")
    parser.add_argument("--output", type=Path, help="New JSON report including traces")
    args = parser.parse_args(argv)
    cases = [c for c in CASES if (not args.case or args.case == c.id)
             and (not args.category or args.category == c.category)]
    if not cases or args.repeat < 1:
        parser.error("Select an existing case and a positive repeat count.")
    if args.fault and (args.live or args.case != "missing-01"):
        parser.error("Use --fault vague with the offline --case missing-01 only.")
    if args.live:
        if not (args.case or args.category or args.all):
            parser.error("Live runs require an explicit --case, --category or --all.")
        if not all(os.environ.get(name, "").strip() for name in ("CHEM_BASE_URL", "CHEM_MODEL")):
            parser.error("Live runs require explicit CHEM_BASE_URL and CHEM_MODEL values.")
    if args.output and args.output.exists():
        parser.error("Choose a new report path to preserve previous evidence.")

    try:
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
        live = ModelClient() if args.live else None
        def progress(row):
            outcome = "passed" if row["passed"] else row["failure_type"]
            print(f"{row['id']} attempt {row['repeat']}: {outcome} ({row['decisions']} decisions)", flush=True)

        report = evaluate(cases, live_client=live, repeat=args.repeat, fault=args.fault, policy=args.policy,
                          on_result=progress if args.live else None)
        if args.output:
            with args.output.open("x", encoding="utf-8") as stream:
                json.dump(report, stream, indent=2, ensure_ascii=True, allow_nan=False)
                stream.write("\n")
    except (ValueError, ModelError, OSError) as exc:
        print(f"Evaluation error: {exc}", file=sys.stderr)
        return 2

    if args.live:
        print("Live model:", report["model"])
    else:
        print("Offline simulation with supplied intent. This measures tool and evidence handling.")
    for name, stats in report["categories"].items():
        print(f"{name:12} {stats['passed']}/{stats['total']}")
    for row in report["results"]:
        if not row["passed"]:
            print(f"{row['id']} run {row['repeat']} ({row['failure_type']}):", " ".join(row["failures"]))
    summary = report["summary"]
    print(f"Total: {summary['passed']}/{summary['total']} matched. Mean tool calls: {summary['mean_tool_calls']}.")
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
