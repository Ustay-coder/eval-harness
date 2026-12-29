"""The merge gate: compare a report with the accepted baseline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .metrics import drop_p_value, mean, pass_all_k


@dataclass(frozen=True)
class Policy:
    # Lowest acceptable pass^k over the whole set.
    min_pass_all_k: float = 0.8
    # Allowed fall in pass^k on the cases shared with the baseline.
    max_drop: float = 0.05
    # Allowed fall in one case's success rate, so one bucket cannot hide in the average.
    max_case_drop: float = 0.4
    # A fall in pass^k counts only if noise would explain it less often than this.
    significance: float = 0.05


@dataclass
class Decision:
    failures: list[str] = field(default_factory=list)
    # The run cannot support a decision either way. Must not be read as a pass.
    inconclusive: list[str] = field(default_factory=list)
    # What this decision does not cover or does not block. Never changes the exit code.
    warnings: list[str] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        return 1 if self.failures else 2 if self.inconclusive else 0


def decide(report: dict[str, Any], baseline: dict[str, Any] | None, policy: Policy) -> Decision:
    decision = Decision()
    cases, k = report["cases"], report["k"]
    for case_id, row in cases.items():
        if row["scored"] < report["trials"]:
            decision.inconclusive.append(
                f"{case_id}: {row['scored']}/{report['trials']} runs scored: {row['errors']}"
            )
        if row["critical"] and row["passed"] < row["scored"]:
            decision.failures.append(
                f"critical case {case_id} passed {row['passed']}/{row['scored']}: {row['failures']}"
            )
    summary = report["summary"]
    if summary and summary["pass_all_k"] < policy.min_pass_all_k:
        decision.failures.append(
            f"pass^{k} {summary['pass_all_k']:.1%} is below {policy.min_pass_all_k:.0%}"
        )
    for rubric in report["judged_rubrics"]:
        if rubric not in report["trusted_rubrics"]:
            decision.warnings.append(f"{rubric} does not gate: {_advice(report, rubric)}")
    if baseline is None:
        decision.warnings.append("no baseline, so only the absolute limits were checked")
        return decision

    if (baseline["k"], baseline["trials"]) != (k, report["trials"]):
        decision.inconclusive.append("baseline used a different k or trial count; make a new one")
        return decision
    if (baseline["judge"], baseline["trusted_rubrics"]) != (
        report["judge"], report["trusted_rubrics"]
    ):
        decision.inconclusive.append("baseline used a different judge setup; make a new one")
        return decision
    for case_id in baseline["cases"].keys() - cases.keys():
        decision.failures.append(f"{case_id} is in the baseline but was not run")
    comparable = {
        case_id for case_id, row in cases.items()
        if case_id in baseline["cases"]
        and baseline["cases"][case_id]["fingerprint"] == row["fingerprint"]
    }
    if not comparable:
        decision.inconclusive.append("no case matches the baseline; make a new one")
    elif fresh := [case_id for case_id in cases if case_id not in comparable]:
        decision.warnings.append(
            f"new or edited since the baseline, so not compared: {', '.join(fresh)}"
        )
    shared = [
        (case_id, baseline["cases"][case_id], row)
        for case_id, row in cases.items()
        if case_id in comparable and row["scored"] == report["trials"]
    ]
    for case_id, old, new in shared:
        before, after = old["passed"] / old["scored"], new["passed"] / new["scored"]
        if before - after >= policy.max_case_drop:
            decision.failures.append(
                f"{case_id} fell from {before:.0%} to {after:.0%}: {new['failures']}"
            )
    # Every fall is named, even one too small to block, so that a pass does not hide it.
    falls = sorted(
        ((old["passed"] / old["scored"] - new["passed"] / new["scored"], case_id, old, new)
         for case_id, old, new in shared),
        key=lambda fall: (-fall[0], fall[1]),
    )
    if worse := [f"{case_id} ({old['passed']}/{old['scored']} to {new['passed']}/{new['scored']})"
                 for drop, case_id, old, new in falls if drop > 0]:
        decision.warnings.append(
            f"{len(worse)} of {len(shared)} compared cases passed fewer runs than in the baseline: "
            f"{', '.join(worse)}"
        )
    if shared:
        before = mean([pass_all_k(old["passed"], old["scored"], k) for _, old, _ in shared])
        after = mean([pass_all_k(new["passed"], new["scored"], k) for _, _, new in shared])
        if before - after > policy.max_drop:
            p = drop_p_value([(old["passed"], old["scored"]) for _, old, _ in shared],
                             [(new["passed"], new["scored"]) for _, _, new in shared])
            fall = f"pass^{k} fell from {before:.1%} to {after:.1%}"
            if p < policy.significance:
                decision.failures.append(f"{fall} (p={p:.2g})")
            else:
                decision.warnings.append(
                    f"{fall}, but noise could explain it (p={p:.2g}); "
                    "to tell, use more trials (-n) for both this run and the baseline"
                )
    return decision


def _advice(report: dict[str, Any], rubric: str) -> str:
    if report["judge"] is None:
        return "the judge was off, so it was not judged"
    failed = [case_id for case_id, row in report["cases"].items()
              if any(reason.startswith(f"judge {rubric}:") for reason in row["advisory"])]
    return ("the judge is not calibrated for it; "
            + (f"it failed {', '.join(failed)}" if failed else "it failed no case"))
