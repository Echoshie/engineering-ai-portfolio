# 01 - Predictive maintenance (AI4I 2020)

Binary classification of `Machine failure` on the UCI AI4I 2020 dataset.

**The dataset is synthetic.** The scores below do not show that any of these models
would work on a real machine.

![A test row goes through the prediction tool to a checked maintenance report](docs/demo.svg)

## Data

- [AI4I 2020 Predictive Maintenance Dataset](https://doi.org/10.24432/C5HS5C), UCI Machine
  Learning Repository, licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- 10,000 rows, 14 columns, 339 failures (3.39 %). Not committed to this repo.

## Run (Windows, Python 3.13)

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python download_data.py
.venv\Scripts\python train.py
.venv\Scripts\python -m pytest
```

Dataset tests are skipped until the data has been downloaded. `train.py` also saves the
selected model to `models/model.joblib` (not committed).

## Method

- Inputs: `Type`, air and process temperature, rotational speed, torque, tool wear.
- Excluded: `UDI`, `Product ID`, and the failure-mode flags `TWF`, `HDF`, `PWF`, `OSF`,
  `RNF` (they describe the failure itself, so using them leaks the target).
- Engineered features: `temp_diff` = process - air temperature, `power` = torque x angular
  speed (W), `wear_torque` = tool wear x torque.
- Stratified 80/20 holdout (8000 train with 271 failures, 2000 test with 68), seed 42.
- Stratified 5-fold CV on the training set. Preprocessing is fitted inside the pipelines.
- Model selection: mean CV PR-AUC. Decision threshold: maximises F1 on the out-of-fold
  training predictions (the dummy stays at 0.5). The holdout is used for neither.
- No hyperparameter search. Logistic regression uses balanced class weights.

## Results

| Model | Features | CV PR-AUC (mean ± std) | Test PR-AUC | Threshold | Precision | Recall | F1 | MCC | TN / FP / FN / TP |
|---|---|---|---|---|---|---|---|---|---|
| Dummy | raw | 0.034 ± 0.000 | 0.034 | 0.500 | 0.000 | 0.000 | 0.000 | 0.000 | 1932 / 0 / 68 / 0 |
| Logistic regression | raw | 0.441 ± 0.030 | 0.382 | 0.879 | 0.379 | 0.368 | 0.373 | 0.351 | 1891 / 41 / 43 / 25 |
| Random forest | raw | 0.773 ± 0.023 | 0.792 | 0.290 | 0.732 | 0.765 | 0.748 | 0.739 | 1913 / 19 / 16 / 52 |
| HistGradientBoosting | raw | 0.804 ± 0.037 | 0.848 | 0.271 | 0.823 | 0.750 | 0.785 | 0.778 | 1921 / 11 / 17 / 51 |
| Dummy | engineered | 0.034 ± 0.000 | 0.034 | 0.500 | 0.000 | 0.000 | 0.000 | 0.000 | 1932 / 0 / 68 / 0 |
| Logistic regression | engineered | 0.459 ± 0.042 | 0.430 | 0.922 | 0.532 | 0.368 | 0.435 | 0.426 | 1910 / 22 / 43 / 25 |
| **Random forest** | **engineered** | **0.900 ± 0.021** | **0.895** | **0.467** | **0.965** | **0.809** | **0.880** | **0.880** | **1930 / 2 / 13 / 55** |
| HistGradientBoosting | engineered | 0.885 ± 0.025 | 0.904 | 0.347 | 0.949 | 0.824 | 0.882 | 0.880 | 1929 / 3 / 12 / 56 |

Selected by CV: random forest with engineered features. HistGradientBoosting scores slightly
higher on the holdout, but choosing it for that reason would be selecting on test data. With
only 68 test failures, differences this small are not meaningful.

## Predict

Run `train.py` first. Use a dataset row or explicit values (K, K, rpm, Nm, min):

```powershell
.venv\Scripts\python predict.py --udi 70
.venv\Scripts\python predict.py --type L --air 298.9 --process 309.0 --speed 1410 --torque 65.7 --wear 191
```

Output is JSON on stdout. Invalid input gives an error on stderr and exit code 2. The true
label and failure flags are never printed. Trimmed output of the first command:

```json
{
  "source": {"kind": "dataset", "udi": 70, "split": "train"},
  "risk_score": 0.996667,
  "threshold": 0.466667,
  "alarm": true,
  "diagnosis": [
    {
      "check": "overstrain",
      "rule": "fails if wear_torque > 11000 min*Nm for type L",
      "status": "violated",
      "relative_margin": -0.140791,
      "measurements": [
        {"quantity": "wear_torque", "value": 12548.7, "unit": "min*Nm", "limit": 11000.0,
         "limit_type": "max", "margin": -1548.7, "relative_margin": -0.140791, "past_limit": true}
      ]
    }
  ],
  "agreement": {"model_alarm": true, "violated_rules": ["power", "overstrain"], "agree": true}
}
```

The saved model is fitted on the training split only, so the holdout metrics describe it.
Scores of `train` rows are optimistic because the model has seen them.

The checks in `diagnose.py` use no ML. The rules come from the
[UCI dataset page](https://doi.org/10.24432/C5HS5C):

| Check | Flag | Rule | Rows matching the flag |
|---|---|---|---|
| `heat_dissipation` | HDF | temp_diff < 8.6 K and speed < 1380 rpm | 115 of 115 |
| `power` | PWF | power < 3500 W or > 9000 W | 95 of 95 |
| `overstrain` | OSF | wear_torque > 11000 (L), 12000 (M), 13000 (H) min*Nm | 98 of 98 |

A test confirms that these rules equal the flags in all 10,000 rows, with no false matches.

- `near` means within 5 % of a limit. This is our choice, not part of the dataset.
- `tool_wear` is only a warning from 200 min: tool failure happens at a random time,
  nominally 200-240 min (the labelled rows span 198-253 min).
- Random failures (RNF) cannot be diagnosed, so there is no check for them.

## Report agent

`report.py` writes a short Markdown maintenance report for one machine state. It takes the
same inputs as `predict.py`, runs the prediction, and sends the JSON to headless
[Claude Code](https://claude.com/claude-code) (`claude -p`), which only writes the text.
It needs the `claude` CLI, logged in, and each run uses your plan quota. If `ANTHROPIC_API_KEY`
is set, Claude Code uses that key instead and the run is billed to the API.

```powershell
.venv\Scripts\python report.py --udi 4852
.venv\Scripts\python report.py --udi 9175 --model sonnet --out report.md
```

Example output: [docs/example_report.md](docs/example_report.md). The system prompt is in
[prompts/report_system.md](prompts/report_system.md).

The call has no tools, one turn, a 120 s timeout, and runs in an empty directory in safe
mode, so it loads no CLAUDE.md, user settings, user hooks or MCP servers. Settings and hooks
managed by an organization still apply.

Guardrail, checked in code before anything is printed:

- The four sections (Summary, Likely cause, Recommended actions, Uncertainty) exist, in
  order and not empty.
- Every number written in digits is a JSON value (or its absolute value), rounded to the
  written digits with at most 1 % error. Only `relative_margin` may appear as a percentage.

If a check fails, it retries once, then exits non-zero and prints what failed.

Limits: a number check cannot verify wording or reasoning. A grounded number can be attached
to the wrong quantity or unit, a small integer can match an unrelated value, numbers written
as words are not checked, and a wrong cause or a bad recommendation passes. Read the report
against the JSON before acting on it.

## Label quirks

| Flag | TWF | HDF | PWF | OSF | RNF |
|---|---|---|---|---|---|
| Rows | 46 | 115 | 95 | 98 | 19 |

- 9 rows have `Machine failure` = 1 but no failure-mode flag.
- 18 rows have `RNF` = 1 but `Machine failure` = 0, so most "random failures" are not
  counted in the target.

The target is used as published; no rows are relabelled or dropped.

## Limitations

- The engineered features mirror the rules of the synthetic generator (temperature
  difference for heat dissipation, power for power failure, wear x torque for overstrain).
  Their large gain likely comes from knowing how the data was made and does not imply
  real-world validity.
- The decision threshold is tuned on only 271 training failures, so it is not very stable.
- Random and tool-wear failures are largely stochastic in the generator, which limits
  achievable recall.
- One holdout split and one seed; no probability calibration.

## Report evaluation

`evaluate_reports.py` picks one test row for each of 8 situations and checks what the report
says. It makes real Claude calls:

```powershell
.venv\Scripts\python evaluate_reports.py
```

One run with Sonnet:

| Case | UDI | Calls | Number check | Wording check |
|---|---|---|---|---|
| [Healthy](docs/evaluation/healthy.md) | 2 | 1 | passed | passed |
| [Tool wear warning](docs/evaluation/wear_warning.md) | 77 | 1 | passed | passed |
| [Overstrain](docs/evaluation/overstrain.md) | 243 | 1 | passed | passed |
| [Power](docs/evaluation/power.md) | 381 | 1 | passed | passed |
| [Near a limit](docs/evaluation/near_limit.md) | 406 | 1 | passed | passed |
| [Missed failure](docs/evaluation/missed_failure.md) | 1997 | 1 | passed | passed |
| [Model and rules disagree](docs/evaluation/disagreement.md) | 3795 | 1 | passed | passed |
| [Heat dissipation](docs/evaluation/heat_dissipation.md) | 3807 | 1 | passed | passed |

This is one run per case, so it says nothing about how often a report would fail. The wording
checks look for keywords and do not judge whether the advice is good.
