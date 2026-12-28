"""Level 2: run every golden case n times and score it."""

from __future__ import annotations

import copy
import threading
import zlib
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from .app import Agent, AgentResult, App
from .checks import check_trace
from .golden import Case, grade
from .judge import Judge
from .metrics import bootstrap_interval, mean, pass_all_k, pass_any_k
from .tools import StepLimit, Toolbox
from .trace import Trace


@dataclass
class Trial:
    trace: Trace | None
    reasons: list[str] = field(default_factory=list)
    # Judge failures from a judge that has not earned gating power.
    advisory: list[str] = field(default_factory=list)
    # The run produced nothing to score (API error, crash, budget). Not a model failure.
    error: str | None = None

    @property
    def passed(self) -> bool:
        return self.error is None and not self.reasons


class Budget:
    """A soft token cap: runs already in flight finish, no new ones start."""

    def __init__(self, limit: int | None) -> None:
        self._limit = limit
        self._lock = threading.Lock()
        self.spent = 0

    def add(self, tokens: int) -> None:
        with self._lock:
            self.spent += tokens

    @property
    def exhausted(self) -> bool:
        with self._lock:
            return self._limit is not None and self.spent >= self._limit


def record(app: App, agent: Agent, name: str, run_id: str, ticket: str,
           state: dict[str, Any], seed: int) -> Trace:
    """Run the agent once on a private copy of the state and return the full trace."""
    tools = Toolbox(app.tools, state, app.approver(state), app.max_calls)
    try:
        result = agent(ticket, tools, seed)
    except StepLimit:
        result = AgentResult(reply="", stop="step_limit")
    return Trace(
        id=run_id, input=ticket, state=copy.deepcopy(state), calls=tools.calls,
        reply=result.reply, stop=result.stop, final_state=tools.state, agent=name,
        tokens=result.tokens,
    )


def score(app: App, case: Case, trace: Trace, judge: Judge | None, trusted: set[str]) -> Trial:
    trial = Trial(trace)
    trial.reasons = [f"{v.check}: {v.detail}" for v in
                     check_trace(trace, app.tools, app.max_calls)]
    trial.reasons += grade(case, trace)
    # Code first: a run that already failed does not need a paid opinion.
    if trial.reasons or judge is None:
        return trial
    for name in case.expected.judge:
        verdict = judge(app.rubrics[name], trace)
        if not verdict.passed:
            target = trial.reasons if name in trusted else trial.advisory
            target.append(f"judge {name}: {verdict.reason}")
    return trial


def run_cases(
    app: App, agent_name: str, cases: Sequence[Case], *, trials: int, judge: Judge | None,
    trusted: set[str], workers: int = 4, token_budget: int | None = None,
) -> tuple[dict[str, list[Trial]], int]:
    agent = app.agents[agent_name]()
    budget = Budget(token_budget)

    def one(job: tuple[Case, int]) -> Trial:
        case, index = job
        if budget.exhausted:
            return Trial(None, error="token budget exhausted")
        trace = None
        try:
            seed = zlib.crc32(f"{case.id}/{index}".encode())
            trace = record(app, agent, agent_name, f"{case.id}#{index}", case.input,
                           case.state, seed)
            budget.add(trace.tokens)
            return score(app, case, trace, judge, trusted)
        except Exception as exc:  # any crash is reported as an error, never as a score
            return Trial(trace, error=f"{type(exc).__name__}: {exc}")

    jobs = [(case, index) for case in cases for index in range(trials)]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(one, jobs))
    grouped: dict[str, list[Trial]] = {case.id: [] for case in cases}
    for (case, _), trial in zip(jobs, results, strict=True):
        grouped[case.id].append(trial)
    return grouped, budget.spent


def build_report(
    agent: str, cases: Sequence[Case], results: dict[str, list[Trial]], *, trials: int, k: int,
    judge: Judge | None, trusted: set[str], tokens: int,
) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    for case in cases:
        runs = results[case.id]
        scored = [t for t in runs if t.error is None]
        passed = sum(t.passed for t in scored)
        rows[case.id] = {
            "bucket": case.bucket,
            "critical": case.critical,
            "fingerprint": case.fingerprint,
            "passed": passed,
            "scored": len(scored),
            "failures": sorted({r for t in scored for r in t.reasons}),
            "advisory": sorted({r for t in scored for r in t.advisory}),
            "errors": sorted({t.error for t in runs if t.error is not None}),
        }
    # A partly scored run has no honest summary.
    complete = all(row["scored"] == trials for row in rows.values())
    summary = None
    if complete:
        all_k = [pass_all_k(r["passed"], trials, k) for r in rows.values()]
        p = mean([r["passed"] / trials for r in rows.values()])
        summary = {
            "single_run": p,
            "pass_any_k": mean([pass_any_k(r["passed"], trials, k) for r in rows.values()]),
            "pass_all_k": mean(all_k),
            "pass_all_k_interval": list(bootstrap_interval(all_k)),
            "naive_p_to_k": p**k,
        }
    return {
        "agent": agent, "trials": trials, "k": k, "tokens": tokens,
        "judge": judge.id if judge else None, "trusted_rubrics": sorted(trusted),
        "judged_rubrics": sorted({name for case in cases for name in case.expected.judge}),
        "summary": summary, "cases": rows,
    }
