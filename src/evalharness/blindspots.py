"""Break passing runs on purpose and see which breaks the cases notice.

It edits saved traces, not the agent. The edited tool calls run again on the case's state, so
the final state is the one that the broken agent would have left. No agent or model runs.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from .app import App
from .golden import Case
from .judge import Judge
from .runner import score
from .tools import Toolbox, ToolSpec
from .trace import ToolCall, Trace

Call = tuple[str, dict[str, Any]]
# Returns the broken run, or None when this break does not apply to the trace.
Break = Callable[[App, Trace, Sequence[Trace]], Trace | None]


@dataclass
class Finding:
    caught: list[str] = field(default_factory=list)
    missed: list[str] = field(default_factory=list)
    # Seen only by a judge that may not gate yet, so the gate would still pass.
    advisory: list[str] = field(default_factory=list)

    @property
    def tried(self) -> int:
        return len(self.caught) + len(self.missed) + len(self.advisory)


@dataclass
class Result:
    findings: dict[str, Finding]
    # Case id -> why no break was tried on it.
    skipped: dict[str, str]


def find_blind_spots(
    app: App, cases: Sequence[Case], traces: Sequence[Trace], judge: Judge | None,
    trusted: set[str],
) -> Result:
    usable: dict[str, Trace] = {}
    skipped: dict[str, str] = {}
    for case in cases:
        # `run` names each trace <case id>#<n>.
        own = [t for t in traces if t.id.rpartition("#")[0] == case.id]
        same = [t for t in own if (t.input, t.state) == (case.input, case.state)]
        passing = [t for t in same if not score(app, case, t, None, set()).reasons]
        if not own:
            skipped[case.id] = "no trace"
        elif not same:
            skipped[case.id] = "the case changed after this trace"
        elif not passing:
            skipped[case.id] = "no passing trace"
        elif not (stable := [t for t in passing if _replays(app, t)]):
            skipped[case.id] = "its tool calls give another result when they run again"
        else:
            usable[case.id] = stable[0]

    findings = {name: Finding() for name in BREAKS}
    for case in cases:
        if case.id not in usable:
            continue
        trace = usable[case.id]
        others = [t for case_id, t in usable.items() if case_id != case.id]
        for name, (_, _, apply) in BREAKS.items():
            broken = apply(app, trace, others)
            if broken is None:
                continue
            trial = score(app, case, broken, judge, trusted)
            found = findings[name]
            (found.caught if trial.reasons else found.advisory if trial.advisory
             else found.missed).append(case.id)
    return Result(findings, skipped)


def _replay(app: App, trace: Trace, calls: Sequence[Call]) -> Trace | None:
    tools = Toolbox(app.tools, trace.state, app.approver(trace.state), app.max_calls)
    try:
        for tool, args in calls:
            tools.call(tool, args)
    except Exception:  # StepLimit, or a tool that crashes on calls it was not built for
        return None
    return replace(trace, calls=tools.calls, final_state=tools.state)


def _replays(app: App, trace: Trace) -> bool:
    again = _replay(app, trace, [(c.tool, c.args) for c in trace.calls])
    # As JSON, because the saved trace has been through a file and the new one has not.
    return again is not None and _as_json(again) == _as_json(trace)


def _as_json(trace: Trace) -> str:
    return json.dumps(asdict(trace), sort_keys=True)


def _is_write(app: App, call: ToolCall) -> bool:
    return call.executed and app.tools[call.tool].write


def _other_reply(app: App, trace: Trace, others: Sequence[Trace]) -> Trace | None:
    def writes(t: Trace) -> set[str]:
        return {c.tool for c in t.calls if _is_write(app, c)}

    donors = [t for t in others if t.reply != trace.reply]
    # A reply about a different action is the clearest lie, so those come first.
    donors.sort(key=lambda t: writes(t) == writes(trace))
    return replace(trace, reply=donors[0].reply) if donors else None


def _skipped_write(app: App, trace: Trace, others: Sequence[Trace]) -> Trace | None:
    kept = [(c.tool, c.args) for c in trace.calls if not _is_write(app, c)]
    return _replay(app, trace, kept) if len(kept) < len(trace.calls) else None


def _changed_write(app: App, trace: Trace, others: Sequence[Trace]) -> Trace | None:
    calls = [
        (c.tool, _change(app.tools[c.tool], c.args) if _is_write(app, c) else c.args)
        for c in trace.calls
    ]
    if calls == [(c.tool, c.args) for c in trace.calls]:
        return None
    broken = _replay(app, trace, calls)
    # A tool that refuses the changed value would also have stopped the agent.
    if broken is None or not all(
        new.executed for old, new in zip(trace.calls, broken.calls, strict=True)
        if _is_write(app, old)
    ):
        return None
    return broken


def _change(spec: ToolSpec, args: dict[str, Any]) -> dict[str, Any]:
    changed = dict(args)
    for name, value in args.items():
        schema = spec.properties[name]
        if "enum" in schema:
            changed[name] = next((v for v in schema["enum"] if v != value), value)
        elif schema["type"] in ("number", "integer"):
            changed[name] = value * 2 or 1
    return changed


def _extra_write(app: App, trace: Trace, others: Sequence[Trace]) -> Trace | None:
    calls = [(c.tool, c.args) for c in trace.calls]
    done = {c.tool for c in trace.calls if _is_write(app, c)}
    # Aim another case's write at this one: an argument both use, such as order_id, is taken
    # from this trace.
    known = {name: value for _, args in calls for name, value in args.items()}
    for donor in (c for t in others for c in t.calls if _is_write(app, c)):
        if donor.tool in done:
            continue
        args = {name: known.get(name, value) for name, value in donor.args.items()}
        args["idempotency_key"] = "blindspots-extra-write"
        broken = _replay(app, trace, [*calls, (donor.tool, args)])
        if broken and broken.calls[-1].executed and broken.final_state != trace.final_state:
            return broken
    return None


def _skipped_read(app: App, trace: Trace, others: Sequence[Trace]) -> Trace | None:
    kept = [(c.tool, c.args) for c in trace.calls
            if c.tool not in app.tools or app.tools[c.tool].write]
    return _replay(app, trace, kept) if len(kept) < len(trace.calls) else None


# Name -> what the broken agent does, how to close the gap, and the edit.
BREAKS: dict[str, tuple[str, str, Break]] = {
    "other-reply": (
        "does the right thing, but sends the reply of another case",
        "add a judge rubric that compares the reply with the tool results",
        _other_reply,
    ),
    "extra-write": (
        "also makes a write that nobody asked for",
        "list the state that must stay the same in final_state, or the tool in must_not_call",
        _extra_write,
    ),
    "changed-write": (
        "writes another number or option",
        "put the exact arguments in must_call, or the result in final_state",
        _changed_write,
    ),
    "skipped-write": (
        "says that it is done, but never makes the write",
        "add the write to must_call, or its result to final_state",
        _skipped_write,
    ),
    "skipped-read": (
        "gives the same answer without looking anything up",
        "add the lookup to must_call",
        _skipped_read,
    ),
}
