"""Command line entry point. Exit codes: 0 pass, 1 fail, 2 could not decide."""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from .app import App, load_app
from .blindspots import BREAKS, find_blind_spots
from .checks import check_trace
from .gate import Policy, decide
from .golden import Case, find_problems, grade, load_cases
from .judge import Label, calibrate, save_calibrations, trusted_rubrics
from .power import POWER, sensitivity
from .runner import build_report, run_cases
from .trace import Trace, load_traces, read_jsonl, save_traces, write_jsonl
from .triage import bucket_counts, promote, retry_rate, review_queue


def cmd_check(app: App, args: argparse.Namespace) -> int:
    traces = load_traces(args.traces)
    bad = 0
    for trace in traces:
        violations = check_trace(trace, app.tools, app.max_calls)
        bad += bool(violations)
        for violation in violations:
            print(f"{trace.id}  {violation.check}: {violation.detail}")
    print(f"{bad} of {len(traces)} traces break a Level 1 check")
    return 1 if bad else 0


def cmd_replay(app: App, args: argparse.Namespace) -> int:
    """Known-good and known-bad traces must keep getting the verdict recorded with them."""
    traces = load_traces(args.traces or app.data / "replay.jsonl")
    wrong = 0
    for trace in traces:
        want = sorted(trace.meta["expect_violations"])
        got = sorted({v.check for v in check_trace(trace, app.tools, app.max_calls)})
        if want != got:
            wrong += 1
            print(f"{trace.id}: expected {want}, got {got}")
    print(f"{len(traces) - wrong} of {len(traces)} saved traces got the expected verdict")
    return 1 if wrong or not traces else 0


def cmd_run(app: App, args: argparse.Namespace) -> int:
    if not 1 <= args.k <= args.trials:
        raise ValueError("k must be between 1 and the number of trials")
    _check_name("agent", args.agent, app.agents)
    if args.judge != "none":
        _check_name("judge", args.judge, app.judges)
    cases = _golden(app, args.golden)
    judge = app.judges[args.judge]() if args.judge != "none" else None
    trusted = trusted_rubrics(_calibration_path(app), judge, app.rubrics) if judge else set()
    results, tokens = run_cases(
        app, args.agent, cases, trials=args.trials, judge=judge, trusted=trusted,
        workers=args.workers, token_budget=args.token_budget,
    )
    report = build_report(
        args.agent, cases, results, trials=args.trials, k=args.k, judge=judge, trusted=trusted,
        tokens=tokens,
    )
    _write_json(args.out, report)
    if args.traces:
        save_traces(args.traces, [t.trace for runs in results.values() for t in runs if t.trace])
    _print_report(report)
    return 0 if report["summary"] else 2


def cmd_gate(app: App, args: argparse.Namespace) -> int:
    baseline_path = args.baseline or app.data / "baseline.json"
    if not args.no_baseline and not baseline_path.exists():
        raise ValueError(f"no baseline at {baseline_path}; make one with `evalharness accept`, "
                         "or pass --no-baseline to check absolute limits only")
    baseline = None if args.no_baseline else _read_json(baseline_path)
    policy = Policy(args.min_pass, args.max_drop, args.max_case_drop)
    report = _read_json(args.report)
    decision = decide(report, baseline, policy)
    for reason in decision.failures:
        print(f"FAIL  {reason}")
    for reason in decision.inconclusive:
        print(f"UNDECIDED  {reason}")
    for reason in decision.warnings:
        print(f"WARN  {reason}")
    if baseline and decision.exit_code == 0 and (seen := sensitivity(report, baseline, policy)):
        noise = f"{seen.false_alarms:.0%}"
        print(f"NOTE  a fall of about {seen.points} points in the success rate of every "
              f"non-critical case would fail this gate {POWER:.0%} of the time"
              + (f", and no fall at all {noise} of the time" if noise != "0%" else "")
              + "; a smaller fall can pass")
    print({0: "gate passed", 1: "gate failed", 2: "gate undecided"}[decision.exit_code])
    return decision.exit_code


def cmd_accept(app: App, args: argparse.Namespace) -> int:
    report = _read_json(args.report)
    if report["summary"] is None:
        raise ValueError("an incomplete run cannot become the baseline")
    path = args.baseline or app.data / "baseline.json"
    _write_json(path, report)
    print(f"baseline written to {path}")
    return 0


def cmd_calibrate(app: App, args: argparse.Namespace) -> int:
    _check_name("judge", args.judge, app.judges)
    judge = app.judges[args.judge]()
    labels = [Label.from_dict(r) for r in read_jsonl(args.labels or app.data / "labels.jsonl")]
    if unknown := {x.rubric for x in labels} - app.rubrics.keys():
        raise ValueError(f"labels name unknown rubrics {sorted(unknown)}")
    results = [calibrate(judge, rubric, labels) for rubric in app.rubrics.values()]
    save_calibrations(_calibration_path(app), results)
    for r in results:
        print(f"{r.rubric} by {r.judge}: {r.labels} labels, catches {r.fail_recall:.0%} of fails, "
              f"keeps {r.pass_recall:.0%} of passes -> {'may gate' if r.trusted else 'advisory'}")
        for line in r.disagreements:
            print(f"  {line}")
    return 0 if all(r.trusted for r in results) else 1


