# 개발 일지: PPO 2단계 PR 2, PPO 학습 경로와 같은 조건 비교 학습

- 날짜: 2026-12-18
- 범위: `docs/ppo-integration-plan.md` 3-1·3-2의 PPO 부분, 3-3 테스트, 6장 2번(약한 봇 40만 스텝, PPO 3시드 + DQN 3시드). self-play 풀 학습과 PPO 보정·`verify_elo`·직접 대결은 다음 PR이다
- 기반: PR 1(`Dongjin-1203/ppo-refactor`, `6037e18`)

---

## 1. 목적

알고리즘 우열을 비교한다(오너 결정 2번 B). DQN도 지금 환경에서 다시 학습해 PPO와 같은 스텝 예산, 같은 상대, 같은 시드 3개, 같은 보조 보상(0.05에서 감쇠, 결정 5번 A)으로 돌린다. 배포 때 PPO가 argmax($T=0$)로 움직일지 학습된 확률($T=1$)로 움직일지(결정 1번)는 정하지 않았으므로, 학습 중 평가는 둘 다 기록하고 최고 모델도 온도마다 따로 남긴다.

## 2. 바뀐 점

| 위치 | 내용 |
|---|---|
| `train.py` | `--algo ppo`: SB3 `PPO`, `activation_fn=nn.ReLU` 강제. PPO 전용 인자(`--n-steps` 256, `--n-epochs` 10, `--gae-lambda` 0.95, `--clip-range` 0.2, `--ent-coef` 0.01, `--target-kl` 없음). 다른 알고리즘 전용 인자는 양방향으로 오류. 공용 인자(lr 2.5e-4, γ 0.99, batch 256, 망 256×256)는 두 알고리즘이 같다 |
| `train.py` 이어서 학습 | 체크포인트의 알고리즘(SB3 zip에 저장된 하이퍼파라미터로 판별)이 `--algo`와 다르면 오류. PPO는 `custom_objects`로 rollout 설정을 바꿔 이어서 학습하고 Tanh 체크포인트는 거부 |
| `train.py` 최고 모델 | `--select-temperatures`의 온도마다 최고 체크포인트. DQN 기본 `0`(지금과 같은 `best.zip`, `onnx`, `eval/`), PPO 기본 `0,1`(`best_t0.zip`·`best_t1.zip`, `onnx_t0`·`onnx_t1`, `eval_t0/`·`eval_t1/`) |
| `train.py` 태그 | `seed`, `steps`, `n_envs`, `touch_reward`, `anneal_frac`, `eval_points`, `init_from`, `--tag KEY=VALUE` |
| `export.py` | bias 입력이 없는 Gemm은 0으로 채운다. 출력 이름 `scores`. manifest `algo`. `volley-export --algo`, 생략하면 실행의 `algo` 태그(`double-dqn`은 `dqn`), 다르거나 둘 다 없으면 오류 |
| `calibrate.py` | 배포는 `algo="dqn"`. 태그가 PPO인 모델은 거부(알고리즘별 격자는 다음 PR) |
| 웹 | `ScoreNetwork`, `ModelEntry.algo?`, 주석. 계산은 그대로 |

학습 중 표집 평가는 PR 1의 `make_policy()`(평가 시드로 만든 전용 numpy 생성기)를 쓴다. 계획 3장의 전용 `torch.Generator`와 같은 성질이고, 웹·스냅샷·보정과 같은 표집 함수를 쓰기 위해 그대로 두었다. `test_sampling_evaluation_leaves_the_next_rollouts_unchanged`가 같은 시드의 PPO 두 번(한쪽만 rollout 중간에 argmax·$T=1$ 평가)에서 rollout 5개의 행동과 관측이 모두 같은지 본다. 표집을 torch 전역 난수로 바꾸면 이 테스트가 실패한다(64개 중 19개 행동이 달라짐).

## 3. 처리 속도와 실행 시간

이 PC(CPU 8코어, GPU 없음), 8환경.

| 측정 | DQN | PPO |
|---|---|---|
| 5만 스텝 단독, 2만~5만 스텝 구간 | 약 600스텝/초 | 약 830스텝/초 |
| 5만 스텝 두 개 동시, 같은 구간 | 약 455스텝/초 | 약 650스텝/초 |
| 40만 스텝 본 실행(두 개 동시), 실행 전체 누적 | 1,496~1,765스텝/초 | 2,283~2,418스텝/초 |

