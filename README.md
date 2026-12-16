# Chemistry Experiment Results Assistant

CSYE 7374 · Junyao Yang · Final project

A student asks how much trial C's isolated yield changed from A. A says 78.0%. C says 61.0, with an empty unit. The agent checks C's record and asks which unit the student recorded. If the student confirms percent, a new turn can report **61.0 − 78.0 = −17.0 percentage points**. The source stays unchanged. This example uses fictional records and a hypothetical confirmation.

**Recorded model results.** Qwen3-14B completed three 60-question evaluations. The automatic grader awarded 55, 44 and 58 passes to the Initial, Compact and Feedback versions respectively. The Feedback version is the default. Two questions reached the decision limit. Read the [results and limitations](evaluation/live-study.md) before interpreting the scores.

## Run locally without a model

```sh
git clone https://github.com/YangjunyaoPo/csye7374-chemistry-agent-final.git
cd csye7374-chemistry-agent-final
```

Use Python 3.10 or later in the repository root. The offline commands use only the standard library and local files. Start with the [four-page report](deliverables/final-report.pdf) and the [evaluation results](evaluation/live-study.md).

For a short demonstration, open `viewer/index.html` in a local browser, choose **Evaluation**, then **Trial C · Compact to Feedback**. Advance to the question and select **Continue with the recorded reply**. The viewer presents saved decisions. Recompute the result in a terminal with the first command below.

```sh
python -B chemistry_agent.py --replay evidence/live-resumed.json --data examples/lab.csv
python -B verify_evaluation.py evaluation/live.json --full
python -B check_followups.py
```

## Additional offline checks

```sh
python -B chemistry_agent.py --replay evidence/missing-unit.json
python -B chemistry_agent.py --resume evidence/missing-unit.json --unit "C=%" --simulate --save-trace runs/confirmed.json
python -B chemistry_agent.py --replay runs/confirmed.json
python -B chemistry_agent.py --audit
python -B -m unittest discover -s tests
python -B evaluate.py
python -B compare_live.py
python -B evaluate_guards.py
```

Use a new filename for each saved trace. The bundled [follow-up](evidence/resumed.json) is ready for replay. For a trace based on the CSV, include `--data examples/lab.csv` when replaying or resuming it.

**Visual walkthrough.** Open [viewer/index.html](viewer/index.html) after extraction. Choose Evaluation to switch among all three model runs. Select Trial C to see the original Compact question and a recorded Feedback continuation. The initial Run history screen also offers a separate simulation based on the mini-project JSON. Use Python to recompute the evidence. Imported JSON is unverified. Rebuild the viewer with `python -B viewer/build_samples.py` after changing the samples.

## What changed since the mini project

- [18 CSV records](examples/lab.csv) supplement the [three original JSON records](examples/experiments.json). The audit flags six issues. C and D lack units, E lacks a value, F has a nonnumeric value, G lacks a measurement name, and M4 uses mL for mass.
- A comparison can convert mg, g and kg or mL and L into the baseline unit. Percent and % share a scale. For example, M2 minus M1 is 950 mg − 1.20 g = −0.25 g. The observation retains both original inputs.
- The model can compare multiple named targets against one baseline. A missing unit can lead to a linked follow-up. Replay verifies the previous run, the source fingerprint and the supplied unit before accepting evidence from a new turn.
- A [fixed evaluation](evaluation/README.md) checks whether a run answers the requested question as well as whether each tool result can be reproduced.

## How the agent chooses the next step

1. The model sees the question, action descriptions, and any confirmed units. It emits one JSON object with an action, arguments and a short public purpose.
2. [The loop](agent_loop.py) validates this request. The model may list records, read a record, audit the log, compare two results or retrieve a teaching note. Python executes the selected tool, checks explicit comparison directions where recognized and returns the observation or error.
3. The model can retry, seek evidence, ask a question or report. The loop validates cited steps before it accepts a report. For recognized questions about why a yield changed, it requires the comparison, the target record and a relevant teaching note. Values in the report come from tool observations.
4. Each turn has a ten-decision limit. A valid clarification ends the turn. A user can supply a supported missing unit and resume up to three times. The new turn cites its own observations. Original data and prior traces remain available for verification.

