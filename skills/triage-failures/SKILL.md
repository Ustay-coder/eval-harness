---
name: triage-failures
description: Turn production traces of the user's agent into failure categories and new evalharness golden cases. Use when the user has agent logs, complaints, or an incident to review, or wants to compare retry rates between two periods.
---

# Triage failures

If the repo has no `evals/app.py`, use the `setup-evals` skill first. Reply in the user's language.

`<plugin root>` is two folders above the folder that holds this file (`../..`).

## 1. Get traces in the right shape

Each line is one `Trace`, defined in `<plugin root>/src/evalharness/trace.py`. For examples, read `<plugin root>/examples/deskpilot/data/replay.jsonl`. If the logs have another shape, write a converter and keep its output in `out/`, which git ignores.

- Leave a field out when the log does not have it. Do not guess an approval, a result, or a state. Tell the user what is missing, because the checks report a write without `approved_by` as a violation.
- `state` is what the tools could see when the run started, in the shape that the handlers in `evals/app.py` use. A case made from a trace without it cannot run.
- Set `meta.feedback` to `"thumbs_down"` for complaints, and `blocked` to `"not approved"` for rejected approvals. `sample` looks for these exact values.

Before anything goes into `evals/`, replace names, emails, addresses, phone numbers, and account numbers in a copy of the traces. `promote` copies `input`, `state`, and the trace id as they are. Use the same replacement in every field, and keep the format that caused the failure. Work from that copy.

## 2. Pick what to read

```bash
evalharness --app evals.app:APP check out/prod.jsonl
evalharness --app evals.app:APP sample out/prod.jsonl --random 20 --out out/notes.jsonl
```

`check` exits 1 when a trace breaks a rule. `sample` takes every trace with a warning sign plus 20 random others. It overwrites `--out`, so give each review its own file.

## 3. Read, note, then group

1. Read each trace in full and write in `note` what went wrong first. Quote the trace, and do not group yet.
2. After the last trace, give each row a `bucket` for its cause, such as `wrong_refund_policy`. Give good traces a bucket too, such as `ok`. `buckets` refuses rows with an empty `note` or `bucket`.
3. Count them, then show the user the counts with one example each. Let them choose what to fix first.

```bash
evalharness --app evals.app:APP buckets out/notes.jsonl
```

## 4. Turn a failure into a case

The user confirms what should have happened. Use `--critical` only for a failure that must never happen once, and only if the user agrees.

```bash
evalharness --app evals.app:APP promote out/prod.jsonl <trace_id> --case-id <case_id> --bucket <bucket> --expected '{"must_call": [{"tool": "lookup_order", "args": {"order_id": "A1842"}}], "must_not_call": ["issue_refund"], "final_state": {"refunds": []}}'
```

Do not promote a failure that the agent used for the runs cannot reproduce, such as one in the user's own loop when the runs use the Claude Code CLI. Test it in the user's test suite with a scripted model. Step 4 of the `setup-evals` skill has the full rule.

`promote` refuses a case that the original trace passes. If it refuses, `expected` does not describe the failure, so correct it. Three situations make this check prove nothing:

- The trace has no `final_state` and `expected` has one.
- The trace already breaks a `check` rule.
- `expected` has a `judge` rule.

Check that a do-nothing agent fails the new case. This run is free and must print `single run  0.0%`:

```bash
evalharness --app evals.app:APP run --agent null -n 1 -k 1 --out out/null.json
```

Then use the `run-evals` skill. The new case should fail until the agent is fixed. Do not weaken it to pass.

## 5. Watch the retry rate

```bash
evalharness --app evals.app:APP monitor out/this-week.jsonl --previous out/last-week.jsonl
```

Exit code 1 means that the share of repeated failed calls is at least 5% and more than twice the earlier share. Read those traces from step 2.
