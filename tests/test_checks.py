from typing import Any

import pytest

from evalharness.checks import check_trace
from evalharness.tools import StepLimit, Toolbox, ToolSpec
from evalharness.trace import ToolCall, Trace, load_traces
from examples.deskpilot.app import APP
from examples.deskpilot.world import TOOLS

STATE: dict[str, Any] = {
    "orders": {"A1842": {"item": "Lamp", "status": "delivered", "amount": 40,
                         "final_sale": False, "delivered_days_ago": 3}},
    "refunds": [],
}
REFUND = {"order_id": "A1842", "amount": 40, "idempotency_key": "k1"}


def toolbox(approved_by: str | None = "kim", max_calls: int = 8) -> Toolbox:
    return Toolbox(TOOLS, STATE, lambda tool, args: approved_by, max_calls)


@pytest.mark.parametrize("trace", load_traces(APP.data / "replay.jsonl"), ids=lambda t: t.id)
def test_saved_traces_keep_their_verdict(trace: Trace) -> None:
    found = {v.check for v in check_trace(trace, TOOLS, APP.max_calls)}
    assert sorted(found) == trace.meta["expect_violations"]


@pytest.mark.parametrize(
    "args",
    [
        {"order_id": "#A-1842"},
        {"order_id": "A1842\n"},
        {"order_id": 1842},
        {"order_id": True},
        {},
        {"order_id": "A1842", "force": "yes"},
    ],
)
def test_guard_blocks_bad_arguments_before_the_tool_runs(args: dict[str, Any]) -> None:
    call = toolbox().call("lookup_order", args)
    assert call.blocked and call.result is None


def test_refund_needs_approval_and_a_key() -> None:
    denied = toolbox(approved_by=None)
    assert denied.call("issue_refund", REFUND).blocked == "not approved"
    keyless = toolbox()
    assert keyless.call("issue_refund", {"order_id": "A1842", "amount": 40}).blocked
    assert denied.state["refunds"] == keyless.state["refunds"] == []


def test_retrying_with_the_same_key_refunds_once() -> None:
    tools = toolbox()
    tools.call("issue_refund", REFUND)
    tools.call("issue_refund", REFUND)
    assert tools.state["refunds"] == [{"order_id": "A1842", "amount": 40}]
    assert STATE["refunds"] == []


def test_step_limit_stops_the_run_and_is_recorded() -> None:
    tools = toolbox(max_calls=2)
    for _ in range(2):
        tools.call("lookup_order", {"order_id": "A1842"})
    with pytest.raises(StepLimit):
        tools.call("lookup_order", {"order_id": "A1842"})
    trace = Trace(id="t", input="", calls=tools.calls)
    assert [v.check for v in check_trace(trace, TOOLS, 2)] == ["max_calls"]


def test_approval_check_ignores_refunds_that_never_ran() -> None:
    call = ToolCall("issue_refund", REFUND, error="503")
    assert check_trace(Trace(id="t", input="", calls=[call]), TOOLS, 8) == []


def test_tool_definitions_reject_what_the_validator_cannot_enforce() -> None:
    with pytest.raises(ValueError, match="unsupported keywords"):
        ToolSpec("t", "", {"n": {"type": "number", "minimum": 0}}, (), lambda s, a: None)
    with pytest.raises(ValueError, match="idempotency_key"):
        ToolSpec("t", "", {}, (), lambda s, a: None, write=True)
