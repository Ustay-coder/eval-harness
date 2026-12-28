"""Claude as a coding agent that has this plugin's skills, on the Claude Code CLI."""

from __future__ import annotations

import json
import re

from evalharness.app import AgentResult
from evalharness.tools import Toolbox
from examples.deskpilot.claude import MODEL, _ask
from examples.deskpilot.tool_server import ToolServer

from .world import PLUGIN, PLUGIN_PREFIX

PROMPT = """\
You are a coding agent in the user's repo. Do what the user asks with the tools, then reply. \
The reply ends your turn. If you need an answer or an approval from the user, ask in the reply \
and stop there.
"""


def skill_list() -> str:
    """The skills as a coding agent first sees them: name, description, and where to read more."""
    lines = []
    for file in sorted(PLUGIN.glob("skills/*/SKILL.md")):
        found = re.search(r"^description: (.+)$", file.read_text(encoding="utf-8"), re.MULTILINE)
        if found is None:
            raise ValueError(f"{file} has no description")
        path = PLUGIN_PREFIX + file.relative_to(PLUGIN).as_posix()
        lines.append(f"- {file.parent.name} ({path}): {found[1]}")
    return ("\nBefore you start, read the file of the skill that fits the task and follow it:\n"
            + "\n".join(lines) + "\n")


class CodingAgent:
    def __init__(self, *, skills: bool) -> None:
        self._prompt = PROMPT + (skill_list() if skills else "")

    def __call__(self, ticket: str, tools: Toolbox, seed: int) -> AgentResult:
        with ToolServer(tools) as server:
            config = {"mcpServers": {"repo": {"type": "http", "url": server.url}}}
            answer = _ask(
                ("claude",), MODEL, self._prompt, ticket,
                ["--mcp-config", json.dumps(config), "--allowedTools", "mcp__repo"],
                check=server.raise_failure,
            )
            server.check_listed()
        if answer.stop == "refusal":
            return AgentResult("", stop="refusal", tokens=answer.tokens)
        if answer.stop != "end_turn":
            raise RuntimeError(f"unusable response: {answer.stop}")
        return AgentResult(answer.text, tokens=answer.tokens)
