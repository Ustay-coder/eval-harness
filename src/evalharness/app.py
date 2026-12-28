"""What an application supplies to be evaluated."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from .judge import Judge, Rubric
from .tools import Approver, Toolbox, ToolSpec


@dataclass(frozen=True)
class AgentResult:
    reply: str
    stop: str = "end_turn"
    tokens: int = 0


class Agent(Protocol):
    def __call__(self, ticket: str, tools: Toolbox, seed: int) -> AgentResult: ...


@dataclass(frozen=True)
class App:
    tools: dict[str, ToolSpec]
    # Factories, so that optional dependencies load only when used.
    agents: dict[str, Callable[[], Agent]]
    judges: dict[str, Callable[[], Judge]]
    rubrics: dict[str, Rubric]
    # Builds the approver for a run from the case state.
    approver: Callable[[dict[str, Any]], Approver]
    data: Path
    max_calls: int = 8


def load_app(target: str) -> App:
    module, _, attribute = target.partition(":")
    attribute = attribute or "APP"
    loaded = importlib.import_module(module)
    if not hasattr(loaded, attribute):
        raise ValueError(f"module {module} has no attribute {attribute}")
    app = getattr(loaded, attribute)
    if not isinstance(app, App):
        raise TypeError(f"{target} is not an evalharness App")
    return app
