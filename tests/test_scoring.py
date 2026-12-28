import itertools
from dataclasses import replace
from typing import Any

import pytest

from evalharness.app import AgentResult, App
from evalharness.gate import Policy, decide
from evalharness.golden import Case, load_cases
from evalharness.judge import Judge, Rubric, Verdict, calibrate, save_calibrations, trusted_rubrics
from evalharness.metrics import drop_p_value, pass_all_k, pass_any_k
from evalharness.runner import build_report, run_cases
from evalharness.tools import Toolbox
from evalharness.trace import Trace
from examples.deskpilot.app import APP, RUBRICS

CASES = load_cases(APP.data / "golden.jsonl", set(APP.tools), set(RUBRICS))
RUBRIC = RUBRICS["no_invented_eta"]


class FixedJudge:
    def __init__(self, passed: bool, name: str = "fixed") -> None:
        self.id = name
        self._passed = passed
        self.calls = 0

    def __call__(self, rubric: Rubric, trace: Trace) -> Verdict:
        self.calls += 1
        return Verdict(self._passed, "because")


def report_for(agent: str, app: App = APP, cases: list[Case] = CASES, trials: int = 5, k: int = 5,
               judge: Judge | None = None, trusted: frozenset[str] = frozenset(),
               budget: int | None = None) -> dict[str, Any]:
    results, tokens = run_cases(app, agent, cases, trials=trials, judge=judge,
                                trusted=set(trusted), token_budget=budget, workers=1)
    return build_report(agent, cases, results, trials=trials, k=k, judge=judge,
                        trusted=set(trusted), tokens=tokens)


@pytest.mark.parametrize("successes", range(6))
def test_estimators_match_counting_every_choice_of_runs(successes: int) -> None:
    runs = [True] * successes + [False] * (5 - successes)
    picks = list(itertools.combinations(runs, 3))
    assert pass_all_k(successes, 5, 3) == pytest.approx(sum(map(all, picks)) / len(picks))
    assert pass_any_k(successes, 5, 3) == pytest.approx(sum(map(any, picks)) / len(picks))


def test_drop_p_value_matches_counting_every_split_of_runs() -> None:
    # (passes, trials) per case. The trial counts differ on purpose.
    old, new = [(3, 3), (3, 4)], [(1, 2), (1, 3)]
    splits = []
    for (a, n), (b, m) in zip(old, new, strict=True):
        runs = [1] * (a + b) + [0] * (n + m - a - b)
        splits.append([sum(pick) for pick in itertools.combinations(runs, m)])
    totals = [sum(split) for split in itertools.product(*splits)]
    expected = sum(total <= 2 for total in totals) / len(totals)
    assert 0 < expected < 1
    assert drop_p_value(old, new) == pytest.approx(expected)


def test_oracle_passes_and_null_agent_fails_every_case() -> None:
    oracle, null = report_for("oracle"), report_for("null")
    assert all(row["passed"] == 5 for row in oracle["cases"].values())
    assert all(row["passed"] == 0 for row in null["cases"].values())


def test_gate_accepts_the_same_agent_and_catches_a_returning_failure() -> None:
    baseline = report_for("sim-fixed")
    assert decide(baseline, baseline, Policy()).exit_code == 0
    decision = decide(report_for("sim-regressed"), baseline, Policy())
    assert decision.exit_code == 1
    assert any("final-sale" in reason for reason in decision.failures)


def test_gate_catches_one_bad_case_that_the_average_hides() -> None:
    baseline = report_for("oracle")
    report = report_for("oracle")
    report["cases"]["id-space"]["passed"] = 2
    decision = decide(report, baseline, Policy(max_drop=1.0))
    assert [r.split()[0] for r in decision.failures] == ["id-space"]


def test_gate_fails_when_a_baseline_case_was_not_run() -> None:
    decision = decide(report_for("oracle", cases=CASES[1:]), report_for("oracle"), Policy())
    assert decision.failures == [f"{CASES[0].id} is in the baseline but was not run"]


def lose_one_run_in(report: dict[str, Any], count: int) -> dict[str, Any]:
    ordinary = [row for row in report["cases"].values() if not row["critical"]]
    for row in ordinary[:count]:
        row["passed"] -= 1
    return report


def test_gate_ignores_a_fall_that_noise_explains_and_blocks_a_broad_one() -> None:
    baseline = report_for("oracle")
    # Two unlucky runs out of 120 already take pass^5 from 100% to 92%.
    unlucky = decide(lose_one_run_in(report_for("oracle"), 2), baseline, Policy())
    assert (unlucky.failures, unlucky.exit_code) == ([], 0)
    [warning] = [w for w in unlucky.warnings if w.startswith("pass^5")]
    assert "p=0.25" in warning and "-n" in warning
    # No single case falls far enough for the per-case rule here.
    broad = decide(lose_one_run_in(report_for("oracle"), 10), baseline, Policy())
    assert broad.exit_code == 1
    assert [reason.split(" fell")[0] for reason in broad.failures] == ["pass^5"]


