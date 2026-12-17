# PPO 2단계 계획: 기존 파이프라인에 넣기

- 상태: 계획. 코드는 아직 바꾸지 않았다. 오너가 1단계 노트북(`ml/notebooks/`)을 본 뒤 시작한다
- 확인 기준: `ml/src`는 `main`의 커밋 `003d324`(마지막 변경 `8a89f00`), SB3 2.9.2, torch 2.15.0
- 표시: **[실행 확인]** 은 작은 모델로 직접 돌려 본 것, 나머지는 코드를 읽고 확인한 것이다

## 1. 결론

1. **구현은 SB3 `PPO`를 쓴다.** 노트북의 직접 구현은 공부용으로 둔다. `VolleyEnv`, MLflow 콜백, 병렬 환경을 그대로 쓸 수 있고, 절단 시 bootstrap도 SB3가 처리한다.
2. **학습 쪽은 여러 곳을 바꿔야 하지만 웹 쪽은 거의 그대로다.** 정책망을 9개 출력의 ReLU MLP로 내보내면 `.bin`, manifest, 브라우저 계산이 DQN과 같다.
3. **온도 손잡이는 코드가 그대로 돌지만 값은 다시 정해야 한다.** Q값용 온도 격자(0~0.3)는 logits에 맞지 않는다 (4장).

## 2. 전달받은 전제 확인

"스냅샷, ONNX 내보내기, 모델 로드, 학습이 모두 DQN의 `q_net`을 전제로 한다"고 전달받았다. 실제로는 정도가 다르다.

| 파일 | 실제 | 판정 |
|---|---|---|
| `train.py` | `model.q_net`, `exploration_rate`, `DoubleDQN` 생성과 로드, DQN 하이퍼파라미터에 직접 의존 | 맞다 |
| `evaluate.py` | `main()`만 `DQN.load`를 쓴다. PPO 파일을 넣으면 `AttributeError`가 난다 **[실행 확인]**. 평가 함수 `play_points()`, `evaluate_policy()`는 `obs -> action` 함수만 받는다 | CLI만 해당 |
| `opponents.py` | 이름은 `q_net`이지만 "관측 → 점수 9개"인 모듈이면 무엇이든 돈다. PPO 정책망도 스냅샷으로 동작했다 **[실행 확인]**. 다만 **항상 argmax**다 | 이름만 DQN. 행동 선택이 문제다 |
| `export.py` | `export_onnx()`도 9개 출력 모듈이면 된다. PPO 정책망만 떼어 넣으면 웹 배포 파일까지 만들어졌다 **[실행 확인]**. SB3의 policy 객체를 통째로 넣으면 실패한다 **[실행 확인]** | 떼어 내는 코드만 필요 |

전달받은 목록에 **빠져 있던 곳**은 셋이다.

- `calibrate.py`: 온도 격자와 조합 선택 규칙이 Q값을 전제로 한다 (4장)
- `tracking.py`: MLflow 실험 이름이 `volley-dqn`으로 고정돼 있다
- 챔피언 교체 조건(design.md 4-2의 "현 챔피언 상대 400경기, 승률 55%")을 **실행하는 코드가 없다.** 지금 평가는 규칙 봇 상대뿐이다

## 3. 바꿀 곳

### 3-1. 학습 (`ml/src/volley_ml/`)

