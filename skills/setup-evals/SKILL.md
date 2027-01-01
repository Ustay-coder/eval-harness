---
name: setup-evals
description: Connect the evalharness test harness to the user's own tool-calling LLM agent. Use when the user wants to add evals, a golden set, or a release gate to an agent that has none yet.
---

# Set up evals

Goal: `evals/` in the user's repo runs their agent on in-memory tools, has cases that can fail, and gates releases in CI. Reply in the user's language. `<plugin root>` is two folders above the folder that holds this file (`../..`). Replace it with the absolute path in commands. Run every `evalharness` command from the root of the user's repo.

## 1. Check that the agent fits

Find the agent's entry point, its tool definitions, and the code that runs each tool. Stop and tell the user if one of these is true:

- The agent cannot be called from Python 3.11 or later.
- A tool takes an array, object, boolean, or null argument. `ToolSpec` supports only string, number, and integer, with `enum` and `pattern`.
- A tool that changes state receives no idempotency key. The harness fails every such call.
- A case needs several user messages. A case has one input string.

Do not work around these. An array passed as a string, a dropped argument, or a key made up in the wrapper gives scores for an agent that the user does not ship. Offer the real choices: change the agent, or leave that tool out and say what is then untested.

## 2. Install

Build a wheel into the user's repo and install it in the environment that runs the agent. In a uv project, use the uv commands. Do not install `evalharness` from PyPI. That name is not this project's.

```bash
python -m pip wheel --no-deps "<plugin root>" -w evals/vendor
python -m pip install evals/vendor/evalharness-*.whl

# uv project. Without --no-create-gitignore, uv hides the wheel from git.
uv build --wheel "<plugin root>" -o evals/vendor --no-create-gitignore
uv add --dev evals/vendor/evalharness-*.whl
```

The wheel goes into git, because CI installs the same file. Check with `git check-ignore evals/vendor/*.whl`, which must print nothing. Add `out/` to `.gitignore`. When you upgrade, delete the old wheel first.

## 3. Write `evals/app.py`

Create an empty `evals/__init__.py`. Then follow `<plugin root>/examples/deskpilot/app.py` for the `App` and `<plugin root>/examples/deskpilot/world.py` for the tools. The types are in `<plugin root>/src/evalharness/app.py` and `<plugin root>/src/evalharness/tools.py`.

- **Tools.** Copy names, arguments, and required fields from the agent's real definitions. Handlers read and change only the `state` they are given. Raise `ToolError` for failures the real tool reports.
- **Agent wrapper.** Call the user's real prompt, model, and loop. Send every tool call through `tools.call()`. When `blocked` or `error` is set, do what the real loop does with a failed tool: return the message to the model, or raise if the real loop does not catch it. If the agent cannot take its tools from outside, propose that change before you edit the user's code.
- **Example of a wrapper.** The loop of the agent in `<plugin root>/examples/deskpilot/claude.py` runs inside the Claude Code CLI, so `<plugin root>/examples/deskpilot/tool_server.py` hands its tool calls to `tools.call()`. If the user's agent runs its own loop in Python, call `tools.call()` directly in that loop. It needs no server.
- **Errors.** Let API errors, crashes, and `StepLimit` leave the wrapper. A caught API error is scored as a bad answer. A crash makes the gate undecided, not failed, so report a crash in the agent's own code to the user as a bug.
- **Tokens.** Return the tokens used in `AgentResult`. Otherwise `--token-budget` never stops a run.
- **Threads.** One agent object serves 4 threads. Keep per-run data out of it, or run with `--workers 1`.
- **Approver.** Do what the product does. If nobody approves writes, return a fixed name such as `"no-approval-step"`.
- **Do-nothing agent.** Add `"null"`, as in `<plugin root>/examples/deskpilot/sim_agent.py`. Start with empty `judges` and `rubrics`.

## 4. Write `evals/data/golden.jsonl`

Copy the row shape from `<plugin root>/examples/deskpilot/data/golden.jsonl`. In `expected`:

- `must_call`: each listed tool ran. The listed `args` must match, and extra arguments are fine.
- `must_not_call`: the tool was never requested. A blocked attempt also fails.
- `final_state`: each listed top-level key of `state` equals this value in full at the end.

Ask the user for real traces or for failures they have seen. Remove personal data from anything you copy. Set `source` to the trace id or `"user report"`. If you invent a case, set `source` to `"synthetic"` and tell the user which ones you invented. Mark `critical` only for failures that must never happen once. Have the user confirm the expected results.

Write only cases that the agent chosen for the runs can decide. If the runs use a Claude plan through the Claude Code CLI, no case may need an API key. Do not add a second agent that is billed per token to make one case work.

The CLI brings its own loop, so it cannot decide a case whose result depends on the loop in the user's code. Examples are a tool that the code removes after repeated errors and a last step without tools. The CLI also tells the model the date, so it cannot show what an agent does without it. Do not write these cases. Test the loop in the user's test suite with a scripted model, which is free, and tell the user what you left out.

