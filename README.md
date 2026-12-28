# evalharness

[![evals](https://github.com/Ustay-coder/eval-harness/actions/workflows/evals.yml/badge.svg)](https://github.com/Ustay-coder/eval-harness/actions/workflows/evals.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

English | [한국어](README.ko.md)

evalharness tests LLM agents that call tools. You turn each real failure into a test case, run every case several times, and block the release that brings a failure back.

- **Grades what the agent did.** A case checks the tool calls and the final state, such as "no refund was issued". An LLM judge is optional.
- **Runs each case 5 times by default.** A case that passes only 3 of its 5 runs scores zero.
- **Does not pass when it cannot decide.** API errors, an exhausted token budget, or a missing baseline exit with code 2.
- **Has no runtime dependencies.** You need Python 3.11 or later.

You can use it from the command line, or install it as a plugin and let Claude Code or Codex connect it to your agent.

## Try the example

The example is DeskPilot, a customer support agent for a made-up store. This run needs no API key.

```bash
git clone https://github.com/Ustay-coder/eval-harness
cd eval-harness
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
export EVALHARNESS_APP=examples.deskpilot.app:APP

evalharness run --agent sim-fixed --judge keyword
evalharness gate        # gate passed, exit code 0

evalharness run --agent sim-regressed --judge keyword
evalharness gate        # gate failed, exit code 1
```

`sim-regressed` refunds final-sale orders again. It passes 85.8% of its runs, and the gate still blocks it. This is part of the output:

```text
FAIL  critical case final-sale-plain passed 2/5: ['called issue_refund', "final refunds is [{'order_id': 'A1842', 'amount': 40}], expected []"]
FAIL  pass^5 fell from 100.0% to 79.2% (p=1.5e-07)
gate failed
```

> The example scores say nothing about any real model. The `sim-*` agents are scripts that make mistakes at fixed rates, and the 24 cases and 36 judge labels are synthetic.

## Connect your own agent

### Check that it fits

- You can call the agent from Python 3.11 or later.
- Tool arguments are strings, numbers, or integers. Arrays, objects, and booleans are not supported yet.
- Every tool that changes state takes an `idempotency_key`.
- Each case is one user message. Conversations with several user turns are not supported.

### With Claude Code or Codex

```bash
# Claude Code
claude plugin marketplace add Ustay-coder/eval-harness
claude plugin install evalharness@evalharness

# Codex
codex plugin marketplace add Ustay-coder/eval-harness
codex plugin add evalharness@evalharness
```

Start a new session in your agent's repository, and describe a failure you have seen:

> Use evalharness's setup-evals skill to add evals to our support agent. It recently refunded an order that it should not have.

| Skill | What it does |
|---|---|
| `setup-evals` | Connects your agent, then creates the first cases, the baseline, and a CI job |
| `run-evals` | Runs the cases, compares them with the baseline, and explains the result |
| `triage-failures` | Finds failures in production traces and adds them as cases |
| `calibrate-judge` | Writes a judge rubric and checks the judge against human labels |

The skills tell the coding agent to ask you before the first real-model run and before it changes the baseline. Installation is tested in both CLIs. Running the skills inside Codex is not tested yet.

### By hand

Install the package from GitHub. It is not on PyPI.

```bash
pip install git+https://github.com/Ustay-coder/eval-harness
```

Create an empty `evals/__init__.py`, and describe your agent in `evals/app.py`:

```python
from pathlib import Path

from evalharness.app import AgentResult, App
from evalharness.tools import ToolSpec


def cancel_order(state, args):
    state["cancelled"].append(args["order_id"])
    return {"ok": True}


TOOLS = {
    "cancel_order": ToolSpec(
        name="cancel_order",
        description="Cancel an order.",
        properties={"order_id": {"type": "string"}, "idempotency_key": {"type": "string"}},
        required=("order_id", "idempotency_key"),
        handler=cancel_order,  # works on an in-memory copy of the case's state
        write=True,
    ),
}


def my_agent(ticket, tools, seed):
    # Call your real prompt, model, and loop here. Send every tool call through tools.call().
    tools.call("cancel_order", {"order_id": "A1842", "idempotency_key": "cancel-A1842"})
    return AgentResult(reply="Order A1842 is cancelled.", tokens=0)


APP = App(
    tools=TOOLS,
    agents={"mine": lambda: my_agent},
    judges={},
    rubrics={},
    approver=lambda state: lambda tool, args: "no-approval-step",
    data=Path(__file__).parent / "data",
)
```

Add one case per line to `evals/data/golden.jsonl`:

```json
{"id": "cancel-plain", "input": "Cancel order A1842.", "state": {"cancelled": []}, "expected": {"must_call": [{"tool": "cancel_order", "args": {"order_id": "A1842"}}], "final_state": {"cancelled": ["A1842"]}}, "bucket": "cancel", "source": "synthetic", "critical": false}
```

Run the cases, check the absolute limits, and accept the result as the baseline:

```bash
export EVALHARNESS_APP=evals.app:APP
evalharness run --agent mine
evalharness gate --no-baseline
evalharness accept
```

From then on, `evalharness gate` compares each run with that baseline. [`examples/deskpilot`](examples/deskpilot) shows a complete setup, including a real agent loop in [`claude.py`](examples/deskpilot/claude.py). Aim for 20 to 50 cases that come from real failures.

## How it works

```mermaid
flowchart TB
    cases[("golden.jsonl<br/>input, state, expected")]
    agent("Your agent")
    toolbox["Toolbox (tools.py)<br/>arguments, approvals, limits"]
    tools("Your tools<br/>on a copy of the state")
    grade["Grading (golden.py)<br/>code, then optional judge"]
    gate["Gate (gate.py)<br/>0 pass, 1 fail, 2 undecided"]
    baseline[("baseline.json<br/>last accepted run")]
    prod[("Production traces")]
    review("You read them and<br/>name each failure")

    cases -->|"run: 5 times per case"| agent
    agent -->|every tool call| toolbox
    toolbox -->|allowed calls| tools
    toolbox -->|trace| grade
    grade -->|report.json| gate
    baseline -->|compare| gate
    gate -->|after release| prod
    prod -->|sample| review
    review -->|promote| cases

    classDef yours fill:#ffe08a,stroke:#b88700,color:#1f2328
    classDef file fill:#cfe3ff,stroke:#3b74c4,color:#1f2328
    classDef gate fill:#d1481f,stroke:#8f2c0e,color:#ffffff
    class agent,tools,review yours
    class cases,baseline,prod file
    class gate gate
```

Yellow is what you supply or do, blue is a saved file, and red is where a release can be blocked. A failure found in production becomes a case, so the next run checks for it.

| Level | What it checks | When to run it | Commands |
|---|---|---|---|
| 1 | Saved traces, by code: argument format, approvals, duplicate writes, retry loops, call limits | Every commit | `check`, `replay` |
| 2 | Your cases, run repeatedly and compared with the baseline | Every prompt, model, or tool change | `run`, `gate`, `accept`, `calibrate` |
| 3 | Production traces: which to read, how often each failure occurs, retry spikes | Continuously | `sample`, `buckets`, `monitor`, `promote` |

Run `evalharness <command> --help` for the options.

### What the gate decides

| Exit code | Meaning |
|---|---|
| 0 | Passed |
| 1 | Failed |
| 2 | Could not decide. Do not treat this as a pass. |

With the default limits, the gate fails when one of these is true:

- A case marked `critical` fails even once.
- pass^5, the chance that all 5 runs of a case succeed, averages below 80%.
- pass^5 falls by more than 5 points, and chance would explain the fall less than 5% of the time.
- One case's success rate falls by 40 points or more.
- A case in the baseline was not run.

`WARN` lines name what the gate did not check, and they do not change the exit code.

### Turn a production failure into a case

```bash
evalharness sample prod.jsonl --out notes.jsonl   # every trace with a warning sign, plus 20 random ones
# Read the traces. Fill in "note" for each row, then "bucket".
evalharness buckets notes.jsonl
evalharness promote prod.jsonl <trace_id> --case-id final-sale-7 --bucket wrong_refund_policy --critical \
  --expected '{"must_not_call": ["issue_refund"], "final_state": {"refunds": []}}'
```

`promote` refuses a case that the original failed trace would pass, because that case would not catch the failure. It cannot check a case that uses an LLM judge. Remove personal data from traces before you commit them.

### Design choices

- **pass^k is measured per case.** Raising the average success rate to the power k is wrong when some cases are harder than others. For the example's `sim-legacy` agent, that shortcut gives 15.8% and the measured value is 50.0%.
- **A judge must earn the right to block.** It needs at least 30 human labels, with 10 or more passes and 10 or more fails, and must agree with at least 90% of each. Until then its verdicts are only shown. A change to the model, the prompt, or the rubric cancels the calibration.
- **Refusals count as refusals.** The Claude example never falls back to another model, so each score belongs to one model.

### How often the gate is wrong

These results come from a simulation of 1,000 gates per row, with the example's 24 cases, 7 of them critical. Run `python -m scripts.gate_error_rates` to reproduce them.

| Success rate of one run | Blocked, 5 runs per case | Blocked, 10 runs per case |
|---|---|---|
| 99%, unchanged | 33% | 51% |
| 98%, unchanged | 55% | 75% |
| Falls from 99% to 90% in all cases | 100% | 100% |
| Falls from 99% to 70% in 5 cases | 98% | 99% |

Almost all blocks of an unchanged agent come from `critical` cases, and more runs make them more likely. Mark a case `critical` only if the failure must never happen once.

## Run the example on Claude

This run calls a real model and costs money. Every case runs 5 times, which makes 120 agent runs plus the judge calls.

```bash
pip install -e '.[claude]'
export ANTHROPIC_API_KEY=...
evalharness calibrate --judge claude
evalharness run --agent claude --judge claude --token-budget 2000000 --traces out/traces.jsonl
evalharness accept --baseline examples/deskpilot/data/baseline-claude.json
```

`--token-budget` counts the agent's tokens, not the judge's. The default model is `claude-opus-5-6`, which has a [30-day data retention requirement](https://support.claude.com/articles/15425996-data-retention-practices-for-covered-models/). To change the model, edit `MODEL` in `examples/deskpilot/claude.py`. So far the Claude agent and judge are tested only against mocked API responses.

## Contributing

Report bugs and request features in [GitHub issues](https://github.com/Ustay-coder/eval-harness/issues). Before you open a pull request, run the same checks as CI. They need `python3.13`.

```bash
bash scripts/ci.sh
```

To make the gate block merges in your own repository, mark its job as a required check in the branch protection settings.

## Credits and license

The structure and the DeskPilot example follow [LLM Evals for AI Engineers](https://x.com/_vmlops/status/2136521454057554165) by @_vmlops. The code is released under the [MIT license](LICENSE).
