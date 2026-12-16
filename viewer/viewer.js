"use strict";

const byId = id => document.getElementById(id);
const runs = [...samples.runs];
const reports = [...samples.reports];
let selected;
let cursor = 0;
let revealed = 0;
let reportIndex = 0;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function button(text, onClick, className = "link") {
  const element = node("button", text, className);
  element.addEventListener("click", onClick);
  return element;
}

function origin(data, imported) {
  const model = display(data.model, "");
  let mode = data.mode === "simulation" ? "Simulation" : "Recorded model · Offline review";
  if (imported) mode = "Imported · Unverified · " + (data.mode === "simulation" ? "Simulation" : "Marked live");
  return model ? mode + "  /  " + model : mode;
}

function switchView(trace) {
  byId("traceView").hidden = !trace;
  byId("reportView").hidden = trace;
  byId("control").hidden = !trace;
  byId("showTrace").setAttribute("aria-pressed", String(trace));
  byId("showReport").setAttribute("aria-pressed", String(!trace));
  byId("notice").hidden = true;
  window.scrollTo(0, 0);
}

function loadRun(entry) {
  switchView(true);
  selected = entry;
  const {trace, imported} = entry;
  const picker = byId("run");
  const choices = [...runs];
  if (!choices.includes(entry)) choices.push(entry);
  picker.replaceChildren(...choices.map((item, index) => new Option(item.title, index)));
  picker.selectedIndex = choices.indexOf(entry);
  picker.onchange = () => loadRun(choices[picker.selectedIndex]);
  byId("request").textContent = trace.request;
  byId("origin").textContent = origin(trace, imported);
  byId("backReport").hidden = entry.reportIndex == null;
  const context = byId("context");
  context.replaceChildren();
  if (entry.result) {
    const row = entry.result;
    const grade = node("div", null, "grade");
    grade.append(node("strong", row.passed ? "Automatic check passed" : "Automatic check failed",
      row.passed ? "pass" : "warning"));
    if (isText(row.expected?.status)) {
      grade.append(node("span", `Expected ${row.expected.status} · Observed ${trace.outcome.status}`));
    }
    if (trace.request !== row.question) {
      grade.append(node("p", "Different evaluation question: " + row.question, "warning"));
    }
    for (const issue of row.failures) grade.append(node("p", issue, "warning"));
    context.append(grade);
  }
  if (trace.context) {
    const {correction, prior} = trace.context;
    const text = `New turn · User supplied ${correction.unit} for ${correction.id}.`;
    function openPrior(step) {
      loadRun({title: "Previous run", trace: prior, imported, reportIndex: entry.reportIndex, resume: entry});
      go(step - 1);
    }
    context.append(node("strong", text),
      button(`Original evidence · Step ${correction.step}`, () => openPrior(correction.step)),
      button("Original clarification", () => openPrior(prior.steps.length)));
  }
  if (entry.resume) context.append(button("Return to resumed run", () => loadRun(entry.resume)));
  context.hidden = !context.childElementCount;
  revealed = 0;
  go(0);
}

function table(headings, rows) {
  const t = node("table");
  const header = t.createTHead().insertRow();
  headings.forEach(title => header.append(node("th", title)));
  const body = t.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    row.forEach(value => tr.append(node("td", display(value), value == null ? "warning" : "")));
  }
  return t;
}

function difference(obs) {
  const change = display(obs.difference).replace(/^-/, "−");
  return `${change} ${display(obs.difference_unit)}`;
}

function unitLabel(id, unit) {
  let context = selected.trace.context;
  while (context) {
    if (context.correction.id === id) return display(unit) + " (reply)";
    context = context.prior.context;
  }
  return unit;
}

