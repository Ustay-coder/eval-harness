"""pass@k and pass^k, measured per case.

p**k assumes every case is equally hard. It is not: with half the cases at 100% and half
at 0%, p**5 says 3% while the true pass^5 is 50%. So each case is run n >= k times and
scored with the unbiased estimator C(c, k) / C(n, k), then averaged over cases.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from math import comb


def pass_all_k(successes: int, trials: int, k: int) -> float:
    """Chance that k runs of this case all succeed (pass^k)."""
    _check(successes, trials, k)
    return comb(successes, k) / comb(trials, k)


def pass_any_k(successes: int, trials: int, k: int) -> float:
    """Chance that at least one of k runs succeeds (pass@k)."""
    _check(successes, trials, k)
    return 1 - comb(trials - successes, k) / comb(trials, k)


def _check(successes: int, trials: int, k: int) -> None:
    if not (1 <= k <= trials and 0 <= successes <= trials):
        raise ValueError(f"need 1 <= k <= trials, got {successes=} {trials=} {k=}")


def drop_p_value(old: Sequence[tuple[int, int]], new: Sequence[tuple[int, int]]) -> float:
    """Chance of this few new passes if nothing changed. One (passes, trials) pair per case.

    If nothing changed, a case's passes fall among its old and new runs at random. Counting the
    ways within each case keeps a hard case from being compared with an easy one.
    """
    # ways[x]: how many splits give the new runs x failures in total. Failures, not passes, because
    # they are few, and a case with none then costs nothing.
    ways = [1]
    for (before, old_trials), (after, new_trials) in zip(old, new, strict=True):
        total = old_trials - before + new_trials - after
        if not total:
            continue  # one split only, so it scales nothing
        merged = [0] * (len(ways) + min(total, new_trials))
        for x in range(min(total, new_trials) + 1):
            here = comb(new_trials, x) * comb(old_trials, total - x)
            for i, count in enumerate(ways):
                merged[i + x] += count * here
        ways = merged
    observed = sum(trials - passes for passes, trials in new)
    return sum(ways[observed:]) / sum(ways)


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def bootstrap_interval(
    values: Sequence[float], *, resamples: int = 2000, seed: int = 0
) -> tuple[float, float]:
    """95% interval for the mean, resampling cases (runs of one case are not independent)."""
    rng = random.Random(seed)
    means = sorted(mean(rng.choices(values, k=len(values))) for _ in range(resamples))
    return means[int(0.025 * resamples)], means[int(0.975 * resamples) - 1]
