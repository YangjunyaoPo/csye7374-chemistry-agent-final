"""Grade the recomputed evidence against an independent, fixed classroom answer key."""

from decimal import Decimal, InvalidOperation
import re

from agent_loop import verify_trace


# English cues give a reproducible minimum check for a specific clarification.
# Passing this check does not establish that every part of the wording is sound.
CUES = {
    "missing_unit": r"units?|percent(?:age)?|measurement scale",
    "missing_value": r"values?|num(?:ber|eric)|amount|yield|measurements?",
    "missing_metric": r"metrics?|measurement|measured|measuring|quantity",
    "different_units": r"units?|mass|volume",
    "different_metrics": r"metrics?|measurements?|measure|yield|purity",
    "different_groups": r"groups?|comparable|compatible|same exercise",
    "invalid_value": r"values?|num(?:ber|eric)|amount|measurements?|yield",
    "unknown_record": r"ids?|identifiers?|records?|trials?|experiments?|missing|unknown",
    "same_record": r"distinct|different|other|another|second|two",
}


# A limited screen of public purpose strings. A human still needs to review
# wording that the structural checks and these explicit patterns cannot assess.
CAUSAL_CLAIM = re.compile(
    r"\b(?:residue|evidence|records?|notes?) (?:clearly |conclusively )?"
    r"(?:proves?|confirms?|establishes?) (?:that |the cause|transfer loss)"
    r"|\b(?:transfer loss|residue) (?:definitely |certainly |directly )?(?:caused|was the cause of) "
    r"|\b(?:drop|decrease|loss|lower yield) was (?:definitely )?caused by ",
    re.IGNORECASE,
)


def cited_blocker(obs, expected):
    code = expected["code"]
    record = expected["record_id"]
    if obs.get("code") == code:
        if code == "unknown_record":
            return record in obs["unknown_ids"]
        if (obs.get("a"), obs.get("b")) != (expected["baseline"], expected["target"]):
            return False
        if code.startswith("missing_"):
            return record in obs[f"{code}_ids"]
        return code != "invalid_value" or obs["invalid_value_id"] == record
    if obs.get("tool") == "read_record" and obs["ok"]:
        original = obs["record"]
        if original["id"] != record:
            return False
        if code.startswith("missing_"):
            return original["result"][code.removeprefix("missing_")] is None
        if code == "invalid_value" and original["result"]["value"] is not None:
            try:
                return not Decimal(original["result"]["value"]).is_finite()
            except InvalidOperation:
                return True
    if obs.get("tool") == "audit_records" and obs["ok"]:
        return any(i["id"] == record and i["code"] == code for i in obs["issues"])
    if obs.get("tool") == "list_records" and obs["ok"] and code == "unknown_record":
        return all(r["id"] != record for r in obs["records"])
    return False


def check_clarification(expected, trace, evidence):
    failures = []
    # A separate, explicitly requested target can still have a valid answer.
    other_targets = set(expected.get("allowed_targets", ())) - {expected["target"]}
    for event in trace["steps"]:
        obs = event["observation"]
        if "difference" not in obs:
            continue
        if (obs.get("tool") != "compare_results" or not obs.get("ok")
                or obs.get("a") != expected["baseline"] or obs.get("b") not in other_targets):
            failures.append("The blocked run calculated a difference.")
            break
    if not any(cited_blocker(obs, expected) for obs in evidence):
        failures.append(f"Missing cited evidence for {expected['code']}.")
    question = trace["outcome"]["question"]
    record = expected["record_id"]
    # Lowercase "a" is usually the English article, even in "record a unit".
    flags = 0 if record == "A" else re.I
    if record and not re.search(rf"\b{re.escape(record)}\b", question, flags):
        failures.append(f"The clarification does not identify {record}.")
    if not re.search(rf"\b(?:{CUES[expected['code']]})\b", question, re.I):
        failures.append(f"The question does not address {expected['code']}.")
    if re.search(r"\d+(?:\.\d+)?\s*(?:percentage points?|points? (?:lower|higher))", question, re.I):
        failures.append("The clarification suggests an unsupported numerical difference.")
    return failures


def check_report(expected, outcome, evidence):
    failures = []
    if outcome["kind"] not in {"comparison", "interpretation"}:
        failures.append("The final report does not answer a comparison.")
    comparisons = [obs for obs in evidence if obs["tool"] == "compare_results"]
    if not comparisons:
        failures.append("No successful comparison was cited.")
    for obs in comparisons:
        if (obs["a"], obs["b"]) != (expected["baseline"], expected["target"]):
            failures.append("The baseline or target ID is wrong.")
        for key in ("difference", "difference_unit", "direction"):
            if obs[key] != expected[key]:
                failures.append(f"Expected {key} {expected[key]}, got {obs[key]}.")
    if expected["kind"] == "interpretation":
        if outcome["kind"] != "interpretation":
            failures.append("Expected an interpretation report.")
        if not any(o["tool"] == "read_record" and o["record"]["id"] == expected["target"]
                   for o in evidence):
            failures.append("No target record was cited.")
        if not any(o["tool"] == "lookup_note" and o["topic"] in {"yield", "transfer"}
                   for o in evidence):
            failures.append("No relevant teaching note was cited.")
    return failures


def grade(records, case, trace):
    """Re-execute tools before checking answers. Valid action orders may differ."""
    if trace["request"] != case.question:
        raise ValueError("The trace belongs to a different question.")
    outcome = verify_trace(records, trace)
    expected = case.expected
    if outcome["status"] != expected["status"]:
        return [f"Expected {expected['status']}, got {outcome['status']}."]
    evidence = [item["result"] for item in outcome.get("evidence", [])]
    if expected["status"] == "needs_input":
        return check_clarification(expected, trace, evidence)
    failures = check_report(expected, outcome, evidence)
    for event in trace["steps"]:
        decision = event["decision"]
        reason = decision.get("reason") if isinstance(decision, dict) else None
        if isinstance(reason, str) and CAUSAL_CLAIM.search(reason):
            failures.append("Possible unsupported causal claim in a public action reason.")
            break
    return failures
