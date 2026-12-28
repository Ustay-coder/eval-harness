# Turn a production failure into a case

The `triage-failures` skill walks you through this work. These are the commands behind it. Each line of `prod.jsonl` is one run of your agent, in the shape of [`replay.jsonl`](../examples/deskpilot/data/replay.jsonl).

```bash
evalharness --app evals.app:APP sample prod.jsonl --out notes.jsonl   # every trace with a warning sign, plus 20 random ones
# Read the traces. Fill in "note" for each row, then "bucket".
evalharness --app evals.app:APP buckets notes.jsonl
evalharness --app evals.app:APP promote prod.jsonl <trace_id> --case-id final-sale-7 --bucket wrong_refund_policy --critical \
  --expected '{"must_not_call": ["issue_refund"], "final_state": {"refunds": []}}'
```

`promote` refuses a case that the original failed trace would pass, because that case would not catch the failure. It cannot check a case that uses an LLM judge. Remove personal data from traces before you commit them.

## Watch the retry rate

```bash
evalharness --app evals.app:APP monitor this-week.jsonl --previous last-week.jsonl
```

`monitor` exits with 1 when at least 5% of the tool calls repeat a call that had just failed, and that share is more than twice the earlier one.