**Recorded example.** For [B minus A](evidence/number-only.json) the model compared then reported. For [an explanation](evidence/comparison.json) it also read B and retrieved the transfer note. The difference is 64.5 − 78.0 = −13.5 percentage points. The visible residue in B suggests a possible loss. It does not establish what the residue was or what caused the difference. The three mini-project recordings used Qwen3-14B Q4_K_M. [Teaching notes](teaching_notes.py) cite [OpenStax Chemistry 2e, section 4.4](https://openstax.org/books/chemistry-2e/pages/4-4-reaction-yields).

## Evidence and limits

| Check | Observed result | What the check establishes |
| --- | --- | --- |
| [Paired simulation](evaluation/paired.json) | Mini 51/60 · Final 60/60 | Five mass conversions, two volume conversions and two percent aliases explain all nine additional passes. |
| [CSV simulation](evaluation/offline.json) | 39 reports and 21 requests for clarification matched | Given the intended operands and explanation flag, the loop and tools handle the fixed cases. |
| [Recorded questions with simulated replies](check_followups.py) | 13/13 correct continuations, 26/26 invalid replies rejected | Of 15 original attempts, two stopped before asking. Python recovers the pair from explicit requests even when the first turn cited only a record. |
| [Additional notebook](tests/test_fresh_notebook.py) | Three correct results, three refusals | Scripted checks exercise yield, mass, volume, incorrect replies and a changed source on six additional fictional rows. |
| [Deliberately vague question](evaluation/vague.json) | 0/1 as expected | Replay accepts the recorded steps, but the grader rejects a question that fails to identify C and its missing unit. |

The paired test gives both versions identical JSON derived from the CSV. The [three frozen source modules](evaluation/mini-79ea07a/) come from the [mini-project snapshot](https://github.com/YangjunyaoPo/csye7374-chemistry-experiment-results/commit/79ea07a504568af94c822d35ed7f4c1222637b34). The script checks each module against its stored SHA-256 digest before loading it. Both a normal clone and the GitHub ZIP contain these files.

```sh
python -B compare_versions.py
python -B evaluate.py --case missing-01 --fault vague
```

The final command intentionally exits with status 1. [Independent checks](tests/test_answer_key.py) read the raw CSV and use rational arithmetic to check the fixed answers and inspect the blockers. The simulation receives the intended pair and task type. The separate recorded evaluations give the model the original question without those hints. Repeated testing on new questions remains open. Replay checks consistency with local files and cannot authenticate who created a recording.

Input is limited to 100 records and 256 KiB. CSV uses UTF-8, the seven headers in the example and one line per record. The comparison requires the same group and metric. Matching unknown literal units can pass through unchanged. Only listed units are converted. Numeric differences give no statistical or causal guarantee. English wording checks cover common requests and may miss other phrasings. Inspect the selected operands, evidence and any claim of causality.

## Optional live decisions

The following commands send the question and selected observations to a model. Run them only with an approved endpoint and suitable data. The default local setup uses a running LM Studio server at `http://127.0.0.1:1234/v1` with model ID `qwen/qwen3-14b`. For a different chat-completions service, set `CHEM_BASE_URL`, `CHEM_MODEL` and, if required, `CHEM_API_KEY` in the process environment. Use HTTPS remotely. Keep keys outside the repository.

```sh
python chemistry_agent.py --demo comparison
python chemistry_agent.py --demo multiple
python chemistry_agent.py --ask "Calculate M2 minus M1." --data examples/lab.csv
python chemistry_agent.py --resume evidence/missing-unit.json --unit "C=%" --live
```

For a single live evaluation, explicitly set the endpoint and model variables, then run `python evaluate.py --live --case numeric-01 --output runs/pilot.json`. Start with one case. Review tool choices, exact answers and failed attempts before scheduling repeats. The [evaluation guide](evaluation/README.md) explains scoring.
