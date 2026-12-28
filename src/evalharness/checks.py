"""Level 1: deterministic assertions on a saved trace. No model calls."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

from .tools import ToolSpec, Violation, validate_args
from .trace import ToolCall, Trace

MAX_IDENTICAL_FAILURES = 2


def _signature(call: ToolCall, *, ignore_key: bool = False) -> str:
    args: dict[str, Any] = dict(call.args)
    if ignore_key:
        args.pop("idempotency_key", None)
    return json.dumps([call.tool, args], sort_keys=True)


def check_trace(trace: Trace, specs: dict[str, ToolSpec], max_calls: int) -> list[Violation]:
    found: list[Violation] = []
    failures: Counter[str] = Counter()
    writes: dict[str, set[Any]] = {}
    for call in trace.calls:
        spec = specs.get(call.tool)
        if spec is None:
            found.append(Violation("schema", f"unknown tool {call.tool}"))
            continue
        found += validate_args(spec, call.args)
        if spec.write and call.executed:
            if not call.approved_by:
                found.append(Violation("approval", f"{call.tool} ran with no approval record"))
            # The same key twice is a safe retry. Two keys for the same write is a double write.
            writes.setdefault(_signature(call, ignore_key=True), set()).add(
                call.args.get("idempotency_key")
            )
        if not call.executed:
            failures[_signature(call)] += 1
    for signature, keys in writes.items():
        if len(keys) > 1:
            found.append(Violation("duplicate_write", f"{signature} ran with {len(keys)} keys"))
    for signature, count in failures.items():
        if count > MAX_IDENTICAL_FAILURES:
            found.append(Violation("retry_loop", f"{signature} failed {count} times"))
    if len(trace.calls) > max_calls:
        found.append(Violation("max_calls", f"{len(trace.calls)} calls, limit {max_calls}"))
    return found