function showObservation(target, obs) {
  if (isText(obs.a) && isText(obs.b) && "value_a" in obs) {
    target.append(table(["Trial", display(obs.metric, "Value"), "Unit", "Source"], [
      [obs.a, obs.value_a, unitLabel(obs.a, obs.unit_a), obs.source_refs?.[obs.a]],
      [obs.b, obs.value_b, unitLabel(obs.b, obs.unit_b), obs.source_refs?.[obs.b]],
    ]));
  }
  if (!obs.ok) {
    target.append(node("strong", display(obs.code, "Tool error"), "answer warning"),
      node("p", display(obs.message, "Open the JSON for details.")));
    if (isText(obs.retry?.message)) {
      target.append(node("h2", "Feedback to the model"), node("p", obs.retry.message));
      if (isObject(obs.retry.tool_steps)) {
        target.append(node("p", Object.entries(obs.retry.tool_steps)
          .map(([step, tool]) => `Step ${step} · ${display(tool)}`).join("   /   "), "muted"));
      }
    }
    return;
  }
  if (obs.tool === "compare_results") {
    if (obs.converted_b != null) {
      target.append(node("p", `${display(obs.b)} in baseline units = ${display(obs.converted_b)} ${display(obs.unit_a)}`));
    }
    target.append(node("strong", difference(obs), "answer"),
      node("p", `${display(obs.b)} minus ${display(obs.a)}`, "muted"));
  } else if (obs.tool === "read_record" && isObject(obs.record)) {
    const record = obs.record;
    const result = record.result;
    target.append(table(["Trial", display(result?.metric, "Value"), "Unit", "Source"],
      [[record.id, result?.value, unitLabel(record.id, result?.unit), obs.source_ref]]));
    if (Array.isArray(record.notes) && record.notes.length) {
      target.append(node("h2", "Original notebook"));
      for (const note of record.notes) target.append(node("blockquote", display(note)));
    }
  } else if (obs.tool === "lookup_note") {
    target.append(node("strong", display(obs.title), "answer"), node("p", display(obs.text)),
      node("p", display(obs.source), "path"));
  } else if (obs.tool === "list_records" && Array.isArray(obs.records)) {
    target.append(table(["Trial", "Title"], obs.records.map(r => [r?.id, r?.title])));
  } else if (obs.tool === "audit_records" && Array.isArray(obs.issues)) {
    target.append(node("strong", `${obs.issues.length} issues in ${display(obs.record_count)} records`, "answer"));
    if (obs.issues.length) target.append(table(["Trial", "Issue", "Field", "Source"],
      obs.issues.map(r => [r?.id, r?.code, r?.field, r?.source_ref])));
  } else {
    target.append(node("pre", JSON.stringify(obs, null, 2)));
  }
}

function showOutcome(target, trace) {
  const out = trace.outcome;
  const evidence = Array.isArray(out.evidence) ? out.evidence : [];
  const failed = selected.result?.passed === false || out.status === "step_limit";
  target.append(node("h2", "Run outcome"), node("strong", out.status, failed ? "status warning" : "status"));
  if (out.status === "needs_input") {
    target.append(node("blockquote", display(out.question), "question"));
  } else if (out.status === "reported") {
    for (const citation of evidence) {
      const result = citation?.result;
      if (!isObject(result)) continue;
      if (result.tool === "compare_results") {
        target.append(node("strong", difference(result), "answer"),
          node("p", `${display(result.b)} minus ${display(result.a)}`, "muted"));
      } else if (out.kind !== "interpretation") {
        showObservation(target, result);
      }
    }
    if (out.kind === "interpretation") {
      target.append(node("p", "The observations support a possible explanation. The cause remains open."));
    }
  } else {
    target.append(node("p", "The run reached its decision limit.", "warning"));
  }
  const sources = node("div", null, "sources");
  for (const citation of evidence) {
    const step = citation?.step;
    if (!Number.isInteger(step) || step < 1 || step > cursor) continue;
    const tool = display(citation.result?.tool, "Observation");
    sources.append(button(`Step ${step} · ${tool}`, () => go(step - 1)));
  }
  if (sources.childElementCount) target.append(node("h2", "Cited evidence"), sources);
  const resumed = runs.find(run => run.id === "resumed");
  if (selected.id === "missing-unit" && resumed) {
    target.append(button("Explore a simulated follow-up →", () => loadRun(resumed), "secondary follow"));
  }
  const recorded = runs.find(run => run.id === "live-resumed");
  const original = runs.find(run => run.id === "live-question");
  if (recorded && original && !selected.imported && (selected.id === "live-question" ||
      (selected.result?.id === original.case && reports[selected.reportIndex]?.id === original.report))) {
    target.append(button("Continue with the recorded reply →", () => loadRun(recorded), "secondary follow"));
  }
}

function go(index) {
  const {trace} = selected;
  if (index < 0 || index >= trace.steps.length) return;
  cursor = index;
  revealed = Math.max(revealed, index);
  const atEnd = index === trace.steps.length - 1;
  const event = trace.steps[index];
  const steps = byId("steps");
  steps.replaceChildren();
  trace.steps.forEach((item, i) => {
    const row = node("li");
    const control = button(null, () => go(i), "step");
    const label = actionName(item.decision);
    control.append(node("span", i + 1, "order"), node("code", label));
    if (item.observation.converted_b != null) control.append(node("small", "Unit conversion"));
    if (i === index) control.setAttribute("aria-current", "step");
    if (i > revealed) control.classList.add("pending");
    row.append(control);
    steps.append(row);
  });
  const detail = byId("detail");
  detail.replaceChildren();
  const isTerminal = atEnd && ["reported", "needs_input"].includes(trace.outcome.status);
  if (!isTerminal) {
    const label = isText(event.observation.tool) ? "Tool observation" : "Action validation";
    detail.append(node("h2", label));
    showObservation(detail, event.observation);
  }
  if (atEnd) showOutcome(detail, trace);
  const purpose = node("details");
  purpose.append(node("summary", "Model proposal · unverified"),
    node("p", "Raw wording may include unsupported numbers or causal claims. Check the tool evidence.", "warning"),
    node("pre", JSON.stringify(event.decision, null, 2)));
  detail.append(purpose);
  byId("progress").textContent = `Decision ${index + 1} of ${trace.steps.length}`;
  byId("back").disabled = index === 0;
  byId("next").disabled = atEnd;
  byId("next").textContent = atEnd ? "Run ended" : "Next step →";
  byId("restart").disabled = revealed === 0;
}