| 파일: 위치 | 바꿀 내용 |
|---|---|
| 새 `policies.py` | `score_net(model) -> nn.Module`: DQN이면 `model.q_net`, PPO면 `nn.Sequential(*model.policy.mlp_extractor.policy_net, model.policy.action_net)`. 스냅샷과 내보내기가 함께 쓴다. `load_model(path, algo)`도 여기 둔다 |
| `train.py: main()` 인자 | `--algo {dqn,ppo}` 추가(기본 `dqn`). PPO용 `--n-steps`, `--n-epochs`, `--gae-lambda`, `--clip-range`, `--ent-coef`, `--target-kl` 추가. DQN 전용 인자는 PPO에서 쓰면 오류로 알린다 |
| `train.py: main()` `hyper` | 알고리즘별로 나눈다. `buffer_size`, `learning_starts`, `exploration_*`, `target_update_interval`, `train_freq`, `gradient_steps`는 PPO에 없다 |
| `train.py: main()` 생성 | PPO는 `policy_kwargs={"net_arch": net, "activation_fn": nn.ReLU}`가 **필수**다. SB3 기본값은 Tanh인데 `onnx_to_mlp()`와 웹은 ReLU만 받는다 **[실행 확인: Tanh는 `expected Relu`로 거부됨]** |
| `train.py: main()` 이어서 학습 | `DoubleDQN.load`를 알고리즘별로 나눈다. PPO도 `custom_objects`로 `n_steps`, `clip_range` 등을 바꿔 이어서 학습할 수 있다 **[실행 확인]**. **DQN 체크포인트에서 PPO로 이어서 학습하지는 않는다** (Q값을 logits로 쓸 근거가 없다) |
| `train.py: main()` 끝 | `best.q_net` 대신 `score_net(best)`. MLflow 태그 `algo`를 인자에서 가져온다 |
| `train.py: MlflowCallback._on_step()` | `self.model.exploration_rate`는 PPO에 없어 첫 로그에서 실패한다. PPO는 `train/approx_kl`, `train/clip_fraction`, `train/entropy_loss`, `train/explained_variance`, `train/value_loss`를 기록한다 |
| `train.py: MlflowCallback._add_snapshot()` | `self.model.q_net` 대신 `score_net(self.model)`. 파라미터를 공유하므로 지금처럼 `deepcopy`해야 한다 |
| `train.py: MlflowCallback._evaluate()` | 지금은 `deterministic=True`(argmax) 고정이다. PPO는 표집 성능도 함께 기록한다. 어느 쪽으로 최고 모델을 고를지는 결정 1번 |
| `opponents.py: QNetOpponent` | `temperature` 인자를 추가한다(0 = 지금처럼 argmax). PPO 스냅샷을 argmax로만 두면 학습 중인 확률적 정책과 **다른 상대**가 된다. 난수는 전역 `random` 대신 시드를 받은 생성기를 쓴다. 이름은 `NetOpponent`로 바꾸는 편이 맞다 |
| `opponents.py: OpponentPool.add_snapshot()`, `env.py: add_snapshot()` | 인자 이름 `q_net`을 `net`으로 바꾸고 온도를 넘긴다 |
| `evaluate.py: main()` | `--algo`, `--stochastic` 추가 |
| `tracking.py` | 실험 이름을 `volley-ppo`로 나누거나 공용 이름으로 바꾼다. `setup_mlflow(experiment)` 인자가 이미 있다 |

`num_timesteps`와 `--steps`는 DQN과 같은 단위(모든 환경의 결정 수 합)다. 다만 PPO는 `n_steps × n_envs` 단위로 멈추므로 조금 넘친다 **[실행 확인: 200을 요청하면 256]**.

### 3-2. 내보내기와 웹

| 파일: 위치 | 바꿀 내용 |
|---|---|
| `export.py: export_onnx()` | `score_net()` 결과를 넘기면 된다. 출력 이름 `q`는 이 함수의 자체 검증에만 쓰이므로 `scores`로 바꿔도 된다 |
| `export.py: onnx_to_mlp()` | **학습 전 PPO 모델을 넣으면 `IndexError`가 난다 [실행 확인].** SB3가 bias를 0으로 초기화하면 ONNX 최적화가 bias 입력을 지우기 때문이다. 학습한 모델은 괜찮았다. 테스트가 헷갈리지 않게 bias가 없으면 0으로 채운다 |
| `export.py: deploy_to_web()`, `models.ts: ModelEntry` | manifest에 `algo`(`dqn`/`ppo`)를 추가한다. 온도의 뜻이 다르기 때문이다. 없으면 `dqn`으로 본다 |
| `controllers.ts: chooseAction()`, `models.ts: QNetwork` | 계산은 그대로다. 주석과 이름만 "Q값"에서 "행동 점수"로 바꾼다 |
| critic | 내보내지 않는다. 행동을 고르는 데 쓰지 않는다 |

