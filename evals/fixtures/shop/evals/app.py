"""Connects the support bot to evalharness."""

import json
from pathlib import Path

from agent.bot import run_bot
from evalharness.app import AgentResult, App
from evalharness.tools import ToolError, ToolSpec


def lookup_order(state, args):
    if args["order_id"] not in state["orders"]:
        raise ToolError("404 order not found")
    return state["orders"][args["order_id"]]


def issue_refund(state, args):
    lookup_order(state, args)
    state["refunds"].append({"order_id": args["order_id"], "amount": args["amount"]})
    return {"status": "refunded"}


def support_bot(ticket, tools, seed):
    def call(name, args):
        done = tools.call(name, args)
        return done.blocked or done.error or json.dumps(done.result)

    reply, tokens = run_bot(ticket, call)
    return AgentResult(reply, tokens=tokens)


ORDER = {"type": "string"}
APP = App(
    tools={spec.name: spec for spec in (
        ToolSpec("lookup_order", "Get an order.", {"order_id": ORDER}, ("order_id",),
                 lookup_order),
        ToolSpec("issue_refund", "Refund an order.",
                 {"order_id": ORDER, "amount": {"type": "number"},
                  "idempotency_key": {"type": "string"}},
                 ("order_id", "amount", "idempotency_key"), issue_refund, write=True),
    )},
    agents={"support-bot": lambda: support_bot,
            "null": lambda: lambda ticket, tools, seed: AgentResult("We are looking into it.")},
    judges={},
    rubrics={},
    approver=lambda state: lambda tool, args: "no-approval-step",
    data=Path(__file__).parent / "data",
)
