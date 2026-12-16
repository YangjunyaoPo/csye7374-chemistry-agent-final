"""Compare three recorded policy runs, retaining improvements and regressions."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from verify_evaluation import require, verify_report

EVIDENCE = Path(__file__).resolve().parent / "evaluation"


def stats(report):
    summary, incomplete = verify_report(report, full=True)
    rows = report["results"]
    traces = [row["trace"] for row in rows if row["trace"]]
    statuses = Counter(t["outcome"]["status"] for t in traces)
    actions = Counter(str(step["decision"].get("action", "invalid")) for t in traces for step in t["steps"])
    return {
        "passed": summary["passed"], "attempts": summary["total"], "incomplete": incomplete,
        "outcomes": dict(statuses),
        "decisions": sum(row["decisions"] for row in rows),
        "tool_calls": sum(row["tool_calls"] for row in rows),
        "median_seconds": round(median(row["duration_ms"] for row in rows) / 1000, 3),
        "actions_in_complete_traces": dict(actions),
        "passed_by_category": {name: data["passed"] for name, data in report["categories"].items()},
    }


def changes(initial, revised):
    result = {}
    statuses = [{r["id"]: r["passed"] for r in data["results"]} for data in (initial, revised)]
    for label, pair in [("gained", (False, True)), ("lost", (True, False)), ("both_failed", (False, False))]:
        result[label] = [key for key, ok in statuses[0].items() if (ok, statuses[1][key]) == pair]
    return result


def compare(initial, compact, feedback):
    require(initial["mode"] == compact["mode"] == feedback["mode"] == "live", "Use recorded model runs.")
    require(initial.get("policy", "initial") == "initial" and compact.get("policy") in {"compact", "current"}
            and feedback.get("policy") == "feedback", "Expected initial, compact and feedback policies.")
    require(initial["model"] == compact["model"] == feedback["model"], "Use the same model identifier.")
    return {
        "initial": stats(initial), "compact": stats(compact), "feedback": stats(feedback),
        "initial_to_compact": changes(initial, compact), "compact_to_feedback": changes(compact, feedback),
        "initial_to_feedback": changes(initial, feedback),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initial", type=Path, default=EVIDENCE / "live-initial.json")
    parser.add_argument("--compact", type=Path, default=EVIDENCE / "live-compact.json")
    parser.add_argument("--feedback", type=Path, default=EVIDENCE / "live.json")
    args = parser.parse_args()
    reports = [json.loads(p.read_text(encoding="utf-8")) for p in (args.initial, args.compact, args.feedback)]
    print(json.dumps(compare(*reports), indent=2))
