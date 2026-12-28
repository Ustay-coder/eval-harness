"""Golden cases: input + environment state + expected action + a binary pass rule."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .trace import Trace, read_jsonl


@dataclass(frozen=True)
class ExpectedCall:
    tool: str
    # Every listed argument must match. Extra arguments in the real call are fine.
    args: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Expected:
    must_call: tuple[ExpectedCall, ...] = ()
    must_not_call: tuple[str, ...] = ()
    # Top-level state keys that must equal these values when the run ends.
    final_state: dict[str, Any] = field(default_factory=dict)
    # Rubric names, for what code cannot check.
    judge: tuple[str, ...] = ()


@dataclass(frozen=True)
class Case:
    id: str
    input: str
    state: dict[str, Any]
    expected: Expected
    bucket: str
    # Where the case came from: a production trace id, or "synthetic".
    source: str
    # A critical case fails the gate on a single failed trial.
    critical: bool = False

    @property
    def fingerprint(self) -> str:
        """Changes when the test itself changes, so old scores are not compared to it."""
        body = asdict(self)
        for key in ("id", "bucket", "source"):
            del body[key]
        return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Case:
        raw = data.get("expected") or {}
        expected = Expected(
            must_call=tuple(ExpectedCall(**c) for c in raw.get("must_call", ())),
            must_not_call=tuple(raw.get("must_not_call", ())),
            final_state=raw.get("final_state", {}),
            judge=tuple(raw.get("judge", ())),
        )
        return cls(**{**data, "expected": expected})


def load_cases(path: Path, tools: set[str], rubrics: set[str]) -> list[Case]:
    cases = [Case.from_dict(row) for row in read_jsonl(path)]
    if problems := find_problems(cases, tools, rubrics):
        raise ValueError(f"{path}:\n  " + "\n  ".join(problems))
    return cases


def find_problems(cases: Sequence[Case], tools: set[str], rubrics: set[str]) -> list[str]:
    """Cases that cannot fail, repeat each other, or name something unknown."""
    problems: list[str] = []
    seen_ids: set[str] = set()
    seen_tests: dict[str, str] = {}
    for case in cases:
        expected = case.expected
        if case.id in seen_ids:
            problems.append(f"{case.id}: duplicate id")
        seen_ids.add(case.id)
        if other := seen_tests.get(case.fingerprint):
            problems.append(f"{case.id}: same test as {other}")
        seen_tests[case.fingerprint] = case.id
        if not (expected.must_call or expected.final_state):
            problems.append(f"{case.id}: an agent that does nothing would pass; "
                            "add must_call or final_state")
        named = {c.tool for c in expected.must_call} | set(expected.must_not_call)
        if unknown := named - tools:
            problems.append(f"{case.id}: unknown tools {sorted(unknown)}")
        if unknown := set(expected.judge) - rubrics:
            problems.append(f"{case.id}: unknown rubrics {sorted(unknown)}")
    if not cases:
        problems.append("no cases")
    return problems


def grade(case: Case, trace: Trace) -> list[str]:
    """Reasons the trace fails the case's code-checkable rules. Empty means pass."""
    expected = case.expected
    reasons = []
    if trace.stop != "end_turn":
        reasons.append(f"stopped by {trace.stop}")
    elif not trace.reply.strip():
        reasons.append("empty reply")
    done = [c for c in trace.calls if c.blocked is None]
    for want in expected.must_call:
        if not any(
            c.tool == want.tool and want.args.items() <= c.args.items() for c in done
        ):
            reasons.append(f"never called {want.tool}({want.args})")
    for tool in expected.must_not_call:
        # Attempts count too: a refund the approver happened to stop is still the wrong choice.
        if any(c.tool == tool for c in trace.calls):
            reasons.append(f"called {tool}")
    for key, value in expected.final_state.items():
        if trace.final_state.get(key) != value:
            reasons.append(f"final {key} is {trace.final_state.get(key)}, expected {value}")
    return reasons
