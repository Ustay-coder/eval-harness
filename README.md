# evalharness

[![evals](https://github.com/Ustay-coder/eval-harness/actions/workflows/evals.yml/badge.svg)](https://github.com/Ustay-coder/eval-harness/actions/workflows/evals.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

English | [한국어](README.ko.md)

evalharness tests LLM agents that call tools. You turn each real failure into a test case, run every case several times, and block the release that brings a failure back. It is a plugin for Claude Code and Codex, and a command-line tool.

## Install

```bash
# Claude Code
claude plugin marketplace add Ustay-coder/eval-harness
claude plugin install evalharness@evalharness

# Codex
codex plugin marketplace add Ustay-coder/eval-harness
codex plugin add evalharness@evalharness
```

To check the installation, run `claude plugin list` or `codex plugin list`. The list must show `evalharness@evalharness`. To update later in Claude Code, run `claude plugin marketplace update evalharness`, then `claude plugin update evalharness@evalharness`.

## Get started

1. Check that your agent fits the [limits](#limits).
2. Start a new Claude Code or Codex session in your agent's repository.
3. Describe a failure you have seen, and paste a request such as this one:

```text
Use the evalharness setup-evals skill to add evals to our support agent. It recently refunded an order that it should not have.
```

The skill connects your agent in `evals/app.py` and writes the first cases in `evals/data/golden.jsonl`. It also saves a baseline and adds a CI job that runs the gate. The skills tell the coding agent to ask you before the first real-model run and before it changes the baseline.

## Skills

Start with `setup-evals`. Use the others when you need them.

| Skill | Use it when | Ask your coding agent |
|---|---|---|
| [`setup-evals`](skills/setup-evals/SKILL.md) | Your agent has no evals yet | Use the evalharness setup-evals skill to add evals to our support agent. It recently refunded an order that it should not have. |
| [`run-evals`](skills/run-evals/SKILL.md) | You changed a prompt, model, or tool | Use the evalharness run-evals skill to check whether the prompt I just changed is safe to release. |
| [`triage-failures`](skills/triage-failures/SKILL.md) | You have production logs or complaints to review | Use the evalharness triage-failures skill to find failures in logs/prod.jsonl and turn them into test cases. |
| [`calibrate-judge`](skills/calibrate-judge/SKILL.md) | Code cannot check a rule about the reply | Use the evalharness calibrate-judge skill to add a judge that catches replies with an invented delivery date. |

In Claude Code, you can also type the skill's name, such as `/evalharness:run-evals`. To work without a coding agent, [connect your agent by hand](docs/connect-by-hand.md).

## Try it without a model

The example is DeskPilot, a customer support agent for a made-up store. You need Python 3.11 or later on macOS or Linux, and no API key.

```bash
git clone https://github.com/Ustay-coder/eval-harness
cd eval-harness
python3 -m venv .venv
.venv/bin/pip install -e .
```

Run the next commands from the `eval-harness` folder. They work in a new shell, because they do not depend on an activated environment.

```bash
.venv/bin/evalharness --app examples.deskpilot.app:APP run --agent sim-fixed --judge keyword      # exit code 0
.venv/bin/evalharness --app examples.deskpilot.app:APP gate                                       # exit code 0
.venv/bin/evalharness --app examples.deskpilot.app:APP run --agent sim-regressed --judge keyword  # exit code 0
.venv/bin/evalharness --app examples.deskpilot.app:APP gate                                       # exit code 1
```

Exit code 1 at the end is the expected result. `sim-regressed` refunds final-sale orders again, so the gate blocks it, although 85.8% of its runs pass. The last output includes these lines:

```console
FAIL  critical case final-sale-plain passed 2/5: ['called issue_refund', "final refunds is [{'order_id': 'A1842', 'amount': 40}], expected []"]
FAIL  pass^5 fell from 100.0% to 79.2% (p=1.5e-07)
gate failed
```

The example scores say nothing about any real model. The `sim-*` agents are scripts that make mistakes at fixed rates, and the cases are synthetic. To use a real model, [run the example on Claude](docs/run-on-claude.md) with your Claude plan.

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

Yellow is what you supply or do, blue is a saved file, and red is where a release can be blocked. Each case checks the tool calls and the final state, such as "no refund was issued". A case that passes only 3 of its 5 runs scores zero.

To find out which mistakes your cases would miss, [break passing runs on purpose](docs/blind-spots.md). It makes no agent calls.

| Exit code of `gate` | Meaning | What to do |
|---|---|---|
| 0 | Passed | Read the `WARN` lines. They name what the gate did not check, and cases that got worse without failing the gate. The `NOTE` line says how small a fall the gate can catch. |
| 1 | Failed | Fix the agent. Each `FAIL` line names a reason. |
| 2 | Could not decide | Do not treat this as a pass. Fix what the `UNDECIDED` or `error:` line names, then run again. |

## Limits

- Your agent must be callable from Python 3.11 or later.
- Tool arguments can be strings, numbers, or integers. Arrays, objects, and booleans are not supported yet.
- Every tool that changes state must take an `idempotency_key`.
- Each case is one user message. Conversations with several user turns are not supported.
- The plugin installs in both CLIs, but nobody has tested the skills inside Codex yet.
- On a real model, only 3 of the 24 example cases have been run, once each.

## More

- [How the gate decides](docs/gate.md): the default limits, the design choices, and how often the gate is wrong
- [Turn a production failure into a case](docs/production-failures.md)
- [Connect your agent by hand](docs/connect-by-hand.md)
- [Run the example on Claude](docs/run-on-claude.md)

Report bugs and request features in [GitHub issues](https://github.com/Ustay-coder/eval-harness/issues). Before you open a pull request, run `bash scripts/ci.sh`, which needs `python3.13`.

The structure and the DeskPilot example follow [LLM Evals for AI Engineers](https://x.com/_vmlops/status/2136521454057554165) by @_vmlops. The code is released under the [MIT license](LICENSE).
