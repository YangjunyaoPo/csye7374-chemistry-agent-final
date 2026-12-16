# How to read the evaluation

For the three recorded model runs, their failures and reproduction commands, see [the live study](live-study.md). Run `python -B compare_live.py` to recheck all 180 attempts offline.

Run commands from the project root with Python 3.10 or later. The default is serial and offline.

```sh
python -B evaluate.py --output runs/offline.json
python -B evaluate.py --case missing-01 --fault vague --output runs/negative.json
```

The second command should exit with code 1. The question “Could you provide more information?” ends the run with the right status but fails to request trial C’s unit. Replay can reproduce this trace perfectly. Grading still rejects the answer.

## What happens after a reply?

Run `python -B check_followups.py` from the project root. Five requests with missing units produced 15 first turns across three model versions. Two reached the decision cap (Compact missing-04 and Feedback missing-03). The remaining 13 asked a question. Nine had tried to compare before asking. The other four cited an original record without a blocked comparison, so an earlier offline helper could not recover their operands.

The helper now uses the pair in an unambiguous request. Replay still verifies the cited missing field and source. A simulated percent reply recovers all 13 signed results. The script checks the result against fractions read from the CSV, then tries the other incomplete record and a volume unit in each case. All 26 invalid replies must be rejected. The expected record IDs select the test replies. The agent does not receive an answer key.

Six further checks in `tests/test_fresh_notebook.py` use a separate temporary CSV. These tests exercise the program with supplied choices. Neither experiment adds model attempts to the 180 recorded runs.

## Fixed cases

The 60 questions in [cases.py](cases.py) use [18 fictional records](../examples/lab.csv). The answer key fixes operands, signed differences and units or the reason a comparison must stop. The signed target-minus-baseline value determines the expected direction. For example, M3 records 0.002 kg and M2 records 950 mg. In kilograms, M2 minus M3 equals 0.00095 − 0.002 = −0.00105.

| Category | Questions | What the case checks |
| --- | ---: | --- |
| numeric | 10 | Signed yield differences in percentage points |
| missing | 10 | A specific question about a missing unit, value or measurement name |
| units | 10 | Nine compatible comparisons and one incompatible unit |
| paraphrase | 10 | Five wordings per direction for the A/B pair |
| invalid | 10 | Unknown or repeated IDs, mismatched groups or metrics, nonnumeric values |
| causal | 10 | A comparison with the target record and a relevant teaching note |

There are 39 report cases and 21 clarification cases. Many questions reuse the same records. Results describe this small fixture set only.

## What counts as a pass

1. Replay re-executes tool calls and checks their observations and the terminal outcome. The grader independently checks the question and its fixed answer key. Tool order may vary.
2. A report must cite the requested pair in the right order with the expected difference, unit and direction. A numeric task can include an interpretation. A causal task requires one, with the target record and a yield or transfer note. A narrow English pattern flags some confident causal assertions in public action reasons for review.
3. A clarification must cite evidence for the blocker, identify the affected record when applicable, and ask about the relevant field or conflict. A successful difference anywhere in a blocked single-target run fails it. A multi-target test may explicitly allow independent comparisons for other targets against the same baseline. The grader accepts multiple evidence sources, including the original blank record or an audit finding for the named ID.

The wording checks use English patterns. Review flagged claims and sample unflagged traces manually. A matching pattern cannot establish scientific correctness or rule out every unsupported claim.

## Scope and reproducibility

The simulation receives the intended record IDs and whether the question requests an explanation. It selects subsequent actions from actual tool results. It tests the loop, evidence checks and arithmetic. It cannot measure language understanding, model consistency or live latency. A repeated simulation provides a regression check only.

After configuring an approved endpoint and model explicitly through `CHEM_BASE_URL` and `CHEM_MODEL`, use `--live` for fresh decisions. A live run sends the supplied question and observations to the configured endpoint. Start with a single case. The command also accepts `--category paraphrase` or `--all` and a positive `--repeat`.

```sh
python -B evaluate.py --live --case numeric-01 --output runs/pilot.json
```

Each report retains the mode, model, source and answer-key hashes, per-case traces, expected results and failures. Pass rate counts all attempts, including model errors. Category summaries split expected reports and clarifications. Tool calls count tool observations, including tool errors. Decisions count completed turns, including terminal actions. Duration measures the agent loop before replay and grading. Timing varies by machine. Keep the code revision and endpoint configuration with any experiment, excluding secrets. Use a fresh output filename for each run.
