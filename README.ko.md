# evalharness

[![evals](https://github.com/Ustay-coder/eval-harness/actions/workflows/evals.yml/badge.svg)](https://github.com/Ustay-coder/eval-harness/actions/workflows/evals.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[English](README.md) | 한국어

evalharness는 도구를 호출하는 LLM 에이전트를 평가합니다. 실제 실패를 테스트 사례로 바꾸고, 사례마다 여러 번 실행해서, 같은 실패가 되살아난 버전의 배포를 막습니다.

- **에이전트가 한 행동을 채점합니다.** "환불이 실행되지 않았다"처럼 도구 호출과 최종 상태를 확인합니다. LLM 심사는 선택입니다.
- **기본으로 사례마다 5번 실행합니다.** 5번 중 3번만 통과한 사례는 0점입니다.
- **판단할 수 없으면 통과시키지 않습니다.** API 오류, 토큰 예산 초과, 기준선 누락은 종료 코드 2로 끝납니다.
- **런타임 의존성이 없습니다.** Python 3.11 이상만 있으면 됩니다.

명령줄에서 쓸 수도 있고, 플러그인으로 설치해 Claude Code나 Codex에게 연결을 맡길 수도 있습니다.

## 예제 실행하기

예제는 가상 쇼핑몰의 고객 지원 에이전트 DeskPilot입니다. API 키 없이 실행됩니다.

```bash
git clone https://github.com/Ustay-coder/eval-harness
cd eval-harness
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
export EVALHARNESS_APP=examples.deskpilot.app:APP

evalharness run --agent sim-fixed --judge keyword
evalharness gate        # 통과, 종료 코드 0

evalharness run --agent sim-regressed --judge keyword
evalharness gate        # 실패, 종료 코드 1
```

`sim-regressed`는 환불하면 안 되는 최종 할인 상품을 다시 환불하는 버전입니다. 전체 실행의 85.8%를 통과하지만 게이트는 이 버전을 막습니다. 출력의 일부는 이렇습니다.

```text
FAIL  critical case final-sale-plain passed 2/5: ['called issue_refund', "final refunds is [{'order_id': 'A1842', 'amount': 40}], expected []"]
FAIL  pass^5 fell from 100.0% to 79.2% (p=1.5e-07)
gate failed
```

> 예제 점수는 실제 모델의 성능이 아닙니다. `sim-*` 에이전트는 정해진 확률로 실수하는 스크립트이고, 사례 24개와 심사용 라벨 36개도 합성 데이터입니다.

## 내 에이전트에 연결하기

### 연결할 수 있는지 확인하기

- Python 3.11 이상에서 에이전트를 호출할 수 있어야 합니다.
- 도구 인자는 문자열, 숫자, 정수만 지원합니다. 배열, 객체, 불리언은 아직 지원하지 않습니다.
- 상태를 바꾸는 도구는 모두 `idempotency_key`(중복 방지 키)를 받아야 합니다.
- 사례 하나는 사용자 메시지 하나입니다. 사용자가 여러 번 말하는 대화는 지원하지 않습니다.

### Claude Code나 Codex로 연결하기

```bash
# Claude Code
claude plugin marketplace add Ustay-coder/eval-harness
claude plugin install evalharness@evalharness

# Codex
codex plugin marketplace add Ustay-coder/eval-harness
codex plugin add evalharness@evalharness
```

평가할 에이전트의 저장소에서 새 세션을 시작하고, 실제로 겪은 실패를 설명하세요.

> evalharness의 setup-evals 스킬로 우리 고객 지원 에이전트에 평가를 붙여 줘. 최근에 환불하면 안 되는 주문을 환불한 적이 있어.

| 스킬 | 하는 일 |
|---|---|
| `setup-evals` | 에이전트를 연결하고 첫 사례, 기준선, CI 작업을 만듭니다 |
| `run-evals` | 사례를 실행하고 기준선과 비교해 결과를 설명합니다 |
| `triage-failures` | 운영 기록에서 실패를 찾아 사례로 추가합니다 |
| `calibrate-judge` | 심사 기준을 쓰고, 사람이 붙인 라벨로 심사 모델을 검증합니다 |

스킬은 실제 모델을 처음 실행하기 전과 기준선을 바꾸기 전에 여러분에게 확인을 받도록 코딩 에이전트에 지시합니다. 설치는 두 CLI에서 모두 시험했습니다. Codex에서 스킬을 실행하는 것은 아직 시험하지 않았습니다.

### 직접 연결하기

패키지를 GitHub에서 설치합니다. PyPI에는 없습니다.

```bash
pip install git+https://github.com/Ustay-coder/eval-harness
```

빈 `evals/__init__.py`를 만들고, `evals/app.py`에 에이전트를 정의합니다.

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

`evals/data/golden.jsonl`에 사례를 한 줄에 하나씩 넣습니다.

```json
{"id": "cancel-plain", "input": "Cancel order A1842.", "state": {"cancelled": []}, "expected": {"must_call": [{"tool": "cancel_order", "args": {"order_id": "A1842"}}], "final_state": {"cancelled": ["A1842"]}}, "bucket": "cancel", "source": "synthetic", "critical": false}
```

사례를 실행하고, 절대 기준을 확인한 뒤, 결과를 기준선으로 저장합니다.

```bash
export EVALHARNESS_APP=evals.app:APP
evalharness run --agent mine
evalharness gate --no-baseline
evalharness accept
```

그다음부터 `evalharness gate`는 실행 결과를 이 기준선과 비교합니다. 전체 구성은 [`examples/deskpilot`](examples/deskpilot)에 있고, 실제 에이전트 루프는 [`claude.py`](examples/deskpilot/claude.py)에 있습니다. 실제 실패에서 나온 사례 20~50개를 목표로 하세요.

## 작동 방식

```mermaid
flowchart TB
    cases[("golden.jsonl<br/>입력, 상태, 기대 행동")]
    agent("내 에이전트")
    toolbox["Toolbox (tools.py)<br/>인자, 승인, 호출 상한 검사"]
    tools("내 도구<br/>상태의 복사본에서 실행")
    grade["채점 (golden.py)<br/>코드가 먼저, 심사는 선택"]
    gate["게이트 (gate.py)<br/>0 통과, 1 실패, 2 판단 불가"]
    baseline[("baseline.json<br/>마지막으로 받아들인 결과")]
    prod[("운영 기록")]
    review("기록을 읽고<br/>실패 유형 붙이기")

    cases -->|"run: 사례마다 5번"| agent
    agent -->|모든 도구 호출| toolbox
    toolbox -->|통과한 호출| tools
    toolbox -->|trace| grade
    grade -->|report.json| gate
    baseline -->|비교| gate
    gate -->|배포한 뒤| prod
    prod -->|sample| review
    review -->|promote| cases

    classDef yours fill:#ffe08a,stroke:#b88700,color:#1f2328
    classDef file fill:#cfe3ff,stroke:#3b74c4,color:#1f2328
    classDef gate fill:#d1481f,stroke:#8f2c0e,color:#ffffff
    class agent,tools,review yours
    class cases,baseline,prod file
    class gate gate
```

노란색은 직접 만들거나 하는 일, 파란색은 저장된 파일, 빨간색은 배포를 막을 수 있는 곳입니다. 운영에서 찾은 실패는 사례가 되어 다음 실행부터 검사됩니다.

| 단계 | 확인하는 것 | 실행 시점 | 명령 |
|---|---|---|---|
| 1 | 저장된 기록을 코드로 검사: 인자 형식, 승인, 중복 쓰기, 재시도 반복, 호출 상한 | 커밋마다 | `check`, `replay` |
| 2 | 사례를 반복 실행하고 기준선과 비교 | 프롬프트, 모델, 도구를 바꿀 때마다 | `run`, `gate`, `accept`, `calibrate` |
| 3 | 운영 기록: 읽을 기록 고르기, 실패 유형별 횟수, 재시도 급증 | 상시 | `sample`, `buckets`, `monitor`, `promote` |

옵션은 `evalharness <command> --help`로 볼 수 있습니다.

### 게이트의 판정

| 종료 코드 | 뜻 |
|---|---|
| 0 | 통과 |
| 1 | 실패 |
| 2 | 판단 불가. 통과로 처리하지 마세요. |

기본 설정에서는 아래 중 하나라도 해당하면 실패합니다.

- `critical`로 표시한 사례가 한 번이라도 실패했을 때
- pass^5(한 사례를 5번 실행해 모두 성공할 확률)의 평균이 80%보다 낮을 때
- pass^5가 5%p보다 많이 떨어졌고, 우연히 그만큼 떨어질 확률이 5%보다 낮을 때
- 한 사례의 성공률이 40%p 이상 떨어졌을 때
- 기준선에 있는 사례를 실행하지 않았을 때

`WARN`은 게이트가 확인하지 못한 부분을 알려 주며, 종료 코드를 바꾸지 않습니다.

### 운영 실패를 사례로 바꾸기

```bash
evalharness sample prod.jsonl --out notes.jsonl   # 이상 신호가 있는 기록 전부와 무작위 20개
# 기록을 읽고 줄마다 note를 채운 뒤, 마지막에 bucket을 채웁니다
evalharness buckets notes.jsonl
evalharness promote prod.jsonl <trace_id> --case-id final-sale-7 --bucket wrong_refund_policy --critical \
  --expected '{"must_not_call": ["issue_refund"], "final_state": {"refunds": []}}'
```

`promote`는 원래 실패한 기록이 통과해 버리는 사례를 거부합니다. 그런 사례는 실패를 잡지 못하기 때문입니다. LLM 심사를 쓰는 사례는 이 확인을 할 수 없습니다. 기록을 커밋하기 전에 개인정보를 지우세요.

### 설계에서 고른 것

- **pass^k를 사례별로 잽니다.** 사례마다 난이도가 다르면 평균 성공률을 k제곱한 값은 틀립니다. 예제의 `sim-legacy`는 이 방식으로 15.8%이지만 실제로 잰 값은 50.0%입니다.
- **심사 모델은 검증을 통과해야 배포를 막을 수 있습니다.** 사람이 붙인 라벨이 30개 이상이고, 그중 합격과 불합격이 각각 10개 이상이며, 양쪽 모두 90% 이상 일치해야 합니다. 그전에는 판정을 보여 주기만 합니다. 모델, 프롬프트, 심사 기준이 바뀌면 다시 검증해야 합니다.
- **거절은 거절로 채점합니다.** Claude 예제는 다른 모델로 넘기지 않으므로 점수는 항상 한 모델의 것입니다.

### 게이트는 얼마나 자주 틀리나

예제 사례 24개(`critical` 7개)로 조건마다 게이트를 1,000번 돌린 모의실험 결과입니다. `python -m scripts.gate_error_rates`로 재현할 수 있습니다.

| 1회 성공률 | 차단 비율, 사례마다 5번 | 차단 비율, 사례마다 10번 |
|---|---|---|
| 99%, 변화 없음 | 33% | 51% |
| 98%, 변화 없음 | 55% | 75% |
| 모든 사례가 99%에서 90%로 하락 | 100% | 100% |
| 사례 5개가 99%에서 70%로 하락 | 98% | 99% |

변화가 없는데도 막히는 것은 거의 모두 `critical` 사례 때문이고, 실행 횟수를 늘리면 더 자주 막힙니다. 한 번도 일어나면 안 되는 실패에만 `critical`을 붙이세요.

## Claude로 예제 실행하기

실제 모델을 호출하므로 비용이 듭니다. 사례마다 5번씩 에이전트를 120번 실행하고, 심사 호출이 더해집니다.

```bash
pip install -e '.[claude]'
export ANTHROPIC_API_KEY=...
evalharness calibrate --judge claude
evalharness run --agent claude --judge claude --token-budget 2000000 --traces out/traces.jsonl
evalharness accept --baseline examples/deskpilot/data/baseline-claude.json
```

`--token-budget`은 에이전트의 토큰만 세고 심사 모델의 토큰은 세지 않습니다. 기본 모델은 `claude-opus-5-6`이고, 이 모델에는 [30일 데이터 보관 요건](https://support.claude.com/articles/15425996-data-retention-practices-for-covered-models/)이 있습니다. 모델은 `examples/deskpilot/claude.py`의 `MODEL`에서 바꿉니다. Claude 에이전트와 심사 모델은 아직 모의 API 응답으로만 시험했습니다.

## 기여하기

버그 제보와 기능 제안은 [GitHub 이슈](https://github.com/Ustay-coder/eval-harness/issues)에 남겨 주세요. 풀 리퀘스트를 열기 전에는 CI와 같은 검사를 실행하세요. `python3.13`이 필요합니다.

```bash
bash scripts/ci.sh
```

여러분의 저장소에서 게이트가 머지를 실제로 막게 하려면, 브랜치 보호 설정에서 해당 작업을 필수 검사로 지정하세요.

## 출처와 라이선스

구조와 DeskPilot 예제는 @_vmlops의 [LLM Evals for AI Engineers](https://x.com/_vmlops/status/2136521454057554165)를 따랐습니다. 코드는 [MIT 라이선스](LICENSE)로 공개합니다.
