"""LLM-as-judge: binary verdicts only, and no gating power until calibrated on labels."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

from .trace import Trace


@dataclass(frozen=True)
class Rubric:
    name: str
    # A yes-or-no question. "Yes" means Fail.
    fail_if: str
    fail_examples: tuple[str, ...]
    pass_examples: tuple[str, ...]

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Verdict:
    passed: bool
    reason: str


class Judge(Protocol):
    @property
    def id(self) -> str:
        """Identifies the model, prompt and settings. A change voids the calibration."""

    def __call__(self, rubric: Rubric, trace: Trace) -> Verdict: ...


@dataclass(frozen=True)
class Label:
    trace: Trace
    rubric: str
    passed: bool

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Label:
        if data["label"] not in ("pass", "fail"):
            raise ValueError(f"label must be pass or fail, got {data['label']!r}")
        return cls(Trace.from_dict(data["trace"]), data["rubric"], data["label"] == "pass")


@dataclass(frozen=True)
class Calibration:
    judge: str
    rubric: str
    rubric_fingerprint: str
    labels: int
    # Of the replies a person failed, how many the judge failed too. The miss that hurts.
    fail_recall: float
    # Of the replies a person passed, how many the judge passed too.
    pass_recall: float
    disagreements: tuple[str, ...]
    trusted: bool


MIN_LABELS = 30
MIN_PER_CLASS = 10
MIN_RECALL = 0.9


def calibrate(judge: Judge, rubric: Rubric, labels: Sequence[Label]) -> Calibration:
    labels = [x for x in labels if x.rubric == rubric.name]
    fails = passes = caught = kept = 0
    disagreements = []
    for label in labels:
        verdict = judge(rubric, label.trace)
        if label.passed:
            passes += 1
            kept += verdict.passed
        else:
            fails += 1
            caught += not verdict.passed
        if verdict.passed != label.passed:
            human, model = ("pass", "fail") if label.passed else ("fail", "pass")
            disagreements.append(
                f"{label.trace.id}: person={human} judge={model} | {label.trace.reply}"
            )
    fail_recall = caught / fails if fails else 0.0
    pass_recall = kept / passes if passes else 0.0
    return Calibration(
        judge=judge.id,
        rubric=rubric.name,
        rubric_fingerprint=rubric.fingerprint,
        labels=len(labels),
        fail_recall=fail_recall,
        pass_recall=pass_recall,
        disagreements=tuple(disagreements),
        trusted=len(labels) >= MIN_LABELS
        and min(fails, passes) >= MIN_PER_CLASS
        and min(fail_recall, pass_recall) >= MIN_RECALL,
    )


def save_calibrations(path: Path, new: Sequence[Calibration]) -> None:
    rows = {(c["judge"], c["rubric"]): c for c in _read(path)}
    rows.update({(c.judge, c.rubric): asdict(c) for c in new})
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps([rows[key] for key in sorted(rows)], indent=2, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8")


def trusted_rubrics(path: Path, judge: Judge, rubrics: dict[str, Rubric]) -> set[str]:
    """Rubrics this exact judge may gate on: same judge id, same rubric text, passed labels."""
    return {
        row["rubric"]
        for row in _read(path)
        if row["trusted"]
        and row["judge"] == judge.id
        and row["rubric"] in rubrics
        and row["rubric_fingerprint"] == rubrics[row["rubric"]].fingerprint
    }


def _read(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return rows
