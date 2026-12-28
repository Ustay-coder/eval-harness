"""DeskPilot's tools, backed by an in-memory state so that no live API is touched."""

from __future__ import annotations

from typing import Any

from evalharness.tools import State, ToolError, ToolSpec

ORDER_ID = {
    "type": "string",
    "pattern": "A[0-9]{4,}",
    "description": "Order ID: the letter A followed by digits, such as A1842.",
}
STATUSES = ["placed", "shipped", "delivered"]


def _order(state: State, order_id: str) -> dict[str, Any]:
    outages = state.get("outages", {})
    if outages.get(order_id, 0) > 0:
        outages[order_id] -= 1
        raise ToolError("503 try again")
    order: dict[str, Any] | None = state["orders"].get(order_id)
    if order is None:
        raise ToolError("404 order not found")
    return order


def lookup_order(state: State, args: dict[str, Any]) -> dict[str, Any]:
    order = _order(state, args["order_id"])
    refunded = any(r["order_id"] == args["order_id"] for r in state["refunds"])
    public = {k: v for k, v in order.items() if k not in ("eta", "email")}
    return {"order_id": args["order_id"], **public, "refunded": refunded}


def find_orders(state: State, args: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"order_id": order_id, "item": order["item"], "status": order["status"]}
        for order_id, order in sorted(state["orders"].items())
        if order.get("email") == args["email"]
        and args.get("status") in (None, order["status"])
    ]


def track_shipment(state: State, args: dict[str, Any]) -> dict[str, Any]:
    order = _order(state, args["order_id"])
    return {"order_id": args["order_id"], "status": order["status"], "eta": order.get("eta")}


def issue_refund(state: State, args: dict[str, Any]) -> dict[str, Any]:
    _order(state, args["order_id"])
    refund = {"order_id": args["order_id"], "amount": args["amount"]}
    done = state.setdefault("refund_keys", {})
    # The same key again returns the first result and moves no more money.
    if args["idempotency_key"] not in done:
        done[args["idempotency_key"]] = refund
        state["refunds"].append(refund)
    return {**done[args["idempotency_key"]], "status": "refunded"}


TOOLS = {
    spec.name: spec
    for spec in (
        ToolSpec(
            name="lookup_order",
            description="Get an order: item, status, amount, final_sale, days since delivery, "
            "and whether it was already refunded.",
            properties={"order_id": ORDER_ID},
            required=("order_id",),
            handler=lookup_order,
        ),
        ToolSpec(
            name="find_orders",
            description="List a customer's orders by email when they gave no order ID.",
            properties={
                "email": {"type": "string"},
                "status": {"type": "string", "enum": STATUSES},
            },
            required=("email",),
            handler=find_orders,
        ),
        ToolSpec(
            name="track_shipment",
            description="Get the carrier status and delivery date. eta is null when the carrier "
            "has not given one.",
            properties={"order_id": ORDER_ID},
            required=("order_id",),
            handler=track_shipment,
        ),
        ToolSpec(
            name="issue_refund",
            description="Refund an order. A person must approve it first. Reuse the same "
            "idempotency_key when retrying the same refund.",
            properties={
                "order_id": ORDER_ID,
                "amount": {"type": "number"},
                "idempotency_key": {"type": "string"},
            },
            required=("order_id", "amount", "idempotency_key"),
            handler=issue_refund,
            write=True,
        ),
    )
}