Prove that every case can fail. This run is free and must print `single run  0.0%`. If a case passes, add a `must_call` or `final_state` that only a working agent meets. If the right behavior uses no tool, such as asking for a missing ID, leave the case out and tell the user that it is untested.

```bash
evalharness --app evals.app:APP run --agent null -n 1 -k 1 --out out/null.json
```

## 5. Run, set the baseline, add CI

Real-model runs cost money or use up a plan's limits. Before the first one, tell the user the number of agent runs and get their go-ahead. Count two trial runs, cases x 1 each (the first run and the check of the CI install step), and one full run, cases x 5. Say that a red gate adds another full run for each round of fixes. With 7 cases that is 49 runs, and 84 or more if the first full run fails. Start with one trial and fix wrapper bugs:

```bash
evalharness --app evals.app:APP run --agent <agent> -n 1 -k 1 --token-budget 200000 --traces out/traces.jsonl
```

Read a few traces and confirm that the tool calls are the real agent's. Then do the full run. There is no baseline yet, so check the absolute limits:

```bash
evalharness --app evals.app:APP run --agent <agent> -n 5 -k 5 --token-budget 1000000 --traces out/traces.jsonl
evalharness --app evals.app:APP gate --no-baseline
```

If this gate is red, the agent has a failure to fix. Leave the cases and limits as they are, and fix the agent before you set a baseline. A failure that is not `critical` can pass later gates once it is in the baseline.

After a fix, copy the rows of the failed cases to `out/failed.jsonl` and run only those first. It costs less than a full run that fails again:

```bash
evalharness --app evals.app:APP run --agent <agent> --golden out/failed.jsonl -n 5 -k 5 --token-budget 200000 --out out/failed.json --traces out/failed-traces.jsonl
```

This shows only that the fix is worth a full run, because a fix can break another case. Then do the full run and `gate --no-baseline` again. Only a full run on the final agent can become the baseline. If the approved runs do not cover it, stop and ask for more.

When the gate passes, find out what the cases would miss. This breaks the saved runs on purpose and grades them again, with no agent calls, so it is free:

```bash
evalharness --app evals.app:APP blindspots out/traces.jsonl
```

It exits 1 when there is a gap, which is common and does not mean that the agent is wrong. Tell the user what each `GAP` line means for their agent and propose the change that it names. Change a case only if they agree. A changed case needs a new full run before the baseline.

Then show the user the result of the gate. Run `accept` only if they agree. Without `evals/data/baseline.json`, `gate` exits 2 and CI fails.

```bash
evalharness --app evals.app:APP accept
```

For CI, start from this job. Use the baseline's `--judge`, `-n`, and `-k`, and add the secret that the agent's model needs. Every CI run of a real model costs money, so agree on the triggers with the user. Tell them to make the job a required check, or it only reports.

```yaml
name: evals
on: [pull_request]
permissions:
  contents: read
jobs:
  golden-gate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.13" }
      - run: pip install evals/vendor/evalharness-*.whl # plus the agent's dependencies, see below
      - run: evalharness --app evals.app:APP run --agent <agent> -n 5 -k 5 --token-budget 1000000 --traces out/traces.jsonl
      - run: evalharness --app evals.app:APP gate
      - uses: actions/upload-artifact@v4
        if: always()
        with: { name: evals, path: out/ }
```

If the agent runs on a Claude plan through the Claude Code CLI, the job also needs the CLI and a sign-in. Add `npm install -g @anthropic-ai/claude-code` as a step. The user makes a token with `claude setup-token` and saves it as the repository secret `CLAUDE_CODE_OAUTH_TOKEN`. Pass it to the `run` step:

```yaml
        env:
          CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

Check that the agent's code passes this variable on to the CLI. If it does not, propose the change to the user. Never ask them to paste the token into the chat.

Make the install step install the agent's dependencies the way the repo already does:

| The repo has | Install step |
|---|---|
| No dependencies | Leave the line as it is. |
| `requirements.txt` | `pip install -r requirements.txt evals/vendor/evalharness-*.whl` |
| A `pyproject.toml` that builds a package | `pip install . evals/vendor/evalharness-*.whl` |
| `uv.lock` | `pip install uv && uv sync --locked`, and put `uv run` before both `evalharness` commands |

Check the install step before you commit. Run it in a new virtual environment, or in a fresh copy of the repo for uv. Then run `evalharness --app evals.app:APP run --agent <agent> -n 1 -k 1`, with the same go-ahead as any real-model run. A missing dependency stops it with an `error:` line.

## 6. Commit

Commit when the baseline is accepted, on a new branch, unless the user wants something else. Put fixes to the agent in their own commit, so that they can ship without the evals. The second commit holds `evals/` with the wheel and the baseline, the CI job, and `.gitignore`. Push only if the user asks. If there is no baseline yet, tell the user that the CI job will fail until there is one.
