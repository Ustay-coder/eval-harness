# Run the example on Claude

Install the example first, as in [Try it without a model](../README.md#try-it-without-a-model). Run every `evalharness` command from the root of this repository.

This run calls a real model through [Claude Code](https://code.claude.com/docs/en/setup) and uses your Claude plan. You need macOS, Linux, or WSL, and a Pro, Max, Team, or Enterprise plan. Install Claude Code, sign in with the plan, and check the sign-in:

```bash
claude auth login
claude auth status
```

You need no API key, and the example ignores API keys in the environment. Do not sign in with a Claude Console account, because Console usage is billed as API usage.

The runs count toward your plan's usage limits. Start with one run per case, which makes 24 agent runs plus the judge calls:

```bash
.venv/bin/evalharness --app examples.deskpilot.app:APP run --agent claude --judge claude -n 1 -k 1
```

In the full run, `calibrate` makes 36 judge calls, and `run` makes 120 agent runs plus the judge calls:

```bash
.venv/bin/evalharness --app examples.deskpilot.app:APP calibrate --judge claude
.venv/bin/evalharness --app examples.deskpilot.app:APP run --agent claude --judge claude --token-budget 2000000 --traces out/traces.jsonl
.venv/bin/evalharness --app examples.deskpilot.app:APP accept --baseline examples/deskpilot/data/baseline-claude.json
```

If you reach a usage limit, the runs that follow are errors and the gate exits with code 2. It never counts them as a pass.

`--token-budget` counts the agent's tokens, including cached ones, but not the judge's. Claude Code adds a short note with the date, the platform, and a few general instructions to each prompt, so results can differ from direct API calls. The default model is `claude-opus-5-6`, which has a [30-day data retention requirement](https://support.claude.com/articles/15425996-data-retention-practices-for-covered-models/). To change the model, edit `MODEL` in `examples/deskpilot/claude.py`. The tests use a fake `claude` program. On a real model, only 3 of the 24 cases have been run so far, once each. All 3 passed.