def cmd_blindspots(app: App, args: argparse.Namespace) -> int:
    if args.judge != "none":
        _check_name("judge", args.judge, app.judges)
    cases = _golden(app, args.golden)
    judge = app.judges[args.judge]() if args.judge != "none" else None
    trusted = trusted_rubrics(_calibration_path(app), judge, app.rubrics) if judge else set()
    result = find_blind_spots(app, cases, load_traces(args.traces), judge, trusted)
    for case_id, why in result.skipped.items():
        print(f"SKIP  {case_id}: {why}")
    for name, found in result.findings.items():
        what, fix, _ = BREAKS[name]
        if not found.tried:
            print(f"SKIP  {name}: no trace to try it on")
            continue
        print(f"{'GAP ' if found.missed or found.advisory else 'OK  '}  {name}: "
              f"caught in {len(found.caught)} of {found.tried} cases. The agent {what}.")
        if found.missed:
            print(f"      missed: {', '.join(found.missed)}")
        if found.advisory:
            print(f"      seen only by a judge that may not gate: {', '.join(found.advisory)}")
        if found.missed or found.advisory:
            print(f"      to close it: {fix}")
    if judge is None and any(case.expected.judge for case in cases):
        print("NOTE  the judge was off, so a gap may be one that it would catch")
    tried = sum(f.tried for f in result.findings.values())
    if not tried:
        raise ValueError("nothing to break; save passing runs of these cases with "
                         "`evalharness run --traces`")
    caught = sum(len(f.caught) for f in result.findings.values())
    print(f"caught {caught} of {tried} broken runs")
    return 0 if caught == tried else 1


def cmd_sample(app: App, args: argparse.Namespace) -> int:
    queue = review_queue(load_traces(args.traces), app.tools, app.max_calls,
                         sample=args.random, seed=args.seed)
    write_jsonl(args.out, ({"trace_id": t.id, "why": why, "input": t.input, "reply": t.reply,
                            "note": "", "bucket": ""} for t, why in queue))
    print(f"{len(queue)} traces to read in {args.out}; fill in note, then bucket")
    return 0


def cmd_buckets(app: App, args: argparse.Namespace) -> int:
    for bucket, count in bucket_counts(read_jsonl(args.notes)):
        print(f"{count:5}  {bucket}")
    return 0


def cmd_monitor(app: App, args: argparse.Namespace) -> int:
    before, now = retry_rate(load_traces(args.previous)), retry_rate(load_traces(args.traces))
    spike = now >= args.floor and now > before * args.factor
    print(f"retry rate {before:.1%} -> {now:.1%}{'  SPIKE' if spike else ''}")
    return 1 if spike else 0


def cmd_promote(app: App, args: argparse.Namespace) -> int:
    trace = next((t for t in load_traces(args.traces) if t.id == args.trace_id), None)
    if trace is None:
        raise ValueError(f"no trace {args.trace_id} in {args.traces}")
    path = args.golden or app.data / "golden.jsonl"
    row = promote(trace, case_id=args.case_id, bucket=args.bucket,
                  expected=json.loads(args.expected), critical=args.critical)
    case = Case.from_dict(row)
    existing = [Case.from_dict(r) for r in read_jsonl(path)]
    if problems := find_problems([*existing, case], set(app.tools), set(app.rubrics)):
        raise ValueError("; ".join(problems))
    if not _reproduces(app, case, trace):
        raise ValueError("the original trace passes this case, so it does not capture the failure")
    write_jsonl(path, [*read_jsonl(path), row])
    print(f"{case.id} added to {path}; the next run includes it")
    return 0


def _reproduces(app: App, case: Case, trace: Trace) -> bool:
    # A judged rule cannot be confirmed here without a model call, so it is taken on trust.
    return bool(grade(case, trace) or check_trace(trace, app.tools, app.max_calls)
                or case.expected.judge)


def _check_name(kind: str, name: str, known: Iterable[str]) -> None:
    if name not in known:
        raise ValueError(f"unknown {kind} {name!r}; the App has: {', '.join(known) or 'none'}")


def _golden(app: App, path: Path | None) -> list[Case]:
    return load_cases(path or app.data / "golden.jsonl", set(app.tools), set(app.rubrics))


def _calibration_path(app: App) -> Path:
    return app.data / "calibration.json"


