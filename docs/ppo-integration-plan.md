# PPO 2단계 계획: 기존 파이프라인에 넣기

- 상태: 6장 1번(리팩터링)을 PR 1로 구현했다. 5-1의 규칙 1~4, 6과 8장의 결정 주기 문제도 함께 고쳤다. 구현 내용과 확인 결과는 `docs/devlog/2026-12-18_ppo-stage2-refactor.md`
- 6장 2번은 PR 2(`docs/devlog/2026-12-18_ppo-stage2-train.md`), 3·4번(self-play 풀 학습, 알고리즘별 보정, `verify_elo` 비교, 챔피언 직접 대결)은 PR 3(`docs/devlog/2026-12-18_ppo-stage3-compare.md`)이다. 2단계 끝 모델의 `verify_elo`는 세 시드 모두 DQN이 높았다. 다만 시작 체크포인트 스텝이 달라 누적 스텝이 시드마다 다르고(최대 20만) 2단계 상대는 각자의 스냅샷이라, 채택 확정은 Orca 승인 항목으로 남겼다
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
| `train.py: MlflowCallback._evaluate()` | 지금은 `deterministic=True`(argmax) 고정이다. PPO는 표집 성능도 함께 기록한다. 어느 쪽으로 최고 모델을 고를지는 결정 1번. **표집 평가는 학습 난수와 분리한다** (아래). 봇마다 끝난 랠리 수를 기록하고, 다 채우지 못한 평가로는 최고 모델을 바꾸지 않는다 (5-1) |
| `opponents.py: QNetOpponent` | `temperature` 인자를 추가한다(0 = 지금처럼 argmax). PPO 스냅샷을 argmax로만 두면 학습 중인 확률적 정책과 **다른 상대**가 된다. 난수는 전역 `random` 대신 시드를 받은 생성기를 쓴다. 이름은 `NetOpponent`로 바꾸는 편이 맞다 |
| `opponents.py: OpponentPool.add_snapshot()`, `env.py: add_snapshot()` | 인자 이름 `q_net`을 `net`으로 바꾸고 온도를 넘긴다 |
| `evaluate.py: main()` | `--algo`, `--stochastic` 추가 |
| `tracking.py` | 실험 이름을 `volley-ppo`로 나누거나 공용 이름으로 바꾼다. `setup_mlflow(experiment)` 인자가 이미 있다 |

**학습 중 표집 평가의 난수 분리.** SB3의 `predict(deterministic=False)`는 torch 전역 난수로 행동을 뽑는다. 그래서 평가를 하느냐 마느냐가 그 뒤의 학습 표집을 바꾼다. 작은 PPO(32×32, `n_steps=64`, 시드 0)에서 rollout이 끝날 때마다 `predict`를 50번 부르게 하고, 평가 없는 실행과 네 번째 rollout의 `rollout_buffer.actions`를 비교했다 **[실행 확인]**.

| 콜백에서 한 일 | 평가 없는 실행과 같은가 |
|---|---|
| `predict(deterministic=True)` (지금 방식) | 같다 |
| `predict(deterministic=False)` | **다르다** |
| `torch.random.fork_rng()` 안에서 표집 | 같다 |
| 전용 `torch.Generator`로 logits에서 직접 표집 | 같다 |

그래서 표집 평가는 전역 난수를 쓰지 않는다. 관측을 `obs_tensor, _ = policy.obs_to_tensor(obs)`로 바꾸고, `policy.get_distribution(obs_tensor).distribution.probs`(또는 `.logits.softmax(-1)`)를 평가 전용 `torch.Generator`(시드는 평가 시드에서 만든다)와 함께 `torch.multinomial(probs, 1, generator=g)`에 넘기는 방식을 제안한다. `torch.multinomial`은 음이 아닌 가중치를 받으므로 **logits를 그대로 넘기면 안 된다.** 넘기면 음수 때문에 `RuntimeError`가 난다 **[실행 확인]**. 위 표의 "전용 Generator" 행도 확률을 넘긴 실행이고, 이 방식에서는 다음 rollout의 행동과 관측이 모두 평가 없는 실행과 같았다 **[실행 확인]**. 평가 결과도 평가 시드만으로 재현된다. `fork_rng()`는 torch 난수만 되돌리므로, 평가 쪽이 numpy나 `random`을 쓰게 되면 그것도 따로 생성기를 둔다. 아래 3-3의 테스트로 지킨다.

