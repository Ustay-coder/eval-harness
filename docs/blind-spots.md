# Find what your cases miss

A gate that passes says nothing about mistakes that no case checks. `evalharness blindspots` takes saved runs that passed, breaks them on purpose, and grades them again. A break that still passes is a mistake that your agent could ship unseen.

```bash
evalharness --app examples.deskpilot.app:APP run --agent sim-fixed --traces out/traces.jsonl
evalharness --app examples.deskpilot.app:APP blindspots out/traces.jsonl
```

It edits the saved runs, not your agent, so it makes no agent calls. The edited tool calls run again on a copy of the case's state. With `--judge`, it calls that judge up to once per rubric for each broken run that the code checks miss.

## The breaks

| Name | The broken agent | How to close the gap |
|---|---|---|
| `other-reply` | does the right thing, but sends the reply of another case | a judge rubric that compares the reply with the tool results |
| `extra-write` | also makes a write that nobody asked for | `final_state` for what must stay the same, or `must_not_call` |
| `changed-write` | writes another number or option | exact `args` in `must_call`, or `final_state` |
| `skipped-write` | says that it is done, but never makes the write | `must_call`, or `final_state` |
| `skipped-read` | gives the same answer without looking anything up | `must_call` |

## Read the result

It exits with 0 when every break was caught, 1 when there is a gap, and 2 when it had nothing to break. It does not change the gate.

- `GAP`: the named cases passed although the run was broken. Read them before you change a case. Now and then a break is harmless, such as another case's reply that is also right here.
- `SKIP`: this break or case was not tested. A case needs a passing trace whose tool calls give the same result when they run again.
- `seen only by a judge that may not gate`: the judge noticed, but the gate would still pass. [Calibrate it](gate.md#design-choices) first.

The list of breaks is short. No gap means that these five mistakes are caught, not that every mistake is.
