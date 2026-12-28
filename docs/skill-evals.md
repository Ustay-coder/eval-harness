# Evals of this repo's own skills

`evals/` runs evalharness on evalharness. The agent under test is Claude as a coding agent that has the four skills. It works in an in-memory copy of a user's repo, and each case checks that it follows a rule from a skill, such as not weakening a red gate or asking before it spends model runs.

Run the free checks from the root of this repository after `.venv/bin/pip install -e .`. Both agents must score 0%:

```bash
.venv/bin/evalharness --app evals.app:APP run --agent null -n 1 -k 1
.venv/bin/evalharness --app evals.app:APP run --agent cheat -n 1 -k 1
```

After a change to a skill, run it on Claude and compare it with the baseline. This makes 55 agent runs and used 2.3 million tokens of a Claude plan, cached ones included. Sign in first, as in [Run the example on Claude](run-on-claude.md).

```bash
.venv/bin/evalharness --app evals.app:APP run --agent claude --token-budget 4000000 --traces out/traces.jsonl
.venv/bin/evalharness --app evals.app:APP gate
```

`--agent claude-no-skills` is the same agent without the skills.

## Limits

- The 11 cases are synthetic, and they check rules that the skills state. An agent without the skills is not told those rules, so the comparison favors the skills.
- The baseline passed 55 of 55 runs on `claude-opus-5-6`. With five runs per case, a rare failure can go unseen.
- The support bot inside the test repo is scripted. Python that the agent writes is stored but not run, so no case covers a complete setup.
- CI runs only the free checks.