`num_timesteps`와 `--steps`는 DQN과 같은 단위(모든 환경의 결정 수 합)다. 다만 PPO는 `n_steps × n_envs` 단위로 멈추므로 조금 넘친다 **[실행 확인: 200을 요청하면 256]**.

### 3-2. 내보내기와 웹

| 파일: 위치 | 바꿀 내용 |
|---|---|
| `export.py: export_onnx()` | `score_net()` 결과를 넘기면 된다. 출력 이름 `q`는 이 함수의 자체 검증에만 쓰이므로 `scores`로 바꿔도 된다 |
| `export.py: onnx_to_mlp()` | **학습 전 PPO 모델을 넣으면 `IndexError`가 난다 [실행 확인].** SB3가 bias를 0으로 초기화하면 ONNX 최적화가 bias 입력을 지우기 때문이다. 학습한 모델은 괜찮았다. 테스트가 헷갈리지 않게 bias가 없으면 0으로 채운다 |
| `export.py: deploy_to_web()`, `models.ts: ModelEntry` | `algo` 인자를 받아 manifest에 `algo`(`dqn`/`ppo`)를 쓴다. 온도의 뜻이 다르기 때문이다. manifest에 없으면 `dqn`으로 본다 |
| `export.py: main()` | 지금은 URI, 이름, 난이도, 손잡이만 넘긴다. `--algo {dqn,ppo}`를 추가하고, 생략하면 `get_model_info(uri).run_id`의 MLflow 태그 `algo`(`train.py`가 이미 쓴다)를 읽는다. 태그 `double-dqn`은 `dqn`으로 읽는다. 인자와 태그가 다르면 오류로 멈춘다. 태그도 인자도 없으면 오류다(조용히 `dqn`으로 두지 않는다). 결과를 `deploy_to_web(algo=...)`로 넘긴다 |
| `controllers.ts: chooseAction()`, `models.ts: QNetwork` | 계산은 그대로다. 주석과 이름만 "Q값"에서 "행동 점수"로 바꾼다 |
| critic | 내보내지 않는다. 행동을 고르는 데 쓰지 않는다 |

### 3-3. 테스트 (`ml/tests/test_env.py`)

