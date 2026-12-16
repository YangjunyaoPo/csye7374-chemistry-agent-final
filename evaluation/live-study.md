# What happened when the model chose the actions?

The model received the question and tool observations. The answer key was used only for grading. Each version used the same 18 fictional CSV records, the same 60 questions in the same order and the same automatic grader. The three baseline runs below refer to the final-project program during development. The older mini project appears only in the separate scripted comparison.

| Version | Passed | Report tasks | Clarifications | Ten-step stops | Decisions | Tool observations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Initial](live-initial.json) | 55/60 | 36/39 | 19/21 | 3 | 286 | 143 |
| [Compact](live-compact.json) | 44/60 | 29/39 | 15/21 | 14 | 235 | 86 |
| [Feedback](live.json) | 58/60 | 39/39 | 19/21 | 2 | 196 | 100 |

Tool observations include errors from a tool. Invalid proposals rejected before dispatch also count as decisions. All 180 attempts have complete traces, including those that exhausted the decision budget. Evaluation uses one run per question per version. A pilot, independent demonstrations and simulated tests are outside those totals.

## Changes and negative results

- **Initial** used the original final-project prompt. In `paraphrase-09` the request named B as the reference. The model reversed the operands and reported −13.5 instead of +13.5 percentage points.
- **Compact** made the reference rule explicit and guarded unknown short IDs. It passed all ten numerical tasks in two decisions each. It also failed all ten causal tasks. In `causal-01`, it obtained the comparison, note and records but tried to include extra fields in its report arguments. The dispatcher rejected them and gave a generic citation error. The model kept retrying until the turn ended.
- **Feedback** added exact terminal action examples and specific retry guidance based on observed tool steps. All ten causal tasks passed the structural checks. The model encountered retry guidance in 18 cases and passed 16 of them. Some changes affected the prompt and the feedback together, so an individual change cannot be given sole credit.

Relative to Initial, Feedback gained `numeric-10`, `units-10`, `paraphrase-09`, `invalid-01` and `causal-05`. It lost `missing-03` and `invalid-04`. In the first loss it saw C's missing unit, proposed a result anyway and never asked for the unit. In the second it tried to treat M2 as two independent measurements. Both ended at the ten-decision limit. None of the 21 blocked Feedback cases produced a validated numerical difference.

## What the automatic score misses

The original scores are preserved. Inspection of the recorded words and evidence found these discrepancies.

- Initial `units-10` cited the M4 record showing mL for mass. The question was appropriate. The grader required a different form of evidence. Initial `invalid-07` and `invalid-08` asked for units that were already available, although the records measured different quantities. The wording checks accepted both. On the additional criterion of asking for information that resolves the blocker, 18 of 21 Initial attempts met it.
- Compact `invalid-07` and `invalid-08` requested records measuring the same quantity. The keyword list missed this paraphrase. These cases still count as failures in the automatic totals.
- Feedback `causal-07` used causal language in a model purpose string. Two others (`causal-02` and `causal-06`) implied probabilities without supporting data. `causal-03` mislabeled a yield difference as a residue difference. The comparison and citations passed. Raw proposals remain in the saved evidence with an explicit warning in the viewer. Default terminal output uses validated observations for reports. A specific request for clarification is still model-written and can be unhelpful.

These are development questions reused while refining the agent. The results cannot estimate performance on unfamiliar notebooks. Future evaluation should freeze new questions, repeat the runs and independently review every question and scientific interpretation.

## Three extra recorded demonstrations

- [Two turns](../evidence/live-resumed.json) links Compact `missing-01` to a new Feedback turn using the hypothetical reply C=%. The comparison then returned −17 percentage points. The original unit is still blank.
- [Two targets](../evidence/live-multiple.json) returned −13.5 points for B minus A and +10.75 for K minus A.
- [Notebook audit](../evidence/live-audit.json) retrieved all six issues, then asked for C's unit instead of closing with an audit report. This was a partial result. Direct `--audit` prints the complete list without a model.

## Reproduce and inspect

Use Python 3.10+ in the repository root. These commands run offline.

```sh
python -B compare_live.py
python -B verify_evaluation.py evaluation/live.json --full
python -B evaluate_guards.py
python -B chemistry_agent.py --replay evidence/live-resumed.json --data examples/lab.csv
python -B -m unittest discover -s tests
```

Replay verifies tool outputs, outcomes, inputs, answer keys, per-case checks and totals. The [wrong-pair experiment](guards.json) supplies A/B in the wrong order or in place of the requested pair, once per question. Initial accepted three wrong reports. The revised checks stopped every one of those specific errors. This scripted test measures a narrow input guard.

**Optional fresh runs.** The recorded setup used Python 3.14.3 and LM Studio with Qwen3-14B Q4_K_M, an 8,192-token context, one parallel slot, temperature 0, a 1,000-token response cap and the Qwen no-thinking directive. A saved model identifier alone cannot verify a model file. Set up the same model and a loopback chat-completions endpoint first. For the recorded local alias in PowerShell use the following commands, with an unused report path each time.

```powershell
$env:CHEM_BASE_URL = "http://127.0.0.1:1234/v1"
$env:CHEM_MODEL = "qwen3-14b-csye7374"
python -B evaluate.py --live --policy initial --all --output runs/initial.json
python -B evaluate.py --live --policy compact --all --output runs/compact.json
python -B evaluate.py --live --policy feedback --all --output runs/feedback.json
python -B compare_live.py --initial runs/initial.json --compact runs/compact.json --feedback runs/feedback.json
```

Each evaluation exits with status 1 if any case misses the key. Retain that report and continue with the next version. The original Initial file predates the policy field. The Compact recording called its then-default policy `current`. The verifier maps those names to their original versions. Fresh reports use explicit policy names. The model can choose different paths on later runs.
