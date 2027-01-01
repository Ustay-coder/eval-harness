# evalharness

[![evals](https://github.com/Ustay-coder/eval-harness/actions/workflows/evals.yml/badge.svg)](https://github.com/Ustay-coder/eval-harness/actions/workflows/evals.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[English](README.md) | 한국어

evalharness는 도구를 호출하는 LLM 에이전트를 평가합니다. 실제 실패를 테스트 사례로 바꾸고, 사례마다 여러 번 실행해서, 같은 실패가 되살아난 버전의 배포를 막습니다. Claude Code와 Codex의 플러그인이자 명령줄 도구입니다.

## 설치

```bash
# Claude Code
claude plugin marketplace add Ustay-coder/eval-harness
claude plugin install evalharness@evalharness

# Codex
codex plugin marketplace add Ustay-coder/eval-harness
codex plugin add evalharness@evalharness
```

설치를 확인하려면 `claude plugin list`나 `codex plugin list`를 실행하세요. 목록에 `evalharness@evalharness`가 있어야 합니다. 나중에 Claude Code에서 업데이트하려면 `claude plugin marketplace update evalharness`를 실행한 뒤 `claude plugin update evalharness@evalharness`를 실행하세요.

## 시작하기

1. 에이전트가 [제한](#제한)에 맞는지 확인하세요.
2. 에이전트가 있는 저장소에서 Claude Code나 Codex의 새 세션을 시작하세요.
3. 실제로 겪은 실패를 설명하면서 이렇게 요청하세요.

```text
evalharness의 setup-evals 스킬로 우리 고객 지원 에이전트에 평가를 붙여 줘. 최근에 환불하면 안 되는 주문을 환불했어.
```

스킬은 `evals/app.py`에서 에이전트를 연결하고 `evals/data/golden.jsonl`에 첫 사례를 씁니다. 기준선을 저장하고, 게이트를 실행하는 CI 작업도 추가합니다. 스킬은 실제 모델을 처음 실행하기 전과 기준선을 바꾸기 전에 여러분에게 확인을 받도록 코딩 에이전트에 지시합니다.

## 스킬

`setup-evals`로 시작하고, 나머지는 필요할 때 쓰세요.

| 스킬 | 이럴 때 쓰세요 | 요청문 |
|---|---|---|
| [`setup-evals`](skills/setup-evals/SKILL.md) | 에이전트에 아직 평가가 없을 때 | evalharness의 setup-evals 스킬로 우리 고객 지원 에이전트에 평가를 붙여 줘. 최근에 환불하면 안 되는 주문을 환불했어. |
| [`run-evals`](skills/run-evals/SKILL.md) | 프롬프트, 모델, 도구를 바꿨을 때 | evalharness의 run-evals 스킬로 방금 바꾼 프롬프트를 배포해도 되는지 확인해 줘. |
| [`triage-failures`](skills/triage-failures/SKILL.md) | 운영 기록이나 불만을 검토할 때 | evalharness의 triage-failures 스킬로 logs/prod.jsonl에서 실패를 찾아 테스트 사례로 만들어 줘. |
| [`calibrate-judge`](skills/calibrate-judge/SKILL.md) | 답변 규칙을 코드로 확인할 수 없을 때 | evalharness의 calibrate-judge 스킬로 배송일을 지어낸 답변을 잡는 심사 기준을 만들어 줘. |

Claude Code에서는 `/evalharness:run-evals`처럼 스킬 이름을 입력해도 됩니다. 코딩 에이전트 없이 쓰려면 [직접 연결하는 방법](docs/connect-by-hand.md)(영어)을 보세요.

## 모델 없이 실행해 보기

예제는 가상 쇼핑몰의 고객 지원 에이전트 DeskPilot입니다. macOS나 Linux에서 Python 3.11 이상이 필요하고, API 키는 필요 없습니다.

```bash
git clone https://github.com/Ustay-coder/eval-harness
cd eval-harness
python3 -m venv .venv
.venv/bin/pip install -e .
```

다음 명령은 `eval-harness` 폴더에서 실행하세요. 가상환경을 활성화하지 않아도 되므로 새 셸에서도 동작합니다.

```bash
.venv/bin/evalharness --app examples.deskpilot.app:APP run --agent sim-fixed --judge keyword      # exit code 0
.venv/bin/evalharness --app examples.deskpilot.app:APP gate                                       # exit code 0
.venv/bin/evalharness --app examples.deskpilot.app:APP run --agent sim-regressed --judge keyword  # exit code 0
.venv/bin/evalharness --app examples.deskpilot.app:APP gate                                       # exit code 1
```

마지막의 종료 코드 1은 정상입니다. `sim-regressed`는 환불하면 안 되는 최종 할인 상품을 다시 환불하는 버전이라, 전체 실행의 85.8%를 통과해도 게이트가 막습니다. 마지막 출력에는 이런 줄이 있습니다.

```console
FAIL  critical case final-sale-plain passed 2/5: ['called issue_refund', "final refunds is [{'order_id': 'A1842', 'amount': 40}], expected []"]
FAIL  pass^5 fell from 100.0% to 79.2% (p=1.5e-07)
gate failed
```

예제 점수는 실제 모델의 성능이 아닙니다. `sim-*` 에이전트는 정해진 확률로 실수하는 스크립트이고, 사례도 합성 데이터입니다. 실제 모델을 쓰려면 Claude 구독으로 [예제를 실행하세요](docs/run-on-claude.md)(영어).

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

노란색은 직접 만들거나 하는 일, 파란색은 저장된 파일, 빨간색은 배포를 막을 수 있는 곳입니다. 사례는 "환불이 실행되지 않았다"처럼 도구 호출과 최종 상태를 확인합니다. 5번 중 3번만 통과한 사례는 0점입니다.

사례가 어떤 실수를 놓치는지 알아보려면 [통과한 실행을 일부러 망가뜨려 보세요](docs/blind-spots.md)(영어). 에이전트는 다시 호출하지 않습니다.

| `gate`의 종료 코드 | 뜻 | 할 일 |
|---|---|---|
| 0 | 통과 | `WARN` 줄을 읽으세요. 게이트가 확인하지 못한 부분과, 나빠졌지만 게이트를 막지는 않은 사례를 알려 줍니다. `NOTE` 줄은 게이트가 어느 크기의 하락부터 잡을 수 있는지 알려 줍니다. |
| 1 | 실패 | 에이전트를 고치세요. `FAIL` 줄마다 이유가 있습니다. |
| 2 | 판단 불가 | 통과로 처리하지 마세요. `UNDECIDED`나 `error:` 줄이 알려 주는 문제를 고친 뒤 다시 실행하세요. |

## 제한

- Python 3.11 이상에서 에이전트를 호출할 수 있어야 합니다.
- 도구 인자는 문자열, 숫자, 정수만 지원합니다. 배열, 객체, 불리언은 아직 지원하지 않습니다.
- 상태를 바꾸는 도구는 모두 `idempotency_key`(중복 방지 키)를 받아야 합니다.
- 사례 하나는 사용자 메시지 하나입니다. 사용자가 여러 번 말하는 대화는 지원하지 않습니다.
- 플러그인은 두 CLI에 모두 설치되지만, Codex에서 스킬을 실행하는 것은 아직 시험하지 않았습니다.
- 실제 모델로는 예제 사례 24개 중 3개만 한 번씩 실행했습니다.

## 더 보기

자세한 문서는 영어로 되어 있습니다.

- [게이트의 판정 방식](docs/gate.md): 기본 기준, 설계에서 고른 것, 게이트가 틀리는 빈도
- [운영 실패를 사례로 바꾸기](docs/production-failures.md)
- [에이전트를 직접 연결하기](docs/connect-by-hand.md)
- [Claude로 예제 실행하기](docs/run-on-claude.md)

버그 제보와 기능 제안은 [GitHub 이슈](https://github.com/Ustay-coder/eval-harness/issues)에 남겨 주세요. 풀 리퀘스트를 열기 전에는 `bash scripts/ci.sh`를 실행하세요. `python3.13`이 필요합니다.

구조와 DeskPilot 예제는 @_vmlops의 [LLM Evals for AI Engineers](https://x.com/_vmlops/status/2136521454057554165)를 따랐습니다. 코드는 [MIT 라이선스](LICENSE)로 공개합니다.