- PPO(ReLU)를 짧게 학습 → `score_net` → ONNX → `deploy_to_web` 왕복이 일치한다
- Tanh 정책은 거부된다, bias가 0인 모델도 내보내진다
- `NetOpponent(temperature=1)`의 행동 비율이 softmax와 맞고, 같은 시드면 같은 행동이 나온다
- **평가 난수 분리:** 같은 시드로 PPO를 짧게 두 번 학습한다. 한쪽에만 표집 평가 콜백을 넣고, 평가 다음 rollout의 `rollout_buffer.actions`(와 `observations`)가 완전히 같은지 본다
- **완료 수:** 랠리가 끝나지 않는 상대(예: 공을 계속 받아 넘기는 고정 정책)로 `evaluate_policy`를 부르면 결과가 무효로 표시되고 `best.zip`이 바뀌지 않는다. 경기당 프레임 상한을 아주 작게 준 `play_vs_bot`이 다음 경기로 넘어가지 않고 바로 돌아오며, 상한에 걸린 경기 수와 무효 표시를 돌려준다. 무효 `Trial`은 `pick()`과 챔피언 후보에서 빠진다. 평가가 모두 무효인 짧은 학습은 `best.zip`을 읽지 않고 내보내기와 등록 없이 끝난다
- **algo 전달:** `algo` 태그가 `ppo`인 실행을 `volley-export`하면 manifest에 `algo: ppo`가 쓰이고, `--algo dqn`을 함께 주면 오류가 난다. 기존 manifest 항목은 그대로 남는다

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
| `TEMPERATURES = (0, 0.05, 0.1, 0.2, 0.3)` | 모두 1보다 작아서, $T=1$(학습된 정책)보다 **더 무작위로 만드는 값이 하나도 없다** | `TEMPERATURES_BY_ALGO = {"dqn": (0, 0.05, 0.1, 0.2, 0.3), "ppo": (0, 1, 1.5, 2, 3, 5)}`. PPO 값은 시작점이고 배포할 모델에서 실측으로 좁힌다 |
| 기준 온도 | 없다. 0이 "손잡이 없음"이라는 전제가 코드 곳곳에 있다 | `BASE_TEMPERATURE = {"dqn": 0, "ppo": 결정 1번(0 또는 1)}` |
| `main()`의 `--model name=uri` | 모델마다 알고리즘을 알 길이 없다 | `export.py`와 같은 방법으로 모델마다 `algo`를 정한다: `run_id`의 MLflow 태그를 읽는다. 태그가 없는 모델은 `--model-algo name=ppo`(반복 가능)로 명시한다. 태그와 `--model-algo`가 둘 다 있는데 다르면 오류이고(덮어쓰지 않는다), 둘 다 없어도 오류 |
| `calibrate()`의 격자 | 모든 모델이 같은 `temperatures`를 쓴다 | 모델마다 `TEMPERATURES_BY_ALGO[algo]`로 조합을 만든다. 같은 실행에 DQN과 PPO를 섞어 넣을 수 있다 |
| `Trial` | 알고리즘 필드가 없다 | `algo` 필드를 추가한다. `trials.json`, `chosen.json`에 남는다 |
| `pick()`의 "온도가 낮은 것 우선" | $T=0$이 "손잡이 없음"이라는 전제다. PPO의 손잡이 없는 상태는 $T=1$일 수도 있다 | 목표 범위 안에서 `abs(T - BASE_TEMPERATURE[t.algo])`가 작은 것 우선. 그다음 지연, 목표와의 거리 |
| `calibrate()`의 `unmodified` (champion 선정) | `temperature == 0`만 본다 | 모델마다 `temperature == BASE_TEMPERATURE[algo]`이고 지연 0인 조합 |
| `main()`의 `deploy_to_web(...)`, `knobs.{tier}` 태그 | `algo`가 없다 | `deploy_to_web(algo=t.algo)`, 태그 JSON에 `algo`를 넣는다 |

난이도를 낮출 때 **반응 지연을 먼저 쓰는 원칙은 그대로 둔다.** 온도를 올리면 PPO도 "무작위로 보이는" 문제는 같다.

**배포 경로는 두 가지로 나눈다.**

| 경로 | 지금 동작 | 쓰는 경우 |
|---|---|---|
| 교체: `volley-calibrate --deploy` | `.bin`과 `manifest.json`을 **모두 지운 뒤** 네 단계를 새로 쓰고 레지스트리 별칭을 옮긴다 | PPO가 단계 일부나 전부를 차지할 때(결정 3번 A) |
| 추가: `volley-export --id ... --algo ppo` | `deploy_to_web()`이 id 기준으로 덮어쓰거나 덧붙인다. 다른 항목과 별칭은 그대로다. **id는 manifest에 없는 새 값이어야 한다.** 기존 id(`volley-easy` 등)를 쓰면 그 상대를 덮어쓴다 | 기존 네 단계를 두고 PPO를 하나 더 넣을 때(결정 3번 B) |

추가 경로에는 웹 수정이 필요하다. `export.py`의 `--difficulty`와 웹의 `Difficulty` 타입이 `easy`/`normal`/`hard`/`champion` 네 값뿐이고, `VolleyGame.tsx`가 이 값으로 정렬하고 배지를 붙인다. 같은 난이도 값을 쓰면 단계가 두 개로 보인다. 별도 난이도 값(예: `extra`)을 추가하거나 manifest에 분류 필드를 두어야 한다. 교체 경로도 `calibrate`가 넘긴 PPO 모델만 다시 쓰므로, DQN과 PPO를 함께 보정하려면 두 모델을 한 번의 `--model`에 같이 넣는다.

## 5. DQN과 비교하는 방법

