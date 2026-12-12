# chalk-eval-gate

Fail a pull request when a [Chalk Evaluation](https://docs.chalk.ai) regresses by more than the run-to-run noise.

![demo](demo/demo.gif)

Chalk Evaluations already pin a dataset revision, a task and its scorers, take run metadata such as a git SHA, and keep a baseline run. `chalk-ai/deploy-action` already deploys a pull request to a Chalk branch. This is the missing step between them: run the Release suite against the branch k times, compare it row by row with main, and post a verdict on the PR.

## The decision rule

1. **Row errors are failures.** A run can be `SUCCEEDED` while `output_error` or `<scorer>_error` is set on some rows. Those rows score 0, and any row that errors on the PR but not on main blocks the merge.
2. **Paired, per row.** Both sides scored the same rows of the same pinned revision, so the gate compares per-row means, which has far less variance than comparing two averages.
3. **Noise-aware.** LLM tasks and LLM judges are not deterministic. The gate estimates the noise from main's own repeated runs and blocks only when the drop is larger than that (and a 0.02 floor) and a paired bootstrap puts the 95% interval of the drop above zero.
4. **Budgets.** Optional per-row budgets on any numeric column, for example `--budget "latency_ms:p95<=1200"`.

The PR comment lists the rows that went from pass to fail, so the reviewer can open their traces.

## The gate's own error rates

A gate that cries wolf gets switched off, so the demo measures false blocks as well as catches. These numbers come from **synthetic** runs (`python demo/simulate.py --rates --size`; rows with fixed pass rates, the judge re-sampled every run), not from Chalk data. Full output: [`results/error_rates.txt`](results/error_rates.txt).

With 120 rows:

| runs per side | false blocks on unchanged code | caught: 6 reliable rows broken (5%) | caught: 12 rows broken (10%) |
|---|---:|---:|---:|
| k=3 | 2/200 | 52/200 | 152/200 |
| k=5 | 4/200 | 68/200 | 191/200 |

How many rows a 5% regression needs (k=5, 5% of rows start failing):

| rows | false blocks | caught |
|---:|---:|---:|
| 120 | 4/200 | 68/200 |
| 240 | 3/200 | 151/200 |
| 480 | 7/200 | 198/200 |
| 960 | 0/200 | 200/200 |

The practical lesson: a 120-row Release dataset guards against 10% regressions, not 5% ones; about 480 rows catches a 5% drop almost every time. That is a number a team can act on when sizing its Release dataset.

## Status

| Part | State |
|---|---|
| Decision rule (`eval_gate/decide.py`) | Working, 8 unit tests |
| Reading real runs (`eval_gate/sources.py`) | Runs through the real `chalkcompute` 2.15.3 objects (`EvaluationRun.from_id` → the SDK's own `wait()` loop → `result_dataset` → `DatasetClient.read`) with only the network edge stubbed, including a failed run raising `EvaluationRunFailedError` (2 tests). **Not run against a live Chalk environment** (I don't have an account) |
| GitHub workflow | Example only. The open question: how to point an Evaluation at the function version of a branch deploy |

## Try it

```
pip install -e ".[dev]"
python demo/simulate.py           # four scenarios
python demo/simulate.py --rates   # false-block / catch rates (about a minute)
python demo/simulate.py --size    # rows needed for a 5% drop (several minutes)
pytest -q                         # 10 tests
eval-gate --scorer intent-match --baseline-json demo/fixtures/prompt_edit_base*.json --candidate-json demo/fixtures/prompt_edit_cand*.json --comment gate.md
```

Live, with `pip install ".[chalk]"` and Chalk credentials:

```
eval-gate --scorer intent-match --baseline-run <run ids on main> --candidate-run <run ids for this PR> --comment gate.md
```

## Why I built this

I built the same kind of gate for a different signal: [Furnace](https://github.com/dilipna/Furnace4LLM) blocks vLLM pull requests that regress time to first token. It blocked a prompt-cache regression in 6 of 6 trials, with 0 false blocks in 36 trials.

Dilip Nallamasa · github.com/dilipna
