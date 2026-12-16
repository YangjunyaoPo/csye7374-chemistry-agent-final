"""Command-line entry point for the Chemistry Experiment Results Assistant."""

import argparse
import json
from pathlib import Path
import sys

from agent_loop import (asks_about_yield_cause, comparison_scope, confirmed_units,
                        resume_agent, run_agent, verify_trace)
from chemistry_tools import ChemistryRecords
from model_client import ModelClient, ModelError

DATA = Path(__file__).resolve().parent / "examples" / "experiments.json"
DEMOS = {
    "comparison": "Using A as the baseline, how much lower is B's isolated yield? What in the record might help explain the difference, and how certain is that explanation?",
    "missing-unit": "Using A as the baseline, what is the numerical difference in isolated yield for experiment C?",
    "number-only": "What is B minus A in isolated yield? Just give the numerical difference and units.",
    "audit": "Check the notebook for missing fields, invalid numbers and incompatible units.",
    "multiple": "Using A as the baseline, compare trial B and trial K in isolated yield.",
}


def describe(result):
    if not result["ok"]:
        missing = ", ".join(result.get("missing_unit_ids", []))
        return f"{result['code']}: {result['message']}" + (f" Missing unit for {missing}." if missing else "")
    tool = result.get("tool")
    if tool == "compare_results":
        target = f"{result['value_b']} {result['unit_b']}"
        if "converted_b" in result:
            target = f"({target} converted to {result['converted_b']} {result['unit_a']})"
        return (f"{result['b']} minus {result['a']} = {target} - "
                f"{result['value_a']} {result['unit_a']} = {result['difference']} {result['difference_unit']}.")
    if tool == "audit_records":
        lines = [f"{result['record_count']} records, {len(result['issues'])} issues."]
        lines.extend(f"  {i['id']} at {i['source_ref']}: {i['code']} ({i['field']})"
                     for i in result["issues"])
        return "\n".join(lines)
    if tool == "read_record":
        r = result["record"]
        m = r["result"]
        return (f"{r['id']} | {m['metric'] or 'unnamed measurement'} = "
                f"{m['value'] or 'missing value'} {m['unit'] or '[unit missing]'}. "
                + " ".join(r["notes"]))
    if tool == "lookup_note":
        return f"Teaching note [{result['topic']}] {result['text']} Source: {result['source']}"
    if tool == "list_records":
        return ", ".join(f"{r['id']} ({r['title']})" for r in result['records'])
    return "Accepted."


def show_event(event):
    decision = event["decision"] if isinstance(event["decision"], dict) else {}
    obs = event["observation"]
    # Render only validated tool arguments and observations. The original proposal
    # remains in the trace for diagnosis and can contain unsupported claims.
    action = decision.get("action")
    args = decision.get("arguments")
    if not isinstance(action, str) or action not in {"ask", "report", "list_records", "read_record",
                                                      "compare_results", "lookup_note", "audit_records"}:
        action = "unrecognized"
    detail = json.dumps(args) if obs.get("tool") and obs.get("code") != "invalid_arguments" else ""
    print(f"\n[{event['step']}] Action: {action} {detail}".rstrip())
    print("    Observation:", describe(obs), flush=True)
    if "retry" in obs:
        print("    Retry guidance:", obs["retry"]["message"], flush=True)


def show_outcome(outcome):
    print(f"\nOutcome: {outcome['status']}")
    for item in outcome.get("evidence", []):
        print(f"  [step {item['step']}] {describe(item['result'])}")
    if outcome.get("kind") == "interpretation":
        print("  The records support a possible explanation only. These observations do not establish a cause.")
    if outcome["status"] == "needs_input":
        print("  Clarification:", outcome["question"])
    if outcome["status"] == "step_limit":
        print("  No validated answer. The decision limit was reached.")


def load_trace(path):
    with path.open("rb") as src:
        raw = src.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("The trace exceeds 2 MiB.")
    return json.loads(raw)