### 3-3. 테스트 (`ml/tests/test_env.py`)

- PPO(ReLU)를 짧게 학습 → `score_net` → ONNX → `deploy_to_web` 왕복이 일치한다
- Tanh 정책은 거부된다, bias가 0인 모델도 내보내진다
- `NetOpponent(temperature=1)`의 행동 비율이 softmax와 맞고, 같은 시드면 같은 행동이 나온다

## 4. 온도 손잡이를 logits에 써도 되나

**방식은 맞다. 값과 선택 규칙은 바꿔야 한다.**

- DQN: `softmax(Q/T)`. Q는 득실점 단위라 $T$에 자연스러운 기준값이 없다.
- PPO: `softmax(logits/T)`. $T=1$이 학습된 정책 그대로고, $T=0$은 argmax, $T>1$은 더 무작위다. Q값보다 오히려 해석이 분명하다.

노트북 3편 3-5절에서 잰 득점률이다 (노트북의 직접 구현 PPO 30만 스텝 시드 0, 배포된 1단계 DQN, 약한 봇 상대 200랠리씩). 최종 모델로는 다시 재야 한다.

| 온도 $T$ | 0 | 0.05 | 0.1 | 0.2 | 0.3 | 1 | 1.5 | 2 | 3 | 5 |
|---|---|---|---|---|---|---|---|---|---|---|
| PPO logits | 0.995 | 1.000 | 1.000 | 0.990 | 0.990 | 0.910 | 0.810 | 0.690 | 0.525 | 0.325 |
| DQN Q값 | 1.000 | 0.870 | 0.575 | 0.365 | 0.260 | 0.135 | 0.045 | 0.070 | 0.045 | 0.030 |

지금 격자의 최댓값 0.3에서도 PPO는 0.990이다. 1위와 2위 행동의 차이(중앙값)가 logits는 1.237, Q값은 0.010으로 척도가 다르기 때문이다.

바꿀 곳은 `calibrate.py`다.

| 위치 | 문제 | 제안 |
|---|---|---|
| `TEMPERATURES = (0, 0.05, 0.1, 0.2, 0.3)` | 모두 1보다 작아서, $T=1$(학습된 정책)보다 **더 무작위로 만드는 값이 하나도 없다** | 알고리즘별 격자. PPO는 `(0, 1, 1.5, 2, 3, 5)`에서 시작해 실측으로 좁힌다 |
| `pick()`의 "온도가 낮은 것 우선" | $T=0$이 "손잡이 없음"이라는 전제다. PPO의 손잡이 없는 상태는 $T=1$일 수도 있다 | 기준 온도(DQN 0, PPO 0 또는 1)에서 가까운 것 우선. 결정 1번에 따른다 |
| `calibrate()`의 `unmodified` (champion 선정) | `temperature == 0`만 본다 | 위와 같은 기준 온도를 쓴다 |

난이도를 낮출 때 **반응 지연을 먼저 쓰는 원칙은 그대로 둔다.** 온도를 올리면 PPO도 "무작위로 보이는" 문제는 같다.

## 5. DQN과 비교하는 방법

