# How the gate decides

`evalharness gate` compares a report with the accepted baseline. It exits with 0 for a pass, 1 for a failure, and 2 when it could not decide. Do not treat 2 as a pass. API errors, an exhausted token budget, and a missing baseline all exit with 2.

## When the gate fails

With the default limits, the gate fails when one of these is true:

- A case marked `critical` fails even once.
- pass^5, the chance that all 5 runs of a case succeed, averages below 80%.
- pass^5 falls by more than 5 points, and chance would explain the fall less than 5% of the time.
- One case's success rate falls by 40 points or more.
- A case in the baseline was not run.

`WARN` lines name what the gate did not check, and they do not change the exit code. One of them lists every case that passed fewer runs than in the baseline, such as `id-space (5/5 to 4/5)`, because a small fall does not fail the gate. One lost run can be chance. The same case on the list again and again is worth a look.

To make the gate block merges in your own repository, mark its job as a required check in the branch protection settings.

## Design choices

- **pass^k is measured per case.** Raising the average success rate to the power k is wrong when some cases are harder than others. For the example's `sim-legacy` agent, that shortcut gives 15.8% and the measured value is 50.0%.
- **A judge must earn the right to block.** It needs at least 30 human labels, with 10 or more passes and 10 or more fails, and must agree with at least 90% of each. Until then its verdicts are only shown. A change to the model, the prompt, or the rubric cancels the calibration.
- **Refusals count as refusals.** The Claude example never falls back to another model, so each score belongs to one model.

## What a pass does not prove

A pass means that the gate saw no fall that it can see. When it compares with a baseline and passes, a `NOTE` line says how large a fall it can see:

```text
NOTE  a fall of about 8 points in the success rate of every non-critical case would fail this gate 80% of the time; a smaller fall can pass
```

The number comes from a simulation of 400 gates per step, with your cases, your `-n`, and your limits. It takes the success rates in the baseline as the true ones, and lowers every non-critical case by the same number of points. A fall in only a few cases must be larger to be caught. If the baseline itself is noisy, the line also says how often the gate would fail with no fall at all. More cases, or more trials (`-n`) for both the run and the baseline, catch smaller falls.

## How often the gate is wrong

These results come from a simulation of 1,000 gates per row, with the example's 24 cases, 7 of them critical. From the root of this repository, run `.venv/bin/python -m scripts.gate_error_rates` to reproduce them.

| Success rate of one run | Blocked, 5 runs per case | Blocked, 10 runs per case |
|---|---|---|
| 99%, unchanged | 33% | 51% |
| 98%, unchanged | 55% | 75% |
| Falls from 99% to 90% in all cases | 100% | 100% |
| Falls from 99% to 70% in 5 cases | 98% | 99% |

Almost all blocks of an unchanged agent come from `critical` cases, and more runs make them more likely. Mark a case `critical` only if the failure must never happen once.
