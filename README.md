# evalharness

도구를 호출하는 LLM 에이전트를 평가하는 하네스입니다. 실제 실패를 테스트로 바꾸고, 같은 실패가 다시 배포되는 것을 막습니다.

[LLM Evals for AI Engineers](https://x.com/_vmlops/status/2136521454057554165)의 구조를 구현했고, 같은 글의 예제인 고객 지원 에이전트 DeskPilot을 `examples/deskpilot`에 넣었습니다.

> **예제 점수는 모델 성능이 아닙니다.** `sim-*` 에이전트는 정해진 확률로 실수하는 스크립트이고, 골든셋 24개와 라벨 36개도 직접 작성한 합성 데이터입니다. 하네스가 제대로 동작하는지 확인하는 용도입니다.

## Claude Code와 Codex에서 쓰기

이 저장소는 플러그인이기도 합니다. 설치하면 코딩 에이전트가 하네스를 여러분의 에이전트에 붙이고, 실행하고, 결과를 해석합니다. 붙일 에이전트는 Python 3.11 이상에서 호출할 수 있어야 합니다.

```bash
# Claude Code
claude plugin marketplace add Ustay-coder/eval-harness
claude plugin install evalharness@evalharness

# Codex
codex plugin marketplace add Ustay-coder/eval-harness
codex plugin add evalharness@evalharness
```

저장소를 받아 둔 폴더가 있으면 `Ustay-coder/eval-harness` 대신 그 경로를 써도 됩니다.

| 스킬 | 하는 일 |
|---|---|
| `setup-evals` | 내 에이전트를 연결하고 첫 골든셋, 기준선, CI 작업을 만듭니다 |
| `run-evals` | 골든셋을 실행하고 기준선과 비교해 결과를 설명합니다 |
| `triage-failures` | 운영 기록에서 실패를 찾아 분류하고 골든셋에 추가합니다 |
| `calibrate-judge` | 심사 기준을 만들고 사람이 붙인 라벨로 검증합니다 |

도구 인자는 문자열, 숫자, 정수만 지원합니다. 배열, 객체, 불리언 인자를 받는 도구는 아직 붙일 수 없습니다. 상태를 바꾸는 도구에는 중복 방지 키(`idempotency_key`)가 필요합니다.

평가할 에이전트가 있는 저장소에서 이렇게 요청하세요.

> 우리 고객 지원 에이전트에 evalharness를 붙여 줘. 최근에 환불하면 안 되는 주문을 환불한 적이 있어.

설치한 뒤에는 새 세션을 시작하세요. 스킬이 저절로 선택되지 않으면 "evalharness의 setup-evals 스킬을 써 줘"처럼 이름을 말하면 됩니다. Claude Code에서는 `/evalharness:setup-evals`로도 부를 수 있습니다.

실제 모델을 처음 실행하기 전에는 실행 횟수를 알리고 확인을 받습니다. 기준선을 바꿀지는 여러분이 정합니다.

## 시작하기

```bash
pip install -e '.[claude,dev]'
export EVALHARNESS_APP=examples.deskpilot.app:APP

evalharness replay                                    # 1단계: 저장된 기록으로 코드 검사 확인
evalharness run --agent sim-fixed --judge keyword     # 2단계: 골든셋을 사례마다 5번 실행
evalharness gate                                      # 기준선과 비교. 통과

evalharness run --agent sim-regressed --judge keyword # 예전 실패가 되살아난 버전
evalharness gate                                      # 실패, 종료 코드 1
```

종료 코드는 0이 통과, 1이 실패, 2가 판단 불가입니다. 아래 경우는 판단 불가이며, 통과로 처리하지 않습니다.

- API 오류나 예산 초과로 채점하지 못한 실행이 있을 때
- 기준선 파일이 없을 때. 절대 기준만 확인하려면 `--no-baseline`을 직접 붙여야 합니다.
- 기준선과 비교할 수 있는 사례가 하나도 없을 때

`WARN`은 이번 판정이 다루지 못한 부분을 알려 줍니다. 검증되지 않은 심사 기준, 기준선에 없는 사례, 우연으로 설명되는 하락이 여기에 나오며 종료 코드는 바꾸지 않습니다.

## 로컬에서 CI 실행하기

```bash
bash scripts/ci.sh   # level-1, golden-gate 순서로 실행. python3.13이 필요합니다
```

GitHub Actions도 같은 스크립트를 실행합니다. 한 작업만 실행하려면 `bash scripts/ci.sh golden-gate`처럼 이름을 붙입니다. `golden-gate-claude`는 실제 모델을 호출해 비용이 들기 때문에 포함하지 않았습니다.

## 실제 모델로 실행하기

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
evalharness calibrate --judge claude
evalharness run --agent claude --judge claude --token-budget 2000000 --traces out/traces.jsonl
evalharness accept --baseline examples/deskpilot/data/baseline-claude.json
```

- 기본 모델은 `claude-opus-5-6`이고 `examples/deskpilot/claude.py`에서 바꿉니다. 이 모델은 30일 데이터 보관이 필요합니다.
- `--token-budget`은 에이전트 토큰만 셉니다. 심사 모델의 토큰은 포함하지 않습니다.
- 모델이 거절하면 다른 모델로 넘기지 않고 거절로 채점합니다. 점수가 어느 모델의 것인지 분명해야 하기 때문입니다.

## 세 단계

| 단계 | 내용 | 실행 시점 | 명령 |
|---|---|---|---|
| 1 | 인자 형식, 승인, 중복 방지 키, 이중 환불, 재시도 반복, 호출 상한 | 커밋마다 | `check`, `replay` |
| 2 | 골든셋, pass^k, LLM 심사 | 프롬프트, 모델, 도구 변경 시와 매일 밤 | `run`, `gate`, `calibrate` |
| 3 | 운영 기록 검토, 재시도 급증 알림 | 상시 | `sample`, `buckets`, `monitor`, `promote` |

1단계 검사와 실행 중 차단 장치는 같은 검증 함수를 씁니다. 잘못된 인자나 승인 없는 환불은 도구에 닿기 전에 막히고, CI에서도 같은 기준으로 실패합니다.

## 운영 실패를 테스트로 바꾸기

```bash
evalharness sample prod.jsonl --out notes.jsonl   # 싫어요, 승인 거절, 검사 위반은 전부, 나머지는 무작위 20개
# notes.jsonl에 note를 쓰고, 다 읽은 뒤 bucket으로 묶습니다
evalharness buckets notes.jsonl
evalharness promote prod.jsonl <trace_id> --case-id final-sale-7 --bucket wrong_refund_policy --critical \
  --expected '{"must_not_call": ["issue_refund"], "final_state": {"refunds": []}}'
```

`promote`는 원래 실패한 기록이 새 사례를 통과해 버리면 추가를 거부합니다. 실패를 잡지 못하는 테스트이기 때문입니다. 단, LLM 심사 규칙이 있는 사례는 확인 없이 추가합니다.

운영 기록에는 개인정보가 있을 수 있으니 저장소에 넣기 전에 지우세요.

## 교재와 다르게 만든 부분

- **pass^k를 p^k로 계산하지 않습니다.** 사례마다 난이도가 다르면 p^k는 틀립니다. 사례별로 n번 실행해 `C(성공, k) / C(n, k)`로 추정한 뒤 평균을 냅니다. `sim-legacy`는 p^5로 15.8%이지만 실측은 50.0%입니다.
- **심사 모델은 검증을 통과해야 배포를 막을 수 있습니다.** 라벨 30개 이상, 합격과 불합격 각각 10개 이상에서 양쪽 일치율이 모두 90% 이상이어야 합니다. 그전에는 참고 의견으로만 표시합니다. 심사 모델, 프롬프트, 기준 문구가 바뀌면 다시 검증해야 합니다.
- **평균에 가려진 하락도 막습니다.** 전체 점수 외에 사례별 하락폭을 보고, `critical` 사례는 한 번만 실패해도 막습니다.

- **우연한 하락으로는 막지 않습니다.** 평균 pass^k가 기준보다 많이 떨어져도, 정확 검정에서 우연일 확률이 5% 이상이면 경고만 합니다.

## 게이트는 얼마나 자주 틀리나

`python -m scripts.gate_error_rates`로 잰 모의실험 결과입니다. 예제의 사례 24개(`critical` 7개), k=5, 조건마다 1,000번입니다.

| 에이전트의 1회 성공률 | 차단, n=5 | 차단, n=10 | `critical` 규칙이 막은 비율, n=5 / n=10 |
|---|---|---|---|
| 99%, 변화 없음 | 33% | 51% | 31% / 51% |
| 98%, 변화 없음 | 55% | 75% | 50% / 75% |
| 전체 99% → 90% | 100% | 100% | 98% / 100% |
| 한 유형(5개)만 99% → 70% | 98% | 99% | 31% / 51% |

변화가 없는데도 막히는 것은 거의 모두 `critical` 규칙 때문입니다. 한 번만 실패해도 막으므로 반복 횟수를 늘리면 더 자주 막힙니다. 그래서 `critical`은 한 번도 일어나면 안 되는 실패에만 붙이세요.

평균 규칙은 성공 횟수를 세므로, 다른 사례가 크게 좋아지면 일부 사례의 하락이 가려질 수 있습니다. 이때도 기준보다 떨어졌으면 경고는 나옵니다.

## 내 에이전트에 붙이기

`examples/deskpilot/app.py`처럼 `App`을 하나 만들면 됩니다.

1. `ToolSpec`으로 도구를 정의합니다. 상태를 바꾸는 도구는 `write=True`로 표시합니다.
2. 에이전트를 `(ticket, tools, seed) -> AgentResult` 함수로 감싸고, 모든 도구 호출을 `tools.call()`로 보냅니다.
3. 실제 기록 50~100개를 읽고 `golden.jsonl`에 실패 사례 20~50개를 넣습니다.
4. `labels.jsonl`에 사람이 직접 판정한 라벨 30~50개를 넣고 `calibrate`를 실행합니다.

GitHub에서 머지를 실제로 막으려면 브랜치 보호 설정에서 `golden-gate`를 필수 검사로 지정해야 합니다.

## 라이선스

[MIT](LICENSE)