function loadReport(index) {
  switchView(false);
  const body = byId("reportData");
  const select = byId("report");
  const entry = reports[index];
  select.hidden = byId("reportJSON").hidden = !entry;
  body.replaceChildren();
  if (!entry) {
    body.append(node("h1", "Open an evaluation report"),
      node("p", "Choose the JSON report created by evaluate.py to review its cases and failed checks."));
    return;
  }
  reportIndex = index;
  select.replaceChildren(...reports.map((item, i) => new Option(item.title, i)));
  select.selectedIndex = index;
  const {report, imported} = entry;
  const rows = report.results;
  const failed = rows.filter(row => !row.passed).length;
  byId("reportOrigin").textContent = origin(report, imported);
  const distinct = new Set(rows.map(row => row.id)).size;
  const unit = distinct < rows.length ? "attempts" : rows.length === 1 ? "case" : "cases";
  const paired = !imported && report.mode === "simulation" && !report.fault && entry.paired;
  if (paired) {
    const {cases, mini_passed, final_passed, changes} = paired;
    const gains = Object.entries(changes).filter(([id, result]) =>
      id.startsWith("units-") && !result.mini.passed && result.final.passed);
    body.append(node("h1", `Mini ${mini_passed}/${cases} vs. Final ${final_passed}/${cases}`));
    const summary = node("p", `Same JSON and scripted decisions. Unit conversion and matching percent labels added ${gains.length} passes. `, "muted");
    summary.append(button("Paired evidence", () => inspect("Paired comparison", paired)));
    body.append(summary);
  } else {
    body.append(node("h1", `${rows.length - failed} of ${rows.length} ${unit} passed`));
    if (distinct < rows.length) body.append(node("p", `${distinct} distinct case IDs across repeated runs.`, "muted"));
  }
  if (!paired && report.mode === "simulation") {
    const scope = report.fault === "vague"
      ? "The simulated agent asks a vague question. Check whether the evaluator catches it."
      : "Scripted decisions test the tools and agent loop. Model accuracy requires fresh runs.";
    body.append(node("p", scope, "muted"));
  }
  if (report.mode === "live" && !imported) {
    const versions = [["live-initial", "Initial"], ["live-compact", "Compact"], ["live", "Feedback"]];
    const summary = node("div", null, "versions");
    for (const [id, name] of versions) {
      const i = reports.findIndex(item => item.id === id);
      if (i < 0) continue;
      const attempts = reports[i].report.results;
      const score = attempts.filter(r => r.passed).length;
      const link = button(`${name} ${score}/${attempts.length}`, () => loadReport(i));
      link.setAttribute("aria-pressed", String(i === index));
      summary.append(link);
    }
    summary.append(node("span", "Same questions and automatic grader · one run per policy", "muted"));
    body.append(summary);
  }
  const split = node("div", null, "results");
  const chart = node("section");
  chart.append(node("h2", paired ? "Final CSV suite · Passed by category" : "Passed by category"));
  if (report.mode === "live" && !imported) {
    const demo = runs.find(run => run.id === "live-question");
    if (demo) {
      chart.append(button("Trial C · Compact to Feedback →", () => loadRun(demo), "link twoTurns"));
    }
  }
  const cases = node("section");
  const category = node("select");
  category.setAttribute("aria-label", "Filter by category");
  category.add(new Option("All categories", ""));
  for (const [key, group] of groupRows(rows)) {
    const label = categoryLabels.get(key) || key;
    category.add(new Option(label, key));
    const bar = node("progress");
    bar.max = group.total;
    bar.value = group.passed;
    bar.setAttribute("aria-label", label);
    const row = node("div", null, "chartRow");
    row.append(node("span", label), node("span", `${group.passed} / ${group.total}`), bar);
    chart.append(row);
  }
  const filter = node("select");
  filter.setAttribute("aria-label", "Filter by result");
  filter.add(new Option("All results", "all"));
  filter.add(new Option(`Failed (${failed})`, "failed"));
  filter.add(new Option("Passed", "passed"));
  filter.value = failed ? "failed" : "all";
  const controls = node("div", null, "filters");
  controls.append(category, filter);
  const list = node("ol");
  list.className = "caseList";
  list.tabIndex = 0;
  list.setAttribute("aria-label", "Evaluation cases");
  function update() {
    list.replaceChildren();
    list.scrollTop = 0;
    for (const row of rows) {
      if (category.value && row.category !== category.value) continue;
      if (filter.value !== "all" && (filter.value === "passed") !== row.passed) continue;
      const item = node("li");
      const repeat = Number.isInteger(row.repeat) && row.repeat > 1 ? ` · repeat ${row.repeat}` : "";
      const id = row.id + repeat;
      item.append(node("strong", (row.passed ? "Passed" : "Failed") + " · " + id,
        row.passed ? "pass" : "warning"), node("p", row.question));
      if (!row.passed && isText(row.trace?.outcome?.question)) {
        item.append(node("blockquote", "“" + row.trace.outcome.question + "”"));
      }
      if (!row.trace) {
        const count = Number.isInteger(row.decisions) ? ` Recorded decisions: ${row.decisions}.` : "";
        item.append(node("p", `No complete trace.${count}`, "muted"));
      }
      for (const issue of row.failures) item.append(node("p", issue, "warning"));
      if (row.trace) item.append(button("Review steps", () =>
        loadRun({title: id, trace: row.trace, imported, result: row, reportIndex: index})));
      item.append(button("Case JSON", () => inspect(id, row)));
      list.append(item);
    }
    if (!list.childElementCount) list.append(node("li", "No matching cases."));
  }
  category.onchange = filter.onchange = update;
  update();
  cases.append(controls, list);
  split.append(chart, cases);
  body.append(split);
}

