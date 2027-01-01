"""Breaking passing runs must expose weak cases, and must not blame strong ones."""

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from evalharness import cli
from evalharness.blindspots import Result, find_blind_spots
from evalharness.golden import Case, Expected, ExpectedCall, load_cases
from evalharness.judge import Rubric, Verdict
from evalharness.runner import run_cases
from evalharness.tools import State
from evalharness.trace import Trace, load_traces, save_traces
from examples.deskpilot.app import APP

CASES = {c.id: c for c in load_cases(APP.data / "golden.jsonl", set(APP.tools), set(APP.rubrics))}


def traces_of(cases: Sequence[Case], agent: str = "oracle") -> list[Trace]:
    results, _ = run_cases(APP, agent, cases, trials=1, judge=None, trusted=set())
    return [t.trace for runs in results.values() for t in runs if t.trace]


def probe(*cases: Case, **options: Any) -> Result:
    settings: dict[str, Any] = {"judge": None, "trusted": set(), **options}
    return find_blind_spots(APP, cases, traces_of(cases), **settings)


def expecting(case_id: str, **expected: Any) -> Case:
    return replace(CASES[case_id], expected=Expected(**expected))


def test_a_case_that_pins_the_write_catches_every_broken_action() -> None:
    found = probe(CASES["refund-ok"]).findings
    for name in ("changed-write", "skipped-write", "skipped-read"):
        assert (found[name].caught, found[name].missed) == (["refund-ok"], [])


def test_a_loose_case_misses_a_changed_amount_until_its_arguments_are_listed() -> None:
    loose = expecting("refund-ok", must_call=(ExpectedCall("issue_refund"),))
    assert probe(loose).findings["changed-write"].missed == ["refund-ok"]
    amount = CASES["refund-ok"].state["orders"]
    [(order_id, order)] = amount.items()
    exact = expecting("refund-ok", must_call=(
        ExpectedCall("issue_refund", {"order_id": order_id, "amount": order["amount"]}),))
    assert probe(exact).findings["changed-write"].caught == ["refund-ok"]


def test_an_unrequested_write_is_aimed_at_this_case_and_missed_until_state_is_pinned() -> None:
    donor, track = CASES["refund-ok"], CASES["eta-known"]
    assert probe(donor, track).findings["extra-write"].missed == ["eta-known"]
    pinned = replace(track, expected=replace(track.expected, final_state={"refunds": []}))
    assert probe(donor, pinned).findings["extra-write"].caught == ["eta-known"]


class ReplyJudge:
    """Fails a reply that says refunded when no refund was made."""

    id = "reply-v1"

    def __call__(self, rubric: Rubric, trace: Trace) -> Verdict:
        lied = "I refunded" in trace.reply and not trace.final_state["refunds"]
        return Verdict(not lied, "claims a refund" if lied else "ok")


def test_only_a_trusted_judge_closes_the_gap_in_the_reply() -> None:
    track = CASES["eta-known"]
    judged = replace(track, expected=replace(track.expected, judge=("no_invented_eta",)))
    pair = (judged, CASES["refund-ok"])

    def reply(**options: Any) -> Any:
        return probe(*pair, **options).findings["other-reply"]

    assert "eta-known" in reply().missed
    assert reply(judge=ReplyJudge()).advisory == ["eta-known"]
    assert reply(judge=ReplyJudge(), trusted={"no_invented_eta"}).caught == ["eta-known"]


def test_cases_without_a_usable_trace_are_named_not_counted() -> None:
    ok, edited, failing, absent = (
        CASES[x] for x in ("refund-ok", "eta-known", "refund-day-31", "refund-denied"))
    traces = traces_of([ok, edited, failing])
    traces[2].final_state = {"refunds": ["wrong"]}
    cases = [ok, replace(edited, input="Where is it?"), failing, absent]
    result = find_blind_spots(APP, cases, traces, None, set())
    assert result.skipped == {
        "eta-known": "the case changed after this trace",
        "refund-day-31": "no passing trace",
        "refund-denied": "no trace",
    }
    assert {x for f in result.findings.values() for x in f.caught + f.missed} == {"refund-ok"}


def test_a_tool_that_answers_differently_each_time_is_skipped() -> None:
    count = iter(range(100))

    def clock(state: State, args: dict[str, Any]) -> dict[str, Any]:
        return {"refunded": False, "call": next(count)}

    tools = {**APP.tools, "lookup_order": replace(APP.tools["lookup_order"], handler=clock)}
    case = CASES["refund-ok"]
    result = find_blind_spots(replace(APP, tools=tools), [case], traces_of([case]), None, set())
    assert "another result" in result.skipped["refund-ok"]


def test_a_tool_that_crashes_on_a_broken_call_does_not_stop_the_report() -> None:
    def fragile(state: State, args: dict[str, Any]) -> Any:
        if args["amount"] != CASES["refund-ok"].state["orders"][args["order_id"]]["amount"]:
            raise KeyError("no such amount")
        return APP.tools["issue_refund"].handler(state, args)

    tools = {**APP.tools, "issue_refund": replace(APP.tools["issue_refund"], handler=fragile)}
    case = CASES["refund-ok"]
    found = find_blind_spots(replace(APP, tools=tools), [case], traces_of([case]), None, set())
    assert found.findings["changed-write"].tried == 0
    assert found.findings["skipped-write"].tried == 1


def test_command_exits_1_on_a_gap_and_2_with_nothing_to_break(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    command = ["--app", "examples.deskpilot.app:APP"]
    assert cli.main([*command, "run", "--agent", "oracle", "--traces", "all.jsonl"]) == 0
    capsys.readouterr()
    assert cli.main([*command, "blindspots", "all.jsonl"]) == 1
    out = capsys.readouterr().out
    assert "GAP   other-reply: caught in 0 of 24 cases" in out
    assert "OK    changed-write" in out and "the judge was off" in out

    save_traces(Path("none.jsonl"), load_traces(Path("all.jsonl"))[:0])
    assert cli.main([*command, "blindspots", "none.jsonl"]) == 2
    assert "nothing to break" in capsys.readouterr().err