5만 스텝 측정으로는 2개 병렬에 45~50분(순차 약 69분)을 예상했지만, 본 실행은 11:09:02에 시작해 11:21:23에 끝났다(약 12분, 실행 하나에 DQN 3.9~4.6분, PPO 2.9~3.1분). 측정 때 속도가 낮았던 원인은 확인하지 못했다.

첫 시작 때 PPO 시드 0은 9초 만에 멈췄다. 이 worktree에 `ml/mlflow.db`가 없어서 두 실행이 동시에 스키마를 만들다 `duplicate column name: step`으로 충돌했다. 학습 코드와 관계없고, 다른 두 줄이 끝난 뒤 같은 명령으로 다시 돌렸다. 실패한 실행은 MLflow에 남지 않았다.

## 4. 결과 (학습 중 60랠리 평가)

명령(시드 `S` = 0, 1, 2, `ALGO` = dqn, ppo):

```bash
uv run volley-train --algo ALGO --seed S --opponent weak --steps 400000 --touch-reward 0.05 --anneal-frac 0.5 \
  --experiment volley-compare-stage1 --run-name stage1-ALGO-sS --tag comparison=stage1-weak-400k
```

여섯 실행 모두 태그가 `opponent=weak, steps=400000, touch_reward=0.05, anneal_frac=0.5, n_envs=8, eval_points=60, init_from=none, comparison=stage1-weak-400k`로 같고 `seed`만 0·1·2다. PPO는 rollout 2,048 단위라 401,408스텝에서 멈췄다. 무효 평가는 없었다.

| 실행 | 최고 Elo (스텝) | 마지막 평가 Elo | 5만 스텝마다 Elo |
|---|---|---|---|
| DQN s0 | 1515 (25만) | 1334 | 185 859 999 1229 1515 1219 1417 1321 |
| DQN s1 | 1461 (35만) | 1381 | 385 964 1124 1308 1349 1438 1461 1381 |
| DQN s2 | 1590 (35만) | 1210 | 718 852 936 1334 1283 1250 1590 1334 |
| PPO s0 $T=0$ | 1349 (20만) | 1156 | 859 985 1165 1349 1174 1093 1085 1156 |
| PPO s1 $T=0$ | 1417 (15만) | 1283 | 859 922 1417 1295 1174 1261 1239 1261 |
| PPO s2 $T=0$ | 1838 (30만) | 1515 | 852 1283 1549 1438 1486 1838 1461 1590 |
| PPO s0 $T=1$ | 1140 (40만) | 1048 | 744 1020 1070 1085 1093 964 1048 1140 |
| PPO s1 $T=1$ | 1272 (15만) | 1272 | 880 1020 1272 1272 1250 1219 1229 1261 |
| PPO s2 $T=1$ | 1486 (40만) | 1438 | 873 1078 1349 1349 1364 1381 1438 1486 |

| 묶음 | 최고 Elo 평균 (시드 간 표준편차) | 마지막 평가 평균 |
|---|---|---|
| DQN | 1522 (53) | 1308 |
| PPO $T=0$ | 1535 (216) | 1318 |
| PPO $T=1$ | 1299 (143) | 1253 |

관찰:

- 평균으로는 DQN과 PPO $T=0$이 비슷하다. PPO는 시드 간 차이가 크다(s2 1838, s0 1349).
- PPO는 초반이 빠르다. 5만 스텝 Elo가 세 시드 모두 850 이상이고, DQN은 185~718이다. DQN은 2만 스텝까지 학습하지 않고, 탐험률이 12만 스텝(전체의 30%)에 걸쳐 1.0에서 0.03으로 내려간다.
- PPO $T=1$은 $T=0$보다 낮지만 덜 흔들린다.
- "최고 Elo"는 평가 9번 중 최댓값이라 위로 치우친다. 마지막 평가는 봇마다 60랠리라 잡음이 크다.

**이 표로 우열을 정하지 않는다.** 최종 판단은 다음 PR에서 ONNX로 내보낸 모델을 `verify_elo()`(시드 8개 × 봇마다 300랠리)로 잰다. 체크포인트는 이 PC의 `ml/mlflow.db` 실험 `volley-compare-stage1`에 있다(DQN `sb3/best.zip`, PPO `sb3/best_t0.zip`·`sb3/best_t1.zip`).

## 5. 남은 일

- 다음 PR: 위 9개 최고 모델을 `verify_elo()`로 재기, PPO용 온도 격자와 기준 온도, 챔피언 직접 대결
- self-play 풀 학습(계획 6장 3번)
- 배포 기본 온도(결정 1번), PPO를 웹에 넣는 방식(결정 3번)
