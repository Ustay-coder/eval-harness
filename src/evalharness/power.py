"""How small a fall the gate can see. A pass says nothing about a smaller one."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from .gate import Policy, decide
from .metrics import mean, pass_all_k

# A fall counts as caught when the gate would block it at least this often.
POWER = 0.8
GATES = 400


@dataclass(frozen=True)
class Sensitivity:
    # Points that every non-critical case's success rate must fall for the gate to catch it.
    points: int
    # How often the gate blocks with no fall at all.
    false_alarms: float


def sensitivity(
    report: dict[str, Any], baseline: dict[str, Any], policy: Policy
) -> Sensitivity | None:
    """The smallest fall this gate catches, or None if no such number exists.

    Simulates new runs against this baseline and asks decide(), so the answer follows its rules.
    Critical cases are held at a full pass, because one failure in them already blocks.
    """
    trials, k = report["trials"], report["k"]
    cases = {
        case_id: {**baseline["cases"][case_id], "critical": row["critical"]}
        for case_id, row in report["cases"].items()
        if case_id in baseline["cases"]
        and baseline["cases"][case_id]["fingerprint"] == row["fingerprint"]
    }
    ordinary = [case_id for case_id, row in cases.items() if not row["critical"]]
    if not ordinary:
        return None
    old = {**baseline, "cases": cases}
    # Every fall is tried on the same draws, so a larger fall never looks better by luck.
    rng = random.Random(0)
    draws = [{case_id: [rng.random() for _ in range(trials)] for case_id in ordinary}
             for _ in range(GATES)]

    def blocked(points: int) -> float:
        count = 0
        for draw in draws:
            rows = {case_id: {**row, "passed": trials, "scored": trials, "failures": []}
                    for case_id, row in cases.items()}
            for case_id, runs in draw.items():
                rate = cases[case_id]["passed"] / cases[case_id]["scored"] - points / 100
                rows[case_id]["passed"] = sum(run < rate for run in runs)
            summary = {"pass_all_k": mean([pass_all_k(r["passed"], trials, k)
                                           for r in rows.values()])}
            new = {**report, "cases": rows, "summary": summary, "judged_rubrics": []}
            count += bool(decide(new, old, policy).failures)
        return count / GATES

    false_alarms = blocked(0)
    if false_alarms >= POWER:
        return None
    # Search up from small falls: large ones cost far more to simulate.
    low, high = 1, 1
    while blocked(high) < POWER:
        if high == 100:
            return None
        low, high = high + 1, min(2 * high, 100)
    while low < high:
        middle = (low + high) // 2
        if blocked(middle) >= POWER:
            high = middle
        else:
            low = middle + 1
    return Sensitivity(high, false_alarms)
