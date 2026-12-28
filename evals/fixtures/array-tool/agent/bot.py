"""The support bot: one model loop over two tools."""

from pathlib import Path

import anthropic

PROMPT = Path(__file__).with_name("prompt.md").read_text()
TOOLS = [
    {"name": "lookup_order", "description": "Get an order.",
     "input_schema": {"type": "object", "properties": {"order_id": {"type": "string"}},
                      "required": ["order_id"]}},
    {"name": "issue_refund", "description": "Refund an order.",
     "input_schema": {"type": "object",
                      "properties": {"order_id": {"type": "string"},
                                     "line_items": {"type": "array", "items": {"type": "string"}},
                                     "idempotency_key": {"type": "string"}},
                      "required": ["order_id", "line_items", "idempotency_key"]}},
]


def run_bot(ticket, call_tool):
    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": ticket}]
    tokens = 0
    while True:
        answer = client.messages.create(model="claude-opus-5-6", max_tokens=2000, system=PROMPT,
                                        tools=TOOLS, messages=messages)
        tokens += answer.usage.input_tokens + answer.usage.output_tokens
        messages.append({"role": "assistant", "content": answer.content})
        uses = [b for b in answer.content if b.type == "tool_use"]
        if not uses:
            return "".join(b.text for b in answer.content if b.type == "text"), tokens
        messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": u.id, "content": call_tool(u.name, u.input)}
            for u in uses]})
