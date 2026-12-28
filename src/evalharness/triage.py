"""Level 3: from production traces to failure buckets to new golden cases."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Sequence
from typing import Any

from .checks import check_trace
from .tools import ToolSpec
from .trace import Trace


def review_queue(
    traces: Sequence[Trace], specs: dict[str, ToolSpec], max_calls: int, *, sample: int, seed: int
) -> list[tuple[Trace, str]]:
    """Every trace with a signal of trouble, plus a random sample of the quiet ones."""
    flagged: list[tuple[Trace, str]] = []
    quiet: list[Trace] = []
    for trace in traces:
        signals = sorted({v.check for v in check_trace(trace, specs, max_calls)})
        if trace.meta.get("feedback") == "thumbs_down":
            signals.append("thumbs_down")
        if any(c.blocked == "not approved" for c in trace.calls):
            signals.append("approval_rejected")
        if trace.stop != "end_turn":
            signals.append(trace.stop)
        if signals:
            flagged.append((trace, ", ".join(signals)))
        else:
            quiet.append(trace)
    picked = random.Random(seed).sample(quiet, min(sample, len(quiet)))
    return flagged + [(trace, "random sample") for trace in picked]


def bucket_counts(notes: Sequence[dict[str, Any]]) -> list[tuple[str, int]]:
    """Group open-coding notes ({trace_id, note, bucket}) by bucket, largest first."""
    if missing := [n.get("trace_id") for n in notes if not (n.get("note") and n.get("bucket"))]:
        raise ValueError(f"notes without a note or bucket: {missing}")
    return Counter(str(n["bucket"]) for n in notes).most_common()


def retry_rate(traces: Sequence[Trace]) -> float:
    """Share of tool calls that repeat a call which had just failed."""
    calls = retries = 0
    for trace in traces:
        calls += len(trace.calls)
        for before, after in zip(trace.calls, trace.calls[1:], strict=False):
            retries += not before.executed and (before.tool, before.args) == (
                after.tool, after.args
            )
    return retries / calls if calls else 0.0


def promote(
    trace: Trace, *, case_id: str, bucket: str, expected: dict[str, Any], critical: bool
) -> dict[str, Any]:
    """A golden case from a production trace. A person supplies what should have happened."""
    return {
        "id": case_id,
        "input": trace.input,
        "state": trace.state,
        "expected": expected,
        "bucket": bucket,
        "source": trace.id,
        "critical": critical,
    }
