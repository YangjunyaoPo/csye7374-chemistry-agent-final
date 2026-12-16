"""A test double with known operands. It never calls a model or reads the answer key."""

import json


def action(name, reason, **arguments):
    return {"action": name, "arguments": arguments, "reason": reason}


def clarification(obs):
    code = obs["code"]
    if code.startswith("missing_"):
        field = code.removeprefix("missing_")
        record_id = obs[f"{code}_ids"][0]
        return f"What is the recorded {field} for trial {record_id}?"
    if code == "invalid_value":
        return f"What is the correct numeric value for trial {obs['invalid_value_id']}?"
    if code == "unknown_record":
        return f"Which trial ID should replace the unknown ID {obs['unknown_ids'][0]}?"
    return {
        "different_groups": "Which trials belong to the same comparison group?",
        "same_record": "Which two distinct records should I use?",
        "different_units": "Could you confirm the units for the two measurements?",
        "different_metrics": "Which records measure the same metric?",
    }.get(code, "Can you clarify the requested comparison?")


class ScenarioClient:
    """Exercise the dispatcher and observation loop with a deterministic policy."""

    is_simulation = True
    model = "offline-scenario-v1"

    def __init__(self, baseline, target, *, explain=False, fault=None):
        self.baseline = baseline
        self.target = target
        self.explain = explain
        self.fault = fault

    def decide(self, messages):
        # The scenario supplies intent only. Tool observations decide the next step.
        # A resumed turn can start with a confirmed unit before its first tool call.
        update = json.loads(messages[-1]["content"]) if len(messages) > 2 else {}
        if "tool_observation" not in update:
            return action("compare_results", "Check the requested comparison.",
                          a=self.baseline, b=self.target)

        obs = update["tool_observation"]
        step = update["observed_step"]
        if not obs["ok"]:
            if obs.get("code") == "missing_unit":
                return action("read_record", "Check the original unit field.",
                              id=obs["missing_unit_ids"][0])
            if obs.get("code") == "direction_mismatch" and "expected_arguments" in obs:
                return action("compare_results", "Retry the requested order.", **obs["expected_arguments"])
            if not obs.get("tool"):
                # A rejected report or question is not a citable data tool.
                return action("ask", "Clarify the unsupported request.", question=clarification(obs))
            return action("ask", "Resolve the blocker.", step=step, question=clarification(obs))

        if obs["tool"] == "read_record" and not obs["record"]["result"]["unit"]:
            question = f"What unit did trial {obs['record']['id']} use?"
            if self.fault == "vague":
                question = "Could you provide more information?"
            return action("ask", "Ask about the missing field.", step=step, question=question)
        if not self.explain:
            return action("report", "Cite the checked difference.", kind="comparison", steps=[step])
        if obs["tool"] == "compare_results":
            return action("read_record", "Inspect the target's observations.", id=self.target)
        if obs["tool"] == "read_record":
            return action("lookup_note", "Check a teaching note before interpreting yield.",
                          topic="transfer" if self.target == "B" else "yield")
        return action("report", "Cite the comparison, record and background.",
                      kind="interpretation", steps=[step - 2, step - 1, step])
