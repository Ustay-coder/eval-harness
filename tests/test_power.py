"""The reported limit must match how often the real gate blocks fresh runs."""

import random
from typing import Any

import pytest

from evalharness.gate import Policy, decide
from evalharness.metrics import mean, pass_all_k
from evalharness.power import sensitivity


def report_with(passed: list[int], critical: int = 0, trials: int = 5) -> dict[str, Any]:
    """The first `critical` cases are critical."""
    rows = {
        f"case-{i}": {"critical": i < critical, "fingerprint": "same", "passed": count,
                      "scored": trials, "failures": [], "advisory": [], "errors": []}
        for i, count in enumerate(passed)
    }
    return {"trials": trials, "k": 5, "judge": None, "trusted_rubrics": [], "judged_rubrics": [],
            "summary": {"pass_all_k": mean([pass_all_k(p, trials, 5) for p in passed])},
            "cases": rows}


def block_rate(baseline: dict[str, Any], points: int, gates: int = 400) -> float:
    rng = random.Random(1)
    blocked = 0
    for _ in range(gates):
        passed = [
            row["passed"] if row["critical"]
            else sum(rng.random() < row["passed"] / 5 - points / 100 for _ in range(5))
            for row in baseline["cases"].values()
        ]
        critical = sum(row["critical"] for row in baseline["cases"].values())
        blocked += decide(report_with(passed, critical), baseline, Policy()).exit_code == 1
    return blocked / gates


@pytest.mark.parametrize(("cases", "critical"), [(24, 7), (10, 0)])
def test_the_limit_is_where_fresh_runs_start_to_be_blocked(cases: int, critical: int) -> None:
    baseline = report_with([5] * cases, critical)
    seen = sensitivity(baseline, baseline, Policy())
    assert seen and seen.false_alarms == 0
    assert block_rate(baseline, seen.points) > 0.74
    assert block_rate(baseline, seen.points - 3) < 0.74


def test_more_cases_catch_a_smaller_fall() -> None:
    few, many = report_with([5] * 10), report_with([5] * 60)
    fewer, more = (sensitivity(r, r, Policy()) for r in (few, many))
    assert fewer and more and more.points < fewer.points


def test_a_noisy_baseline_reports_its_false_alarms() -> None:
    noisy = report_with([5] * 50 + [4] * 5)
    seen = sensitivity(noisy, noisy, Policy())
    assert seen and seen.false_alarms == pytest.approx(block_rate(noisy, 0), abs=0.1)
    assert seen.false_alarms > 0.1


def test_no_limit_when_nothing_ordinary_can_fall_or_nothing_would_block() -> None:
    critical = report_with([5] * 4, critical=4)
    assert sensitivity(critical, critical, Policy()) is None
    ordinary = report_with([5] * 4)
    lax = Policy(min_pass_all_k=0, max_drop=1, max_case_drop=1.1)
    assert sensitivity(ordinary, ordinary, lax) is None
