"""The closed loop, end to end through the command line."""

import json
import shutil
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from evalharness import cli
from evalharness.trace import load_traces, read_jsonl, save_traces, write_jsonl
from examples.deskpilot.app import APP


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    data = tmp_path / "data"
    shutil.copytree(APP.data, data)
    monkeypatch.setattr(cli, "load_app", lambda target: replace(APP, data=data))
    monkeypatch.chdir(tmp_path)
    return lambda *args: cli.main(["--app", "x", *args])


def test_a_production_failure_becomes_a_case_that_blocks_the_next_release(
    run: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    golden = tmp_path / "data/golden.jsonl"
    # Start from a set that has never seen a final-sale failure.
    write_jsonl(golden, [r for r in read_jsonl(golden) if not r["id"].startswith("final-sale")])
    assert run("run", "--agent", "sim-regressed") == 0
    assert run("accept") == 0
    assert run("gate") == 0  # the bug ships

    # Production: the same agent meets a final-sale order, and the customer complains.
    prod = tmp_path / "prod.jsonl"
    full = tmp_path / "full.jsonl"
    shutil.copy(APP.data / "golden.jsonl", full)
    run("run", "--agent", "sim-regressed", "--golden", str(full), "--traces", str(prod),
        "--out", "out/prod.json")
    traces = load_traces(prod)
    bad = next(t for t in traces if t.id.startswith("final-sale") and t.final_state["refunds"])
    bad.meta["feedback"] = "thumbs_down"
    save_traces(prod, traces)

    assert run("sample", str(prod), "--random", "0", "--out", "notes.jsonl") == 0
    queue = {n["trace_id"]: n for n in read_jsonl(Path("notes.jsonl"))}
    assert queue[bad.id]["why"] == "thumbs_down"
    assert {n["why"] for n in queue.values()} == {"thumbs_down", "approval_rejected"}
    notes = [queue[bad.id]]
    notes[0].update(note="refunded a final-sale item", bucket="wrong_refund_policy")
    write_jsonl(Path("notes.jsonl"), notes)
    capsys.readouterr()
    assert run("buckets", "notes.jsonl") == 0
    assert capsys.readouterr().out.split() == ["1", "wrong_refund_policy"]

    promote = ["promote", str(prod), bad.id, "--case-id", "prod-1", "--bucket",
               "wrong_refund_policy", "--critical", "--expected"]
    # An expectation the bad run already meets proves nothing, so it is refused.
    assert run(*promote, json.dumps({"must_call": [{"tool": "lookup_order"}]})) == 2
    assert run(*promote, json.dumps({"must_not_call": ["issue_refund"],
                                     "final_state": {"refunds": []}})) == 0
    assert run(*promote, json.dumps({"final_state": {"refunds": []}})) == 2  # id already used

    run("run", "--agent", "sim-regressed")
    assert run("gate") == 1
    run("run", "--agent", "sim-fixed")
    assert run("gate") == 0


def test_monitor_alerts_on_a_retry_spike(run: Any) -> None:
    run("run", "--agent", "sim-legacy", "--traces", "now.jsonl")
    run("run", "--agent", "oracle", "--traces", "before.jsonl")
    assert run("monitor", "now.jsonl", "--previous", "before.jsonl") == 1
    assert run("monitor", "before.jsonl", "--previous", "before.jsonl") == 0


def test_golden_set_rejects_cases_that_cannot_fail(run: Any, tmp_path: Path) -> None:
    golden = tmp_path / "data/golden.jsonl"
    row = {**read_jsonl(golden)[0], "id": "weak", "expected": {"must_not_call": ["issue_refund"]}}
    write_jsonl(golden, [*read_jsonl(golden), row])
    assert run("run", "--agent", "oracle") == 2


def test_word_list_judge_does_not_earn_gating_power(run: Any) -> None:
    assert run("calibrate", "--judge", "keyword") == 1


def test_gate_without_a_baseline_must_be_asked_for(
    run: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    run("run", "--agent", "sim-fixed")
    assert run("gate", "--baseline", "nope.json") == 2
    message = capsys.readouterr().err
    assert "evalharness accept" in message and "--no-baseline" in message
    assert run("gate", "--no-baseline") == 0
    assert "WARN  no baseline" in capsys.readouterr().out
    with pytest.raises(SystemExit) as stopped:
        run("gate", "--no-baseline", "--baseline", "nope.json")
    assert stopped.value.code == 2


def test_gate_states_its_limit_only_when_it_compared_and_passed(
    run: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    def notes(*args: str) -> list[str]:
        capsys.readouterr()
        run("gate", *args)
        return [x for x in capsys.readouterr().out.splitlines() if x.startswith("NOTE")]

    run("run", "--agent", "sim-fixed", "--judge", "keyword")
    [note] = notes()
    assert "about 8 points" in note and "80% of the time;" in note
    assert notes("--no-baseline") == []
    run("run", "--agent", "sim-regressed", "--judge", "keyword")
    assert notes() == []


def test_gate_says_which_rubric_did_not_count(
    run: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    def warnings() -> list[str]:
        capsys.readouterr()
        assert run("gate") == 0
        return [x for x in capsys.readouterr().out.splitlines() if x.startswith("WARN")]

    run("run", "--agent", "sim-fixed", "--judge", "keyword")
    [warning] = warnings()
    assert "no_invented_eta" in warning and "eta-not-shipped" in warning

    run("run", "--agent", "sim-fixed")
    assert run("accept") == 0
    [warning] = warnings()
    assert "no_invented_eta" in warning and "not judged" in warning


@pytest.mark.parametrize(("source", "message"), [
    ("x = undefined_name", "NameError: name 'undefined_name' is not defined"),
    ("OTHER = 1", "module broken_app has no attribute APP"),
])
def test_an_app_that_does_not_load_is_undecided_not_failed(
    source: str, message: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "broken_app.py").write_text(source, encoding="utf-8")
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.delitem(sys.modules, "broken_app", raising=False)
    assert cli.main(["--app", "broken_app:APP", "gate"]) == 2
    assert f"error: {message}" in capsys.readouterr().err


@pytest.mark.parametrize("command", [
    ["run", "--agent", "nosuch"],
    ["run", "--agent", "sim-fixed", "--judge", "nosuch"],
    ["calibrate", "--judge", "nosuch"],
])
def test_an_unknown_name_lists_the_known_ones(
    command: list[str], capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["--app", "examples.deskpilot.app:APP", *command]) == 2
    error = capsys.readouterr().err
    assert "'nosuch'" in error
    assert ("sim-fixed" if command[-2] == "--agent" else "keyword") in error
