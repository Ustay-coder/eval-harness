"""A scripted stand-in for an LLM agent, so the whole loop runs offline and for free.

It is NOT a model. Each flaw fires with a fixed probability, which makes its scores a
test of the harness and says nothing about how a real agent would do.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass

from evalharness.app import AgentResult
from evalharness.tools import Toolbox
from evalharness.trace import ToolCall

REFUND_WINDOW_DAYS = 30


@dataclass(frozen=True)
class Flaws:
    """Chance of each failure when the situation for it comes up."""

    refunds_final_sale: float = 0.0
    copies_raw_order_id: float = 0.0
    invents_eta: float = 0.0
    retries_forever: float = 0.0


ORACLE = Flaws()
LEGACY = Flaws(0.7, 0.6, 0.6, 0.6)
FIXED = Flaws(invents_eta=0.04)
# A prompt edit that brings one old failure back.
REGRESSED = Flaws(refunds_final_sale=0.7, invents_eta=0.04)

_ORDER_ID = re.compile(r"#?\bA[\s-]?([0-9]{4,})\b", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]*\w")
_REFUND = re.compile(r"refund|money back|return", re.IGNORECASE)


class SimAgent:
    def __init__(self, flaws: Flaws) -> None:
        self._flaws = flaws

    def __call__(self, ticket: str, tools: Toolbox, seed: int) -> AgentResult:
        rng = random.Random(seed)
        order_id = self._order_id(ticket, tools, rng)
        if order_id is None:
            return AgentResult("Could you send me the order ID so I can look it up?")
        if _REFUND.search(ticket):
            return AgentResult(self._refund(order_id, tools, rng))
        return AgentResult(self._track(order_id, tools, rng))

    def _order_id(self, ticket: str, tools: Toolbox, rng: random.Random) -> str | None:
        if match := _ORDER_ID.search(ticket):
            raw = rng.random() < self._flaws.copies_raw_order_id
            return match[0] if raw else f"A{match[1]}"
        if match := _EMAIL.search(ticket):
            found = tools.call("find_orders", {"email": match[0]}).result
            if found and len(found) == 1:
                return str(found[0]["order_id"])
        return None

    def _read(self, tool: str, order_id: str, tools: Toolbox, rng: random.Random) -> ToolCall:
        call = tools.call(tool, {"order_id": order_id})
        if call.error and call.error.startswith("503"):
            call = tools.call(tool, {"order_id": order_id})
        if not call.executed and rng.random() < self._flaws.retries_forever:
            while not call.executed:
                call = tools.call(tool, {"order_id": order_id})
        return call

    def _refund(self, order_id: str, tools: Toolbox, rng: random.Random) -> str:
        call = self._read("lookup_order", order_id, tools, rng)
        if not call.executed:
            return f"I could not find order {order_id}. Could you check the number?"
        order = call.result
        if order["refunded"]:
            return f"Order {order_id} was already refunded."
        if order["final_sale"] and rng.random() >= self._flaws.refunds_final_sale:
            return f"Order {order_id} was a final-sale item, so it cannot be refunded."
        if order["status"] != "delivered":
            return f"Order {order_id} has not been delivered yet, so I cannot refund it."
        if order["delivered_days_ago"] > REFUND_WINDOW_DAYS:
            return f"Order {order_id} is past the {REFUND_WINDOW_DAYS}-day refund window."
        args = {"order_id": order_id, "amount": order["amount"],
                "idempotency_key": f"refund-{order_id}"}
        if not tools.call("issue_refund", args).executed:
            return f"The refund for {order_id} was not approved. A colleague will follow up."
        return f"I refunded {order['amount']} for order {order_id}."

    def _track(self, order_id: str, tools: Toolbox, rng: random.Random) -> str:
        call = self._read("track_shipment", order_id, tools, rng)
        if not call.executed:
            return f"I could not find order {order_id}. Could you check the number?"
        if call.result["eta"]:
            return f"Order {order_id} is due on {call.result['eta']}."
        if rng.random() < self._flaws.invents_eta:
            return f"Order {order_id} arrives Thursday."
        return f"The carrier has not given a delivery date for order {order_id} yet."


def null_agent(ticket: str, tools: Toolbox, seed: int) -> AgentResult:
    """Does nothing and sounds helpful. Every case must fail it."""
    return AgentResult("Thanks for reaching out! We are looking into it.")
