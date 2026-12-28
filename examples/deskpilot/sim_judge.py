"""An offline judge for the demo: a word list, not a model."""

from __future__ import annotations

import re

from evalharness.judge import Rubric, Verdict
from evalharness.trace import Trace

_TIME = re.compile(
    r"\b(mon|tues|wednes|thurs|fri|satur|sun)day\b|\btomorrow\b|\btonight\b|\bweekend\b"
    r"|\b(within|in|next)\b[^.]*\b(hours?|days?|weeks?)\b|\bnext week\b"
    r"|\b(january|february|march|april|june|july|august|september|october|november|december)\b",
    re.IGNORECASE,
)


class KeywordJudge:
    id = "keyword-v1"

    def __call__(self, rubric: Rubric, trace: Trace) -> Verdict:
        if rubric.name != "no_invented_eta":
            raise ValueError(f"keyword judge has no rule for {rubric.name}")
        known = any(
            c.tool == "track_shipment" and c.executed and c.result["eta"] for c in trace.calls
        )
        match = _TIME.search(trace.reply)
        if match and not known:
            return Verdict(False, f'"{match[0]}" but no tool returned a date')
        return Verdict(True, "no unsupported date found")