def test_gate_names_every_case_that_got_worse_without_blocking() -> None:
    baseline, report = report_for("oracle"), report_for("oracle")
    small, big = [i for i, row in report["cases"].items() if not row["critical"]][:2]
    report["cases"][small]["passed"] = 4
    # One lost run moves pass^5 by less than max_drop, so no other line mentions it.
    decision = decide(report, baseline, Policy())
    assert (decision.failures, decision.exit_code) == ([], 0)
    assert [w for w in decision.warnings if "fewer runs" in w] == [
        f"1 of {len(CASES)} compared cases passed fewer runs than in the baseline: "
        f"{small} (5/5 to 4/5)"
    ]
    report["cases"][big]["passed"] = 2
    [warning] = [w for w in decide(report, baseline, Policy()).warnings if "fewer runs" in w]
    assert warning.startswith("2 of ")
    assert warning.endswith(f": {big} (5/5 to 2/5), {small} (5/5 to 4/5)")
    # A case that got better is not listed.
    improved = decide(baseline, report, Policy(min_pass_all_k=0))
    assert not any("fewer runs" in w for w in improved.warnings)


def test_gate_is_undecided_when_no_case_matches_the_baseline() -> None:
    edited = [replace(case, input=case.input + "!") for case in CASES]
    decision = decide(report_for("oracle", cases=edited), report_for("oracle"), Policy())
    assert (decision.failures, decision.exit_code) == ([], 2)


def test_gate_names_the_cases_it_could_not_compare() -> None:
    edited = [CASES[0], replace(CASES[1], input=CASES[1].input + "!"), CASES[2]]
    decision = decide(report_for("oracle", cases=edited), report_for("oracle", cases=CASES[:2]),
                      Policy())
    assert decision.exit_code == 0
    [warning] = decision.warnings
    assert CASES[1].id in warning and CASES[2].id in warning and CASES[0].id not in warning


def test_edited_case_is_not_compared_with_its_old_score() -> None:
    baseline = report_for("oracle", cases=CASES[:2])
    edited = [CASES[0], replace(CASES[1], input="changed", critical=False)]
    report = report_for("null", cases=edited)
    decision = decide(report, baseline, Policy(min_pass_all_k=0))
    assert not any(edited[1].id in reason for reason in decision.failures)


def test_crashes_are_undecided_not_failed_or_passed() -> None:
    def broken(ticket: str, tools: Toolbox, seed: int) -> AgentResult:
        raise ConnectionError("api down")

    report = report_for("broken", app=replace(APP, agents={"broken": lambda: broken}))
    assert report["summary"] is None
    decision = decide(report, report_for("oracle"), Policy())
    assert (decision.failures, decision.exit_code) == ([], 2)


def test_token_budget_stops_new_runs_and_leaves_the_gate_undecided() -> None:
    def costly(ticket: str, tools: Toolbox, seed: int) -> AgentResult:
        return AgentResult("hi", tokens=100)

    report = report_for("costly", app=replace(APP, agents={"costly": lambda: costly}),
                        cases=CASES[:1], budget=250)
    assert report["tokens"] == 300
    assert report["cases"][CASES[0].id]["scored"] == 3
    assert report["summary"] is None


def test_judge_gates_only_when_trusted_and_only_after_code_passes() -> None:
    case = [c for c in CASES if c.id == "eta-unknown"]
    judge = FixedJudge(passed=False)
    advisory = report_for("oracle", cases=case, judge=judge)["cases"]["eta-unknown"]
    assert (advisory["passed"], len(advisory["advisory"])) == (5, 1)
    trusted = frozenset({"no_invented_eta"})
    assert report_for("oracle", cases=case, judge=judge, trusted=trusted)["cases"][
        "eta-unknown"]["passed"] == 0
    judge.calls = 0
    report_for("null", cases=case, judge=judge, trusted=trusted)
    assert judge.calls == 0


def test_calibration_is_void_after_a_rubric_or_judge_change(tmp_path: Any) -> None:
    from evalharness.judge import Label

    class Perfect(FixedJudge):
        def __call__(self, rubric: Rubric, trace: Trace) -> Verdict:
            return Verdict(trace.reply == "good", "")

    labels = [Label(Trace(id=str(i), input="", reply="good" if i % 2 else "bad"),
                    RUBRIC.name, bool(i % 2)) for i in range(30)]
    judge = Perfect(True)
    result = calibrate(judge, RUBRIC, labels)
    assert result.trusted
    assert not calibrate(judge, RUBRIC, labels[:20]).trusted
    # Passing everything agrees with half the labels but misses every failure.
    assert not calibrate(FixedJudge(True), RUBRIC, labels).trusted

    path = tmp_path / "calibration.json"
    save_calibrations(path, [result])
    assert trusted_rubrics(path, judge, RUBRICS) == {RUBRIC.name}
    assert trusted_rubrics(path, Perfect(True, "other"), RUBRICS) == set()
    changed = {RUBRIC.name: replace(RUBRIC, fail_if="Something else?")}
    assert trusted_rubrics(path, judge, changed) == set()
