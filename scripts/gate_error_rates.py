"""How often the gate blocks an agent that did, or did not, get worse. By simulation.

Run from the repository root: python -m scripts.gate_error_rates
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Sequence
from typing import Any

from evalharness.gate import Policy, decide
from evalharness.golden import Case, load_cases
from evalharness.metrics import mean, pass_all_k
from examples.deskpilot.app import APP

K = 5
GATES = 1000

# Success rate of one run before and after, and the only bucket that changed (None: all).
SCENARIOS = {
    "unchanged 99%": (0.99, 0.99, None),
    "unchanged 98%": (0.98, 0.98, None),
    "unchanged 95%": (0.95, 0.95, None),
    "all 99% -> 95%": (0.99, 0.95, None),
    "all 99% -> 90%": (0.99, 0.90, None),
    "all 99% -> 80%": (0.99, 0.80, None),
    "5 cases 99% -> 70%": (0.99, 0.70, "invented_eta"),
}
RULES = ("critical", "min pass", "one case", "average")


def simulate(cases: Sequence[Case], success: Sequence[float], n: int,
             rng: random.Random) -> dict[str, Any]:
    """The parts of a report that decide() reads."""
    rows: dict[str, Any] = {
        case.id: {
            "critical": case.critical, "fingerprint": case.fingerprint, "scored": n,
            "passed": sum(rng.random() < p for _ in range(n)),
            "failures": [], "advisory": [], "errors": [],
        }
        for case, p in zip(cases, success, strict=True)
    }
    return {
        "trials": n, "k": K, "judge": None, "trusted_rubrics": [], "judged_rubrics": [],
        "summary": {"pass_all_k": mean([pass_all_k(r["passed"], n, K) for r in rows.values()])},
        "cases": rows,
    }


def rule_behind(failure: str) -> str:
    if failure.startswith("critical case"):
        return "critical"
    if failure.startswith("pass^"):
        return "min pass" if "is below" in failure else "average"
    return "one case"


def main() -> None:
    cases = load_cases(APP.data / "golden.jsonl", set(APP.tools), set(APP.rubrics))
    critical = sum(case.critical for case in cases)
    print(f"{len(cases)} cases ({critical} critical), k={K}, {GATES} gates per row.")
    print("Share of gates blocked, then the share in which each rule fired (they overlap).\n")
    print(f"{'agent':<20}{'n':>3}{'blocked':>9}" + "".join(f"{rule:>10}" for rule in RULES))
    for name, (before, after, bucket) in SCENARIOS.items():
        old = [before] * len(cases)
        new = [after if bucket in (None, case.bucket) else before for case in cases]
        for n in (5, 10):
            rng = random.Random(0)
            blocked = 0
            fired: Counter[str] = Counter()
            for _ in range(GATES):
                baseline = simulate(cases, old, n, rng)
                decision = decide(simulate(cases, new, n, rng), baseline, Policy())
                blocked += decision.exit_code == 1
                fired.update({rule_behind(failure) for failure in decision.failures})
            print(f"{name:<20}{n:>3}{blocked / GATES:>9.0%}"
                  + "".join(f"{fired[rule] / GATES:>10.0%}" for rule in RULES))


if __name__ == "__main__":
    main()