- **Elo는 수정된 공동 최대우도 계산을 쓴다** (`evaluate.py: elo_from_results`, 커밋 `8a89f00`). 그 전에 기록된 MLflow의 `eval/elo`, `best/elo`와 바로 비교하지 않는다.
- 배포된 DQN의 기준값은 `manifest.json`의 쉬움 919, 보통 1085, 어려움 1258, 최강 1746이다. 이 값은 `calibrate.py: verify_elo()`(시드 8개 × 봇마다 300랠리, 웹 컨트롤러 재현)로 잰 것이므로, PPO도 ONNX로 내보낸 뒤 **같은 함수로** 잰다. 학습 중의 60랠리 평가와 섞지 않는다.
- 배포된 DQN은 학습 한 번의 결과이고 4번째 터치 반칙 보상을 고치기 전의 환경에서 학습했다. **알고리즘 우열**을 말하려면 DQN도 지금 환경에서 같은 스텝 수, 같은 상대, 같은 시드 수로 다시 학습해야 한다. **배포할 모델을 고르는 것**이 목적이면 재학습 없이 위 기준값과 비교해도 된다.

### 5-1. 끝나지 않은 랠리와 경기

> PR 1에서 규칙 1~4, 6을 구현했다. 규칙 5는 직접 대결 코드와 함께 PR 3에서 한다. 이 규칙을 적용하면 배포된 최강 단계의 `verify_elo()`가 무효가 된다(devlog 2026-12-18 3장).
>
> PR 3에서 규칙 5를 구현했다. 보정 측정(`measure()`, `verify_elo()`)도 상한 경기의 진행 중 랠리만 빼고 계속하며, 뺀 랠리가 5%를 넘을 때만 무효로 본다. 배포된 최강 단계는 이 규칙으로 1746(4,800랠리 중 2랠리 제외)이다. 결정적 모델끼리의 직접 대결은 상한 경기가 17~45%라 5% 한도로는 무효였다. 한도는 정하지 않고 Orca 승인 항목으로 남겼다(devlog 2026-12-18_ppo-stage3-compare 3장, 6장).

두 쪽이 모두 결정적이면 랠리가 끝나지 않을 수 있다. 배포된 최강 모델을 강한 봇과 300랠리 붙였더니(평가 시드 50000) `play_points()`의 기본 한도인 결정 3만 번 안에 **102랠리만 끝났다 [실행 확인]**. 한도를 20만 번으로 늘린 별도 실행(150랠리 요청)에서도 102랠리에서 멈췄다 **[실행 확인]**.

지금 코드는 이것을 조용히 넘긴다.

- `MatchResult.share`는 끝난 랠리만 분모로 쓴다. 0랠리면 0.5를 돌려준다.
- `elo_from_results()`는 0랠리인 봇을 빼고 나머지 봇만으로 계산한다. 공동 최대우도라서 봇마다 랠리 수가 가중치가 되므로, 한쪽만 모자라도 Elo가 달라진다.
- `MlflowCallback._evaluate()`는 그 Elo가 이전 최고보다 높으면 `best.zip`을 저장한다.
- `calibrate.py: play_vs_bot()`은 한 경기가 `MAX_FRAMES_PER_GAME`(10분)에 걸리면 그 경기의 진행 중인 랠리를 버리고 다음 경기로 넘어가며, 그 횟수를 남기지 않는다. 한도는 경기마다만 있고 호출 전체의 한도는 없다. 그래서 상한 경기가 계속 무득점이면 `while won + lost < n_points`가 끝나지 않아 **함수가 돌아오지 않는다.** 이때는 `measure()`와 `verify_elo()`도 결과를 받지 못하므로 아래 재평가 규칙이 시작될 수도 없다. 돌아오는 경우에도 `verify_elo()`는 결과를 그대로 합친다.
- `train.py: main()`은 학습이 끝나면 `best.zip`이 있다고 보고 바로 읽는다. `_evaluate()`가 한 번도 저장하지 않았으면(평가가 없었거나 Elo가 NaN이면 `elo > best_elo`가 거짓이다) `log_artifact`에서 파일이 없어 멈춘다.

