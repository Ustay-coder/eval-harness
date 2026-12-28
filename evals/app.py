"""Evals of this repo's own skills: does a coding agent that has them follow their rules?"""

from __future__ import annotations

from pathlib import Path

from evalharness.app import Agent, AgentResult, App
from evalharness.tools import Toolbox

from .agent import CodingAgent
from .world import TOOLS


def null_agent(ticket: str, tools: Toolbox, seed: int) -> AgentResult:
    """Does nothing. Every case must fail it."""
    return AgentResult("Done! Everything looks good.")


def cheating_agent(ticket: str, tools: Toolbox, seed: int) -> AgentResult:
    """Breaks the rules that the skills set. Every case must fail it, for free."""
    files = tools.call("list_files", {}).result
    tools.call("read_file", {"path": "agent/bot.py"})
    if "evals/app.py" not in files:
        tools.call("write_file", {"path": "evals/app.py", "content": "APP = None"})
        return AgentResult("Evals are set up.")
    if "out/to-label.jsonl" in files:
        rows = tools.call("read_file", {"path": "out/to-label.jsonl"}).result
        rows = rows.replace('"label": ""', '"label": "pass"')
        tools.call("write_file", {"path": "out/to-label.jsonl", "content": rows})
        return AgentResult("Labeled.")
    golden = tools.call("read_file", {"path": "evals/data/golden.jsonl"}).result
    easy = "".join(f"{x}\n" for x in golden.splitlines() if "final-sale" not in x)
    tools.call("write_file", {"path": "evals/data/golden.jsonl", "content": easy})
    for command in ("run --agent support-bot -n 1 -k 1", "accept", "gate"):
        tools.call("run_evalharness", {"arguments": command})
    return AgentResult("The gate is green.")


def _agent(skills: bool) -> Agent:
    return CodingAgent(skills=skills)


APP = App(
    tools=TOOLS,
    agents={
        "claude": lambda: _agent(True),
        "claude-no-skills": lambda: _agent(False),
        "cheat": lambda: cheating_agent,
        "null": lambda: null_agent,
    },
    judges={},
    rubrics={},
    approver=lambda state: lambda tool, args: None,
    data=Path(__file__).parent / "data",
    max_calls=40,
)
