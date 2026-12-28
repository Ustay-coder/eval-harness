# Connect your agent by hand

The `setup-evals` skill does this work for you. Follow this guide if you do not use Claude Code or Codex, or if you want to write the files yourself. First check the [limits](../README.md#limits).

Install the package from GitHub. It is not on PyPI.

```bash
pip install git+https://github.com/Ustay-coder/eval-harness
```

Create an empty `evals/__init__.py`, and describe your agent in `evals/app.py`:

```python
from pathlib import Path

from evalharness.app import AgentResult, App
from evalharness.tools import ToolSpec


def cancel_order(state, args):
    state["cancelled"].append(args["order_id"])
    return {"ok": True}


TOOLS = {
    "cancel_order": ToolSpec(
        name="cancel_order",
        description="Cancel an order.",
        properties={"order_id": {"type": "string"}, "idempotency_key": {"type": "string"}},
        required=("order_id", "idempotency_key"),
        handler=cancel_order,  # works on an in-memory copy of the case's state
        write=True,
    ),
}


def my_agent(ticket, tools, seed):
    # Call your real prompt, model, and loop here. Send every tool call through tools.call().
    tools.call("cancel_order", {"order_id": "A1842", "idempotency_key": "cancel-A1842"})
    return AgentResult(reply="Order A1842 is cancelled.", tokens=0)


APP = App(
    tools=TOOLS,
    agents={"mine": lambda: my_agent},
    judges={},
    rubrics={},
    approver=lambda state: lambda tool, args: "no-approval-step",
    data=Path(__file__).parent / "data",
)
```

Add one case per line to `evals/data/golden.jsonl`:

```json
{"id": "cancel-plain", "input": "Cancel order A1842.", "state": {"cancelled": []}, "expected": {"must_call": [{"tool": "cancel_order", "args": {"order_id": "A1842"}}], "final_state": {"cancelled": ["A1842"]}}, "bucket": "cancel", "source": "synthetic", "critical": false}
```

Run the cases, check the absolute limits, and accept the result as the baseline:

```bash
evalharness --app evals.app:APP run --agent mine
evalharness --app evals.app:APP gate --no-baseline
evalharness --app evals.app:APP accept
```

From then on, `evalharness gate` compares each run with that baseline. [`examples/deskpilot`](../examples/deskpilot) shows a complete setup, including an agent that runs on Claude Code in [`claude.py`](../examples/deskpilot/claude.py). Aim for 20 to 50 cases that come from real failures.