def practice_client(records, prior):
    """Recover the requested pair for offline practice. The next turn verifies the evidence."""
    from evaluation.simulation import ScenarioClient

    request = prior["request"]
    required, baseline, participants, expected, conflict = comparison_scope(records, request)
    explain = asks_about_yield_cause(request)
    if conflict:
        raise ValueError("Resolve the conflicting comparison before practicing a reply.")
    # A model can cite an empty field from read_record without first comparing.
    # Preserve the explicit order in the question. Never infer a unit here.
    if required and expected:
        return ScenarioClient(*expected, explain=explain)
    if required and baseline and not expected and len(participants - {baseline}) > 1:
        from evaluation.followup import MultipleTargets
        return MultipleTargets(baseline, sorted(participants - {baseline}), explain)
    for step in reversed(prior["steps"]):
        obs = step["observation"]
        if obs.get("code") == "missing_unit" and obs.get("tool") == "compare_results":
            return ScenarioClient(obs["a"], obs["b"], explain=explain)
    raise ValueError("Offline practice needs a clear comparison request or a blocked comparison.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ask", metavar="QUESTION", help="Run a new question through the model.")
    group.add_argument("--demo", choices=DEMOS, help="Run a sample question through the model.")
    group.add_argument("--replay", type=Path, metavar="TRACE", help="Verify recorded tool calls offline.")
    group.add_argument("--resume", type=Path, help="Continue a verified clarification with --unit ID=UNIT.")
    group.add_argument("--audit", action="store_true", help="Run the data quality tool directly, offline.")
    parser.add_argument("--unit", help="One user-confirmed unit for the cited record, such as C=percent.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--simulate", action="store_true", help="Practice a blocked comparison offline with --resume.")
    mode.add_argument("--live", action="store_true", help="Ask the configured model to continue with --resume.")
    parser.add_argument("--data", type=Path, help="Experiment log (JSON or CSV).")
    parser.add_argument("--save-trace", type=Path, help="Write a new trace to an unused destination.")
    args = parser.parse_args(argv)
    if (args.replay or args.audit) and args.save_trace:
        parser.error("Replay and direct audit do not write traces.")
    if args.resume and (not args.unit or "=" not in args.unit):
        parser.error("--resume requires --unit ID=UNIT.")
    if args.resume and not (args.live or args.simulate):
        parser.error("Choose --simulate or --live when resuming a run.")
    if not args.resume and (args.unit is not None or args.simulate or args.live):
        parser.error("--unit, --simulate and --live apply only to --resume.")
    try:
        use_lab = args.audit or args.demo in {"multiple", "audit"}
        default_data = DATA.with_name("lab.csv") if use_lab else DATA
        records = ChemistryRecords.from_path(args.data or default_data)
        if args.audit:
            print(describe(records.run("audit_records", {})))
            return 0
        if args.replay:
            trace = load_trace(args.replay)
            result = verify_trace(records, trace)
            print("Offline replay | recomputed all observations |", trace["mode"], trace["model"])
            if "context" in trace:
                print("User-supplied units:", confirmed_units(trace["context"]))
            print("Request:", trace["request"])
            for event in trace["steps"]:
                show_event(event)
        else:
            if args.save_trace and args.save_trace.exists():
                raise ValueError("Trace path already exists. Choose a new filename.")
            if args.resume:
                prior = load_trace(args.resume)
                verify_trace(records, prior)
                record_id, unit = args.unit.split("=", 1)
                client = practice_client(records, prior) if args.simulate else ModelClient()
                print("Offline simulation:" if args.simulate else "Live model:", client.model)
                print("Resuming:", prior["request"], "\nUser-supplied unit:", args.unit, flush=True)
                trace = resume_agent(records, prior, record_id, unit, client, on_step=show_event)
            else:
                question = args.ask if args.ask is not None else DEMOS[args.demo]
                client = ModelClient()
                print("Live model:", client.model, "\nRequest:", question, flush=True)
                trace = run_agent(records, question, client, on_step=show_event)
            result = trace["outcome"]
            if args.save_trace:
                args.save_trace.parent.mkdir(parents=True, exist_ok=True)
                with args.save_trace.open("x", encoding="utf-8") as out:
                    json.dump(trace, out, indent=2, ensure_ascii=True, allow_nan=False)
                    out.write("\n")
        show_outcome(result)
        return 1 if result["status"] == "step_limit" else 0
    except (OSError, ValueError, RecursionError, ModelError) as exc:
        print(f"Could not complete the request: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
