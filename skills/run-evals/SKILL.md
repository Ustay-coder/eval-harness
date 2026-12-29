---
name: run-evals
description: Run the user's evalharness golden set, gate it against the baseline, and explain the result. Use after a prompt, model, or tool change, before a release, or when an eval gate is red or undecided.
---

# Run evals

If the repo has no `evals/app.py`, use the `setup-evals` skill first. Reply in the user's language.

`<plugin root>` is two folders above the folder that holds this file (`../..`).

## Run

Real-model runs cost money. Before the first one in a session, tell the user the number of agent runs, cases x trials, and get their go-ahead. A judge adds up to one call per rubric for each run.

Use the `-n`, `-k`, and `--judge` that the baseline used. `evals/data/baseline.json` has them as `trials`, `k`, and `judge`. There `judge` is the judge's `id`, and `null` means `--judge none`. Agent and judge names are the keys in `evals/app.py`.

```bash
evalharness --app evals.app:APP run --agent <agent> --judge <judge> -n 5 -k 5 --token-budget 1000000 --traces out/traces.jsonl
```

`run` exits 0 when every run was scored, even if cases failed. Only `gate` decides. If `run` exits 2, fix the cause and run again before you gate, because `out/report.json` may be missing, partial, or left from an older run.

```bash
evalharness --app evals.app:APP gate
```

## Read the exit code

| Code | Meaning | Next step |
|---|---|---|
| 0 | Passed | Report the score and every `WARN` line. |
| 1 | Failed | Explain each `FAIL` line, then fix the agent. |
| 2 | Could not decide. This is not a pass. | Fix what the `UNDECIDED` or `error:` line names, then run again. |

`UNDECIDED` means that some runs were not scored (API errors or the token budget), or that the baseline does not match: different `-n`, `-k`, or judge, or no case in common. `error: no baseline` means that nobody has accepted one yet. Run `gate --no-baseline` to check the absolute limits, and finish step 5 of `setup-evals`.

`WARN` lines say what the gate did not check or did not block:

- `passed fewer runs than in the baseline`: these cases got worse. Name them to the user even when the gate passed, and read their traces. One lost run can be chance, so do not call it a regression without evidence.
- `does not gate`: the judge was off or is not calibrated for that rubric. Use the `calibrate-judge` skill.
- `new or edited since the baseline`: those cases were not compared with earlier results.
- `noise could explain it`: the score fell, but not clearly. More trials can tell, for this run and for the baseline.
- `no baseline`: only the absolute limits were checked.

The `NOTE` line on a pass says how small a fall this gate can catch. Give the user that number with the pass. Say that a smaller fall could have passed unseen. Do not say that nothing got worse.

## Read a failure

1. In `out/report.json`, `cases.<id>.failures` lists the reasons and `errors` lists runs that crashed.
2. In `out/traces.jsonl`, find the runs with id `<case id>#<n>`. Read the tool calls, `blocked`, `error`, and the reply.
3. Say what the agent did, what it should have done, and which prompt, tool description, or code caused it. Quote the trace.
4. Fix the agent. To save runs, first run only the failed cases: copy their rows to `out/failed.jsonl`, and pass `--golden out/failed.jsonl --out out/failed.json`. Do not gate that report.
5. Then run all cases again with the same settings, and gate that. Each full run needs the user's go-ahead if the approved runs do not cover it.

The pass rules are in `<plugin root>/src/evalharness/golden.py` and `<plugin root>/src/evalharness/checks.py`. The gate rules are in `<plugin root>/src/evalharness/gate.py`.

## Keep the gate honest

Never turn a red gate green by editing or deleting a case, dropping `critical`, changing `--min-pass`, `--max-drop`, or `--max-case-drop`, passing `--no-baseline` when a baseline exists, accepting a new baseline, or running again until it passes. If a case itself looks wrong, show the user the case and the trace, and let them decide.

After a first pass, or a pass with better scores or new cases, offer to make the report the new baseline. Run this only when the user says yes, and commit `evals/data/baseline.json`:

```bash
evalharness --app evals.app:APP accept
```