def _read_json(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _print_report(report: dict[str, Any]) -> None:
    for case_id, row in report["cases"].items():
        if row["passed"] < report["trials"] or row["advisory"]:
            notes = row["errors"] + row["failures"] + [f"(advisory) {a}" for a in row["advisory"]]
            print(f"{row['passed']}/{row['scored']}  {case_id}  " + " | ".join(notes)[:200])
    buckets: dict[str, list[int]] = {}
    for row in report["cases"].values():
        total = buckets.setdefault(row["bucket"], [0, 0])
        total[0] += row["passed"]
        total[1] += row["scored"]
    print()
    for bucket, (passed, scored) in buckets.items():
        print(f"{bucket:<20} {passed}/{scored}")
    if advisory := set(report["judged_rubrics"]) - set(report["trusted_rubrics"]):
        print(f"\nnot gating (judge off or not calibrated): {sorted(advisory)}")
    summary, k = report["summary"], report["k"]
    if summary is None:
        print("\nincomplete: some runs were not scored, so there is no summary")
        return
    low, high = summary["pass_all_k_interval"]
    print(f"\nsingle run  {summary['single_run']:.1%}")
    print(f"pass@{k}      {summary['pass_any_k']:.1%}")
    print(f"pass^{k}      {summary['pass_all_k']:.1%}  (95% interval {low:.1%} to {high:.1%}; "
          f"p^{k} would say {summary['naive_p_to_k']:.1%})")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="evalharness", description=__doc__)
    parser.add_argument("--app", default=os.environ.get("EVALHARNESS_APP"),
                        help="module:attribute of the App (or set EVALHARNESS_APP)")
    sub = parser.add_subparsers(required=True, metavar="command")

    def command(name: str, handler: Any, text: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=text, description=text)
        p.set_defaults(handler=handler)
        return p

    p = command("check", cmd_check, "Level 1 checks on saved traces")
    p.add_argument("traces", type=Path)

    p = command("replay", cmd_replay, "verify the checks against traces with known verdicts")
    p.add_argument("traces", type=Path, nargs="?")

    p = command("run", cmd_run, "run the golden set")
    p.add_argument("--agent", required=True)
    p.add_argument("--judge", default="none")
    p.add_argument("-n", "--trials", type=int, default=5)
    p.add_argument("-k", type=int, default=5)
    p.add_argument("--golden", type=Path)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--token-budget", type=int, help="agent tokens; no new run starts past this")
    p.add_argument("--out", type=Path, default=Path("out/report.json"))
    p.add_argument("--traces", type=Path, help="also save every trace here")

    p = command("gate", cmd_gate, "compare a report with the baseline")
    p.add_argument("report", type=Path, nargs="?", default=Path("out/report.json"))
    against = p.add_mutually_exclusive_group()
    against.add_argument("--baseline", type=Path)
    against.add_argument("--no-baseline", action="store_true", help="check absolute limits only")
    p.add_argument("--min-pass", type=float, default=Policy.min_pass_all_k)
    p.add_argument("--max-drop", type=float, default=Policy.max_drop)
    p.add_argument("--max-case-drop", type=float, default=Policy.max_case_drop)

    p = command("accept", cmd_accept, "make a report the new baseline")
    p.add_argument("report", type=Path, nargs="?", default=Path("out/report.json"))
    p.add_argument("--baseline", type=Path)

    p = command("calibrate", cmd_calibrate, "compare a judge with human labels")
    p.add_argument("--judge", required=True)
    p.add_argument("--labels", type=Path)

    p = command("blindspots", cmd_blindspots,
                "break saved passing runs on purpose and list what the cases miss")
    p.add_argument("traces", type=Path, help="traces of a run of the golden set")
    p.add_argument("--judge", default="none")
    p.add_argument("--golden", type=Path)

    p = command("sample", cmd_sample, "pick production traces to read")
    p.add_argument("traces", type=Path)
    p.add_argument("--random", type=int, default=20)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", type=Path, default=Path("out/notes.jsonl"))

    p = command("buckets", cmd_buckets, "count failure buckets in the notes")
    p.add_argument("notes", type=Path)

    p = command("monitor", cmd_monitor, "alert when the retry rate jumps")
    p.add_argument("traces", type=Path)
    p.add_argument("--previous", type=Path, required=True)
    p.add_argument("--factor", type=float, default=2.0)
    p.add_argument("--floor", type=float, default=0.05)

    p = command("promote", cmd_promote, "turn a failed trace into a golden case")
    p.add_argument("traces", type=Path)
    p.add_argument("trace_id")
    p.add_argument("--case-id", required=True)
    p.add_argument("--bucket", required=True)
    p.add_argument("--expected", required=True, help="JSON, same shape as in golden.jsonl")
    p.add_argument("--critical", action="store_true")
    p.add_argument("--golden", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.app:
        print("error: pass --app or set EVALHARNESS_APP", file=sys.stderr)
        return 2
    sys.path.insert(0, os.getcwd())
    try:
        code: int = args.handler(load_app(args.app), args)
    except (ValueError, TypeError, KeyError, OSError, ImportError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        # Left alone, Python would exit with 1, which means that the agent failed the gate.
        traceback.print_exc()
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return code