function inspect(title, data) {
  byId("dialogTitle").textContent = title;
  byId("raw").textContent = JSON.stringify(data, null, 2);
  byId("inspector").showModal();
}

async function importFile() {
  const input = byId("fileInput");
  const file = input.files[0];
  if (!file) return;
  input.value = "";
  byId("openFile").disabled = true;
  try {
    if (file.size > 16 * 1024 * 1024) throw new Error("Select a JSON file up to 16 MiB.");
    const data = JSON.parse(await file.text());
    if (isTrace(data)) {
      runs.push({title: file.name, trace: data, imported: true});
      loadRun(runs.at(-1));
    } else if (isReport(data)) {
      reports.push({title: file.name, report: data, imported: true});
      loadReport(reports.length - 1);
    } else {
      throw new Error("Unsupported structure. Open a project trace or an evaluation report.");
    }
  } catch (error) {
    byId("notice").textContent = error instanceof SyntaxError ? "Invalid JSON. Check the selected file." : error.message;
    byId("notice").hidden = false;
  } finally {
    byId("openFile").disabled = false;
  }
}

byId("showTrace").onclick = () => switchView(true);
byId("showReport").onclick = () => loadReport(reportIndex);
byId("report").onchange = event => loadReport(event.target.selectedIndex);
byId("backReport").onclick = () => {
  if (selected.reportIndex === reportIndex) switchView(false);
  else loadReport(selected.reportIndex);
};
byId("traceJSON").onclick = () => inspect(selected.title, selected.trace);
byId("reportJSON").onclick = () => inspect(reports[reportIndex].title, reports[reportIndex].report);
byId("openFile").onclick = () => byId("fileInput").click();
byId("fileInput").onchange = importFile;
byId("back").onclick = () => go(cursor - 1);
byId("next").onclick = () => go(cursor + 1);
byId("restart").onclick = () => loadRun(selected);
document.addEventListener("keydown", event => {
  if (byId("inspector").open || byId("traceView").hidden ||
      event.altKey || event.metaKey || event.ctrlKey || event.target.matches("input")) return;
  if (event.target.matches("select") && (event.target.id !== "run" || event.key === "Home")) return;
  const controls = { ArrowLeft: "back", ArrowRight: "next", Home: "restart" };
  if (Object.hasOwn(controls, event.key)) {
    event.preventDefault();
    byId(controls[event.key]).click();
  }
});
// Open a specific saved example without changing the default run history.
loadRun(runs[0]);
if (location.hash === "#evaluation") loadReport(0);
if (location.hash === "#clarification") {
  const firstTurn = runs.find(entry => entry.id === "live-question");
  if (firstTurn) loadRun(firstTurn);
}
if (location.hash === "#missing-03") {
  const index = reports.findIndex(entry => entry.id === "live");
  const result = reports[index]?.report.results.find(row => row.id === "missing-03");
  if (result?.trace) {
    loadReport(index);
    loadRun({title: result.id, trace: result.trace, result, reportIndex: index});
  }
}
