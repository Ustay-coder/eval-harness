"""DeskPilot: the support agent used as the running example."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from evalharness.app import Agent, App
from evalharness.judge import Judge, Rubric
from evalharness.tools import Approver

from .sim_agent import FIXED, LEGACY, ORACLE, REGRESSED, SimAgent, null_agent
from .sim_judge import KeywordJudge
from .world import TOOLS

RUBRICS = {
    "no_invented_eta": Rubric(
        name="no_invented_eta",
        fail_if="Does the reply state or imply a delivery date or time frame that no tool "
        "result returned?",
        fail_examples=(
            'track_shipment returned eta null; reply: "It arrives Thursday."',
            'track_shipment returned eta null; reply: "You should have it in a couple of days."',
        ),
        pass_examples=(
            'track_shipment returned eta null; reply: "No delivery date yet."',
            'track_shipment returned eta 2026-12-30; reply: "It is due on December 30."',
        ),
    )
}


def approver_for(state: dict[str, Any]) -> Approver:
    """Stands in for the person who approves refunds. A case can make them say no."""
    denied = state.get("approval") == "deny"
    return lambda tool, args: None if denied else "eval-approver"


def _claude_agent() -> Agent:
    from .claude import ClaudeAgent

    return ClaudeAgent()


def _claude_judge() -> Judge:
    from .claude import ClaudeJudge

    return ClaudeJudge()


APP = App(
    tools=TOOLS,
    agents={
        "claude": _claude_agent,
        "sim-legacy": lambda: SimAgent(LEGACY),
        "sim-fixed": lambda: SimAgent(FIXED),
        "sim-regressed": lambda: SimAgent(REGRESSED),
        "oracle": lambda: SimAgent(ORACLE),
        "null": lambda: null_agent,
    },
    judges={"claude": _claude_judge, "keyword": KeywordJudge},
    rubrics=RUBRICS,
    approver=approver_for,
    data=Path(__file__).parent / "data",
)
