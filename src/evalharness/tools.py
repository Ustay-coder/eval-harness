"""Tool definitions and the guard every agent call goes through.

The guard and the Level 1 checks share `validate_args`, so what is blocked at runtime
and what fails in CI cannot drift apart.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .trace import ToolCall

State = dict[str, Any]
Approver = Callable[[str, dict[str, Any]], str | None]

_TYPES: dict[str, tuple[type, ...]] = {"string": (str,), "number": (int, float), "integer": (int,)}
_PROPERTY_KEYWORDS = {"type", "enum", "pattern", "description"}


class ToolError(Exception):
    """The tool ran and reported a failure, such as a 404."""


class StepLimit(Exception):
    """The agent asked for more tool calls than allowed."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    # Property name -> JSON Schema fragment (type, enum, pattern, description).
    properties: dict[str, dict[str, Any]]
    required: tuple[str, ...]
    handler: Callable[[State, dict[str, Any]], Any]
    # Writes need an approval and an idempotency key.
    write: bool = False

    def __post_init__(self) -> None:
        for name, schema in self.properties.items():
            if unknown := schema.keys() - _PROPERTY_KEYWORDS:
                raise ValueError(f"{self.name}.{name}: unsupported keywords {sorted(unknown)}")
            if schema.get("type") not in _TYPES:
                raise ValueError(f"{self.name}.{name}: unsupported type {schema.get('type')!r}")
        if missing := set(self.required) - self.properties.keys():
            raise ValueError(f"{self.name}: required but undefined {sorted(missing)}")
        if self.write and "idempotency_key" not in self.properties:
            raise ValueError(f"{self.name}: a write tool must accept idempotency_key")

    @property
    def input_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": self.properties,
            "required": list(self.required),
            "additionalProperties": False,
        }


@dataclass(frozen=True)
class Violation:
    check: str
    detail: str


def validate_args(spec: ToolSpec, args: dict[str, Any]) -> list[Violation]:
    found = []
    for name in spec.required:
        if name not in args and not (spec.write and name == "idempotency_key"):
            found.append(Violation("schema", f"{spec.name}: missing {name}"))
    if spec.write and not args.get("idempotency_key"):
        found.append(Violation("idempotency_key", f"{spec.name}: no idempotency key"))
    for name, value in args.items():
        schema = spec.properties.get(name)
        if schema is None:
            found.append(Violation("schema", f"{spec.name}: unknown argument {name}"))
        elif isinstance(value, bool) or not isinstance(value, _TYPES[schema["type"]]):
            found.append(Violation("schema", f"{spec.name}: {name}={value!r} is not a "
                                             f"{schema['type']}"))
        elif "pattern" in schema and not re.fullmatch(schema["pattern"], str(value)):
            found.append(Violation("schema", f"{spec.name}: {name}={value!r} does not match "
                                             f"{schema['pattern']}"))
        elif "enum" in schema and value not in schema["enum"]:
            found.append(Violation("enum", f"{spec.name}: {name}={value!r} is not one of "
                                           f"{schema['enum']}"))
    return found


class Toolbox:
    """Runs tool calls against one isolated copy of the state and records every one."""

    def __init__(
        self,
        specs: dict[str, ToolSpec],
        state: State,
        approver: Approver,
        max_calls: int,
    ) -> None:
        self.specs = specs
        self.state = copy.deepcopy(state)
        self.calls: list[ToolCall] = []
        self._approver = approver
        self._max_calls = max_calls

    def call(self, tool: str, args: dict[str, Any]) -> ToolCall:
        call = ToolCall(tool=tool, args=copy.deepcopy(args))
        self.calls.append(call)
        if len(self.calls) > self._max_calls:
            call.blocked = "step limit"
            raise StepLimit(f"more than {self._max_calls} tool calls")
        spec = self.specs.get(tool)
        if spec is None:
            call.blocked = f"unknown tool {tool}"
            return call
        if problems := validate_args(spec, args):
            call.blocked = "; ".join(p.detail for p in problems)
            return call
        if spec.write:
            call.approved_by = self._approver(tool, args)
            if call.approved_by is None:
                call.blocked = "not approved"
                return call
        try:
            call.result = copy.deepcopy(spec.handler(self.state, args))
        except ToolError as exc:
            call.error = str(exc)
        return call
