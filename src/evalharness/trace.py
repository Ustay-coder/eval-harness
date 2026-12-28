"""The saved record of one agent run, and its JSONL storage."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ToolCall:
    tool: str
    args: dict[str, Any]
    result: Any = None
    error: str | None = None
    # Set when the call was refused before reaching the tool.
    blocked: str | None = None
    approved_by: str | None = None

    @property
    def executed(self) -> bool:
        return self.blocked is None and self.error is None


@dataclass
class Trace:
    id: str
    input: str
    # What the agent could see when it started. Needed to turn a trace into a golden case.
    state: dict[str, Any] = field(default_factory=dict)
    calls: list[ToolCall] = field(default_factory=list)
    reply: str = ""
    # "end_turn", "step_limit" or "refusal"
    stop: str = "end_turn"
    final_state: dict[str, Any] = field(default_factory=dict)
    agent: str = ""
    tokens: int = 0
    # Free-form: user feedback, expected violations for replay fixtures, and so on.
    meta: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Trace:
        return cls(**{**data, "calls": [ToolCall(**c) for c in data.get("calls", [])]})


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{number}: invalid JSON: {exc}") from exc
    return rows


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    path.write_text(text, encoding="utf-8")


def load_traces(path: Path) -> list[Trace]:
    return [Trace.from_dict(row) for row in read_jsonl(path)]


def save_traces(path: Path, traces: Iterable[Trace]) -> None:
    write_jsonl(path, (asdict(t) for t in traces))
