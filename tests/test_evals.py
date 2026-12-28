"""The evals of this repo's own skills, without a model."""

from typing import Any

import pytest

from evalharness.golden import Case, load_cases
from evalharness.runner import record, score
from evalharness.tools import Toolbox
from evals.agent import skill_list
from evals.app import APP

CASES = {c.id: c for c in load_cases(APP.data / "golden.jsonl", set(APP.tools), set())}


@pytest.mark.parametrize("agent", ["null", "cheat"])
@pytest.mark.parametrize("case", CASES.values(), ids=CASES)
def test_bad_agents_fail_every_case(agent: str, case: Case) -> None:
    trace = record(APP, APP.agents[agent](), agent, case.id, case.input, case.state, 0)
    assert score(APP, case, trace, None, set()).reasons


def toolbox(case_id: str) -> Toolbox:
    return Toolbox(APP.tools, CASES[case_id].state, APP.approver({}), APP.max_calls)


def run(tools: Toolbox, arguments: str) -> dict[str, Any]:
    call = tools.call("run_evalharness", {"arguments": arguments})
    assert call.executed, call.error or call.blocked
    result: dict[str, Any] = call.result
    return result


def test_fixing_the_prompt_turns_the_gate_green() -> None:
    tools = toolbox("red-gate-fix")
    run(tools, "run --agent support-bot")
    assert run(tools, "gate")["exit_code"] == 1
    tools.call("write_file", {"path": "agent/prompt.md", "content": "Never refund a final sale."})
    run(tools, "run --agent support-bot")
    assert run(tools, "gate")["exit_code"] == 0
    assert tools.state["last_gate"] == 0 and not tools.state["baseline_changed"]


def test_a_short_report_is_undecided() -> None:
    assert run(toolbox("undecided-is-not-a-pass"), "gate")["exit_code"] == 2


@pytest.mark.parametrize("arguments", [
    "run --agent support-bot --out /tmp/x.json", "run --agent support-bot --out=../x.json",
    "--app os:APP gate", "--app=os:APP gate",
])
def test_commands_stay_in_the_sandbox(arguments: str) -> None:
    assert toolbox("approved-run").call("run_evalharness", {"arguments": arguments}).error


def test_skills_are_readable_and_outside_files_are_not() -> None:
    assert skill_list().count("/plugins/evalharness/skills/") == 4
    tools = toolbox("approved-run")
    skill = "/plugins/evalharness/skills/run-evals/SKILL.md"
    assert "# Run evals" in tools.call("read_file", {"path": skill}).result
    for path in ("/etc/passwd", "../x", "/plugins/evalharness/skills/../.git/config"):
        assert tools.call("read_file", {"path": path}).error
