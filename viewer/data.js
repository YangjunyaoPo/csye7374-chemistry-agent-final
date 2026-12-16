"use strict";

// Validate the display format only. The Python replay command checks the evidence.
const supportedTraces = ["chemistry-agent-trace-v1", "chemistry-agent-trace-v1.1", "chemistry-agent-trace-v2", "chemistry-agent-trace-v2.1", "chemistry-agent-trace-v2.2"];
const categoryLabels = new Map([
  ["numeric", "Numerical comparisons"], ["missing", "Missing information"],
  ["units", "Unit handling"], ["paraphrase", "Rephrased questions"],
  ["invalid", "Invalid requests"], ["causal", "Causal explanations"],
]);

function isObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isText(value) {
  return typeof value === "string" && value.trim().length > 0;
}

function isTrace(run, depth = 0) {
  if (depth > 10 || !supportedTraces.includes(run?.format) || !isText(run.request)
      || !isText(run.model) || !["live", "simulation"].includes(run.mode)
      || (run.format.startsWith("chemistry-agent-trace-v1") && run.mode !== "live")
      || !Array.isArray(run.steps) || !run.steps.length || run.steps.length > 10
      || !["reported", "needs_input", "step_limit"].includes(run.outcome?.status)) return false;
  if (run.context != null) {
    const {prior, correction} = run.context;
    if (!isText(correction?.id) || !isText(correction?.unit) || !isTrace(prior, depth + 1) ||
        !Number.isInteger(correction.step) || correction.step < 1 || correction.step > prior.steps.length) return false;
  }
  return run.steps.every((item, index) => item?.step === index + 1 &&
    Object.hasOwn(item, "decision") && isObject(item.observation) &&
    typeof item.observation.ok === "boolean");
}

function isReport(value) {
  return value?.format === "chemistry-evaluation-v1" && isText(value.model) &&
    ["simulation", "live"].includes(value.mode) &&
    Array.isArray(value.results) && value.results.length > 0 &&
    value.results.every(row => isText(row?.id) && isText(row.category) && isText(row.question) &&
      typeof row.passed === "boolean" && Array.isArray(row.failures) &&
      row.failures.every(isText) &&
      (row.trace == null ? !row.passed : isTrace(row.trace) &&
        row.trace.mode === value.mode && row.trace.model === value.model));
}

function display(value, fallback = "Missing") {
  if (typeof value === "number" || isText(value)) return String(value);
  return fallback;
}

function actionName(decision) {
  const args = decision?.arguments;
  const action = display(decision?.action, "Invalid decision");
  if (!isObject(args)) return action;
  if (action === "compare_results") return `compare_results(${display(args.a)}, ${display(args.b)})`;
  if (action === "read_record") return `read_record(${display(args.id)})`;
  if (action === "lookup_note") return `lookup_note(${display(args.topic)})`;
  if (action === "report") return `report(${display(args.kind)})`;
  if (action === "ask" && Number.isInteger(args.step)) return `ask(step=${args.step})`;
  return action + "()";
}

function groupRows(rows) {
  const groups = new Map();
  for (const row of rows) {
    if (!groups.has(row.category)) groups.set(row.category, {passed: 0, total: 0});
    const group = groups.get(row.category);
    group.total++;
    if (row.passed) group.passed++;
  }
  return groups;
}