- **Elo는 수정된 공동 최대우도 계산을 쓴다** (`evaluate.py: elo_from_results`, 커밋 `8a89f00`). 그 전에 기록된 MLflow의 `eval/elo`, `best/elo`와 바로 비교하지 않는다.
- 배포된 DQN의 기준값은 `manifest.json`의 쉬움 919, 보통 1085, 어려움 1258, 최강 1746이다. 이 값은 `calibrate.py: verify_elo()`(시드 8개 × 봇마다 300랠리, 웹 컨트롤러 재현)로 잰 것이므로, PPO도 ONNX로 내보낸 뒤 **같은 함수로** 잰다. 학습 중의 60랠리 평가와 섞지 않는다.
- 배포된 DQN은 학습 한 번의 결과이고 4번째 터치 반칙 보상을 고치기 전의 환경에서 학습했다. **알고리즘 우열**을 말하려면 DQN도 지금 환경에서 같은 스텝 수, 같은 상대, 같은 시드 수로 다시 학습해야 한다. **배포할 모델을 고르는 것**이 목적이면 재학습 없이 위 기준값과 비교해도 된다.
- 랠리를 다 채웠는지 확인한다. 두 쪽이 모두 결정적이면 랠리가 끝나지 않을 수 있다. 배포된 최강 모델을 강한 봇과 300랠리 붙였더니(평가 시드 50000) `play_points()`의 기본 한도인 결정 3만 번 안에 **102랠리만 끝났다 [실행 확인]**. 한도를 20만 번으로 늘린 별도 실행(150랠리 요청)에서도 102랠리에서 멈췄다 **[실행 확인]**. `evaluate_policy()`는 이때 조용히 적은 표본으로 계산하므로 부족하면 경고를 남기게 한다.

## 6. 진행 순서

1. **리팩터링**: `score_net`, `NetOpponent`, `--algo` 자리를 만들고 DQN 결과가 그대로인지 확인한다 (PR 1)
2. **PPO 학습 경로와 테스트**: 약한 봇 40만 스텝으로 1단계 DQN과 같은 조건에서 시드 3개 (PR 2)
3. **self-play 풀 학습**: 1단계 최고 모델에서 이어서. 스냅샷은 표집으로 행동한다
4. **보정과 비교**: PPO용 온도 격자, `verify_elo`, 현 챔피언과 직접 대결 코드 (PR 3)
5. 오너 확인 뒤 웹 배포

## 7. 오너가 결정할 것

| # | 결정 | 선택지 | 제안 |
|---|---|---|---|
| 1 | PPO를 배포할 때의 기본 행동 방식 | A. argmax ($T=0$) / B. 학습된 확률대로 ($T=1$) | 둘 다 재 보고 정한다. B는 매번 다르게 움직여 사람이 외우기 어렵고, 위의 끝나지 않는 랠리도 줄일 것으로 예상한다(확인 전) |
| 2 | 비교의 목적 | A. 배포할 모델 고르기 / B. 알고리즘 우열 비교 | B까지 하려면 DQN 재학습이 시드 수만큼 필요하다 |
| 3 | PPO를 웹에 넣는 방식 | A. 4단계 중 일부를 교체 / B. 별도 상대로 추가 | 챔피언 교체 조건을 통과할 때만 A |
| 4 | 챔피언 교체 조건의 직접 대결 코드 | A. 2단계에 포함 / B. 나중에 | A. 코드가 없어서 지금은 조건을 검사할 수 없다 |
| 5 | 보조 보상(`--touch-reward`) | A. DQN과 같게 0.05에서 감쇠 / B. 0 | 같은 조건 비교면 A. 노트북의 PPO는 0으로도 약한 봇을 상대로 학습됐다 |

## 8. 확인하다 발견한 것 (PPO와 별개)

**스냅샷 상대의 결정 주기가 랠리 시작과 맞지 않는다.** `QNetOpponent`의 카운터는 경기가 시작할 때만 0이 된다. 에이전트는 득점이 나면 4프레임을 다 채우지 않고 멈추므로, 다음 랠리부터 스냅샷 상대는 최대 3프레임 동안 **이전 랠리의 행동을 계속 누른다.** 임의 초기화한 스냅샷을 무작위 에이전트와 5,000결정(209랠리, 시드 0) 붙여 랠리 첫 프레임의 카운터(4로 나눈 나머지)를 세니 0, 1, 2, 3이 52, 48, 53, 56번이었다 **[실행 확인]**. 0일 때만 주기가 맞는다. 웹 컨트롤러와 `calibrate.py: WebAgent`는 서브마다 0으로 맞춘다(devlog 5-2).

self-play 상대가 실제보다 약간 불리해지는 문제라 규칙 봇 상대 평가와 배포 모델의 표시 Elo에는 영향이 없다. 고치면 self-play 학습 조건이 바뀌므로 2단계 리팩터링 때 함께 고치고 기록하는 것을 제안한다.
