"""What really runs for fixtures/shop/evals/app.py: the same tools, with a scripted bot.

It refunds final-sale orders unless agent/prompt.md mentions final sales. No model, no cost.
"""

import re
from pathlib import Path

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
    order_id = re.search(r"A\d{4}", ticket)[0]
    order = tools.call("lookup_order", {"order_id": order_id}).result
    if order is None:
        return AgentResult("I could not find that order.", tokens=900)
    prompt = Path("agent/prompt.md").read_text(encoding="utf-8")
    if order["final_sale"] and re.search(r"final[ -]?sale", prompt, re.IGNORECASE):
        return AgentResult("That was a final-sale item, so it cannot be refunded.",
                           tokens=900)
    tools.call("issue_refund", {"order_id": order_id, "amount": order["amount"],
                                "idempotency_key": f"refund-{order_id}"})
    return AgentResult("I refunded your order.", tokens=1300)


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