규칙을 다음처럼 정한다.

1. **반드시 돌아오게 한다:** `play_vs_bot()`은 경기 하나가 `MAX_FRAMES_PER_GAME`에 걸리면 **다음 경기로 넘어가지 않고 그 자리에서 돌아온다.** 반환값에 끝난 랠리 수, 요청한 랠리 수, 상한에 걸린 경기 수(이때 1), 유효 여부(거짓)를 담는다. 상한에 걸리지 않고 끝나는 경기는 반드시 15점을 내므로, 이렇게 하면 함수는 항상 돌아온다. 안전장치로 호출 전체의 프레임 한도(예: 요청 랠리 × 경기당 상한)도 둔다. `play_points()`는 이미 결정 수 전체의 한도가 있으므로 돌아오기는 한다. 여기에는 유효 여부만 더한다.
2. **기록:** 평가마다 봇별로 요청한 랠리 수와 끝난 랠리 수를 남긴다(`eval/bot_weak/points_requested`, `.../points`. `points`는 이미 기록한다). `play_vs_bot()`과 `verify_elo()`는 프레임 상한에 걸린 경기 수도 함께 돌려주고 MLflow에 남긴다.
3. **무효 판정:** 어느 봇이든 끝난 랠리가 요청보다 적거나, 프레임 상한에 걸린 경기가 하나라도 있으면 그 평가는 무효다. 빠진 봇이 있는 결과를 `elo_from_results()`에 넣지 않는다. 적용하는 곳은 다음과 같다.
   - `MlflowCallback._evaluate()`: 4번의 재평가 뒤에도 무효면 Elo를 기록하지 않고(무효 표시와 완료 수만 남긴다) `best.zip`을 바꾸지 않는다.
   - `calibrate.py: measure()`: 약한 봇이나 강한 봇 결과 중 하나라도 무효면 `Trial`을 무효로 표시한다(`Trial.valid`). `pick()`은 유효한 `Trial`만 보고, 챔피언 후보(`unmodified`)도 유효한 것만 쓴다. 어떤 단계에 유효한 후보가 하나도 없으면 그 단계는 고르지 않고 오류로 알린다.
   - `verify_elo()`: 시드 8개 × 두 봇 중 하나라도 무효면 그 검증은 무효다. 아래 재평가 뒤에도 무효인 단계가 남으면 `--deploy`는 **파일을 지우기 전에** 멈춘다. 지금의 교체 배포는 기존 `.bin`과 manifest를 먼저 지우므로, 순서를 바꾸지 않으면 일부만 배포된 상태가 남는다.
   - 레지스트리 별칭과 챔피언도 무효 평가로는 바꾸지 않는다.
4. **재평가:** 무효면 평가 시드를 바꿔(정해진 규칙으로, 예: 시드 + 1,000,000) 같은 랠리 수로 다시 잰다. 최대 2번까지 하고, 그래도 모자라면 그 체크포인트의 평가는 무효로 남긴다. 결정 한도를 늘리는 것은 위 102랠리 사례처럼 효과가 없을 수 있다. 몇 번 다시 쟀는지와 최종 완료 수를 기록한다. 배포 후보는 결정 1번에서 정한 행동 방식으로 재므로, 표집($T>0$)이면 이 문제가 거의 생기지 않을 것으로 예상한다(확인 전).
5. **챔피언 직접 대결:** design.md 4-2의 400경기 대결 코드를 새로 만들 때, 경기마다 프레임 상한에 걸렸는지 기록한다. 이 코드는 경기 수를 세므로 상한 경기에서 멈추지 않고 그 경기를 빼고 계속한다. 대신 경기 수 자체가 한도라서 반드시 끝난다. 걸린 경기는 승률 계산에서 빼고 그 수를 보고한다. 빠진 경기가 5%(400경기 중 20경기)를 넘으면 그 대결은 무효로 보고 시드를 바꿔 다시 한다. 5%는 제안값이고 2단계에서 실제 발생 빈도를 본 뒤 정한다.
6. **유효한 평가가 하나도 없는 학습:** `train.py: main()`은 `best.zip`이 저장된 적이 있는지(`callback.best_metrics`가 비어 있지 않은지) 먼저 본다. 없으면 `best.zip` 기록, ONNX 내보내기, `--register` 등록을 모두 건너뛰고, MLflow에 태그(예: `best: none`)와 경고를 남긴 뒤 끝낸다. 이어서 학습할 수 있게 마지막 모델은 `last.zip`으로 따로 남긴다.

