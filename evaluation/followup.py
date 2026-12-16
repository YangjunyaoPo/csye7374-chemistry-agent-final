"""Deterministic rehearsal of a comparison after a student fills a missing unit."""

import json

from evaluation.simulation import action, clarification


class MultipleTargets:
    model = "offline-multiple-targets-v1"
    is_simulation = True

    def __init__(self, baseline, targets, explain=False):
        self.baseline = baseline
        self.targets = targets
        self.explain = explain

    def decide(self, messages):
        updates = [json.loads(message["content"]) for message in messages[3::2]]
        events = [entry for entry in updates if "tool_observation" in entry]
        results = [entry["tool_observation"] for entry in events]
        if results and not results[-1]["ok"]:
            obs = results[-1]
            args = {"question": clarification(obs)}
            if "tool" in obs:
                args["step"] = events[-1]["observed_step"]
            return action("ask", "Resolve the remaining blocker.", **args)
        compared = {r["b"] for r in results if r["tool"] == "compare_results"}
        for target in self.targets:
            if target not in compared:
                return action("compare_results", "Check the target in the updated notebook.",
                              a=self.baseline, b=target)
        if self.explain:
            inspected = {r["record"]["id"] for r in results if r["tool"] == "read_record"}
            for target in self.targets:
                if target not in inspected:
                    return action("read_record", "Check the target observation.", id=target)
            if not any(r["tool"] == "lookup_note" for r in results):
                return action("lookup_note", "Check the interpretation limits.", topic="yield")
        return action("report", "Cite all targets checked this turn.",
                      kind="interpretation" if self.explain else "comparison",
                      steps=[entry["observed_step"] for entry in events])
