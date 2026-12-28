---
name: calibrate-judge
description: Add an LLM judge to an evalharness setup and check it against human labels, so that it may block a release. Use when code cannot check a rule about the agent's reply, or when a gate warns that a rubric "does not gate".
---

# Calibrate a judge

If the repo has no `evals/app.py`, use the `setup-evals` skill first. Reply in the user's language.

`<plugin root>` is two folders above the folder that holds this file (`../..`).

Use a judge only for what code cannot check. If `must_call`, `must_not_call`, or `final_state` can express the rule, use those.

## 1. Write the rubric and the judge

- Write one `Rubric` for each rule in `evals/app.py`. `fail_if` is a yes-or-no question where yes means fail. Follow `<plugin root>/examples/deskpilot/app.py`, and take the fail and pass examples from real replies.
- Add the judge to `judges`. `ClaudeJudge` in `<plugin root>/examples/deskpilot/claude.py` is an example that runs on the Claude Code login. The `id` must change when anything the model receives changes, except the rubric and the run: the model, the prompt, the order of the examples, the output schema, or the effort. Raise an error when the model gives no verdict.
- Show the judge one reply at a time. Do not ask it which of two replies is better, because swapping their order can change its choice.

## 2. Prepare replies for a person to label

Write rows to `out/to-label.jsonl`, in the shape of `<plugin root>/examples/deskpilot/data/labels.jsonl`. Set `label` and `labeled_by` to `""`.

- Take replies from `out/traces.jsonl` or production traces. Remove personal data first, because the finished file is committed.
- Each rubric needs at least 30 labels, with at least 10 `pass` and 10 `fail`. Prepare about 50 rows, because you do not know the split yet. If too few fail, look for more real failures.
- Do not reuse the replies quoted in the rubric.

**A person fills in the labels. You do not.** Do not suggest a label, sort the rows by your guess, or show the judge's answer. The person can edit the file, or you can show them each input, tool result, and reply in the chat and record exactly what they answer. `label` is `pass` or `fail`, and `labeled_by` is who decided.

When every row has a label, move the rows to `evals/data/labels.jsonl`. One empty label stops the command.

## 3. Calibrate

Each label costs one judge call. Tell the user the number of labels, and get their go-ahead before the first real-model run.

```bash
evalharness --app evals.app:APP calibrate --judge <judge>
```

Exit code 0 means that every rubric in the App may gate. A rubric needs 90% agreement on the replies the person failed, and 90% on those they passed. Exit code 1 means that at least one rubric is `advisory`: its verdicts are shown but never block. Exit code 2 is an error.

If a rubric is `advisory`, show the user the listed disagreements.

- The judge misread the rule: make the question or the examples clearer, then calibrate again. Add newly labeled replies, because a rubric tuned on the same labels looks better than it is.
- The label was a mistake: only the person changes it. Never change a label to match the judge.

## 4. Use it in the gate

1. Add the rubric's name to `expected.judge` in the cases it applies to. Keep a `must_call` or `final_state` in each.
2. Run with `--judge <judge>`, as in the `run-evals` skill.
3. The gate is now undecided, because the baseline used another judge setup. Show the user the new report, and run `accept` only if they agree.
4. Commit `labels.jsonl`, `calibration.json`, and `baseline.json` in `evals/data/`, and add `--judge <judge>` to the CI job.

A change to the rubric text or to the judge's `id` cancels the calibration. Repeat step 3 after each one.