## 6. 진행 순서

1. **리팩터링**: `score_net`, `NetOpponent`, `--algo` 자리를 만들고 DQN 결과가 그대로인지 확인한다 (PR 1)
2. **PPO 학습 경로와 테스트**: 약한 봇 40만 스텝으로 1단계 DQN과 같은 조건에서 시드 3개 (PR 2)
3. **self-play 풀 학습**: 1단계 최고 모델에서 이어서. 스냅샷은 표집으로 행동한다
4. **보정과 비교**: PPO용 온도 격자, `verify_elo`, 현 챔피언과 직접 대결 코드 (PR 3)
5. 승인 뒤 웹 배포

## 7. 승인으로 결정할 것

| # | 결정 | 선택지 | 제안 |
|---|---|---|---|
| 1 | PPO를 배포할 때의 기본 행동 방식 | A. argmax ($T=0$) / B. 학습된 확률대로 ($T=1$) | 둘 다 재 보고 정한다. B는 매번 다르게 움직여 사람이 외우기 어렵고, 위의 끝나지 않는 랠리도 줄일 것으로 예상한다(확인 전) |
| 2 | 비교의 목적 | A. 배포할 모델 고르기 / B. 알고리즘 우열 비교 | B까지 하려면 DQN 재학습이 시드 수만큼 필요하다 |
| 3 | PPO를 웹에 넣는 방식 | A. 4단계 중 일부를 교체 (`volley-calibrate --deploy`, 전체를 다시 쓴다) / B. 별도 상대로 추가 (`volley-export`, 기존 항목 유지, 웹에 난이도 값이나 분류 추가 필요) | 챔피언 교체 조건을 통과할 때만 A. B는 웹 PR이 따로 필요하다 (4장) |
| 4 | 챔피언 교체 조건의 직접 대결 코드 | A. 2단계에 포함 / B. 나중에 | A. 코드가 없어서 지금은 조건을 검사할 수 없다 |
| 5 | 보조 보상(`--touch-reward`) | A. DQN과 같게 0.05에서 감쇠 / B. 0 | 같은 조건 비교면 A. 노트북의 PPO는 0으로도 약한 봇을 상대로 학습됐다 |

## 8. 확인하다 발견한 것 (PPO와 별개)

> PR 1에서 고쳤다: `NetOpponent`가 랠리마다 결정 주기를 다시 센다(devlog 2026-12-18 4장).

**스냅샷 상대의 결정 주기가 랠리 시작과 맞지 않는다.** `QNetOpponent`의 카운터는 경기가 시작할 때만 0이 된다. 에이전트는 득점이 나면 4프레임을 다 채우지 않고 멈추므로, 다음 랠리부터 스냅샷 상대는 최대 3프레임 동안 **이전 랠리의 행동을 계속 누른다.** 임의 초기화한 스냅샷을 무작위 에이전트와 5,000결정(209랠리, 시드 0) 붙여 랠리 첫 프레임의 카운터(4로 나눈 나머지)를 세니 0, 1, 2, 3이 52, 48, 53, 56번이었다 **[실행 확인]**. 0일 때만 주기가 맞는다. 웹 컨트롤러와 `calibrate.py: WebAgent`는 서브마다 0으로 맞춘다(devlog 5-2).

이전 랠리의 행동이 남으니 self-play 상대가 실제보다 약간 불리해질 것이라는 **가설**이다. 그 효과의 크기나 방향은 재지 않았다. 규칙 봇 상대 평가와 배포 모델의 표시 Elo는 이 상대를 쓰지 않으므로 영향이 없다. 고치면 self-play 학습 조건이 바뀌므로 2단계 리팩터링 때 함께 고치고 기록하는 것을 제안한다.
