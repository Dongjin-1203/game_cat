# 개발 일지: PPO 2단계 PR 1, 학습·평가 코드 리팩터링

- 날짜: 2026-12-18
- 범위: `docs/ppo-integration-plan.md` 6장 1번(리팩터링). PPO 학습 경로, 보정 격자, 챔피언 직접 대결은 다음 PR이다
- 관련 코드: `ml/src/volley_ml/` (policies 신규, opponents, env, train, evaluate, calibrate, tracking, export)

---

## 1. 목적

나중에 DQN을 지금 환경에서 다시 학습해 PPO와 같은 스텝 예산, 같은 상대, 같은 시드 3개로 비교한다(알고리즘 우열 비교). 그러려면 두 알고리즘이 **같은 학습·평가 코드**를 써야 한다. 이 PR은 그 자리를 만들고, 계획 문서 8장에서 찾은 문제 두 개를 고친다. DQN 결과는 바뀌지 않아야 한다.

## 2. 바뀐 점

| 위치 | 내용 |
|---|---|
| `policies.py` (신규) | `score_net(model)`: DQN은 `q_net`, PPO는 actor MLP + `action_net`(logits). `load_model(path, algo)`. `choose_action()`(웹 `chooseAction()`과 같은 규칙, `calibrate.py`에서 옮김)과 `make_policy(net, temperature, seed)` |
| `opponents.py` | `QNetOpponent` → `NetOpponent(net, name, frame_skip, temperature, rng)`. 전역 `random`을 쓰던 `epsilon`을 없애고, 온도 표집은 받은 생성기만 쓴다. `OpponentPool(seed=)`가 스냅샷마다 자식 생성기를 준다. `add_snapshot(net, name, temperature)` |
| `train.py` | `--algo {dqn,ppo}`(ppo는 아직 "not implemented" 오류), 하이퍼파라미터를 `build_hyper()`/`build_model()`로 분리, DQN 전용 인자를 다른 알고리즘에 주면 오류. 콜백은 `score_net()`과 `exploration_rate` 유무로 동작하고 PPO 지표 키도 기록한다. 평가 온도 `--eval-temperatures`, `--select-temperature`(DQN 기본 0. PPO 기본값은 정하지 않았다). `--experiment`. 태그 `algo=dqn`, `algo_variant=double-dqn` |
| `evaluate.py` | `--algo`, `--temperature`(반복 가능. ppo는 필수), `--seed`. `evaluate_policy(make_policy, ...)`는 시도마다 시드로 정책을 만든다 |
| `tracking.py` | `experiment_name(algo, override)`: dqn → `volley-dqn`(기존), ppo → `volley-ppo` |
| `export.py` | 이름과 설명만 "Q-network"에서 "score network"로 |

평가에서 온도 > 0으로 표집해도 학습 쪽 난수(numpy 전역, `random`, torch)를 건드리지 않는다. 테스트(`test_sampling_uses_only_its_own_generator`)로 지킨다. 전역 numpy 난수로 표집하게 바꾸면 이 테스트가 실패하는 것을 확인했다.

## 3. 8장 문제 1: 끝나지 않는 랠리 (계획 5-1 규칙 1~4, 6)

| 규칙 | 구현 |
|---|---|
| 1. 반드시 돌아오기 | `play_vs_bot()`은 경기 하나가 `max_frames_per_game`(기본 10분)에 걸리면 다음 경기로 넘어가지 않고 바로 돌아온다. 호출 전체 프레임 한도(요청 랠리 × 경기당 상한)도 둔다. `play_points()`는 결정 한도가 다 되면 상한 1로 표시한다 |
| 2. 기록 | `MatchResult`에 `points_requested`, `capped_games`, `complete`. MLflow에 `eval/bot_*/points_requested`, `.../capped_games`, `eval/valid`, `eval/retries`. 보정은 마지막 시도의 봇별 완료·요청 랠리 수와 재시도 횟수를 그리드(`trials.json`의 `weak_points`, `weak_points_requested`, `strong_*`, `valid`, `retries`, `capped_games`)와 최종 검증(단계별 `{tier}/bot_weak/points`, `.../points_requested`, `{tier}/bot_strong/...`, `/valid`, `/retries`, `/capped_games`) 모두에 남긴다. 그리드는 단계를 고르기 전에 기록하므로, 고를 후보가 없어 오류로 끝나도 `trials.json`과 `grid/invalid_trials`, `grid/capped_games`가 남는다 |
| 3. 무효 판정 | 한 봇이라도 덜 끝났거나 상한 경기가 있으면 무효. 요청 랠리가 0인 결과도 완료로 보지 않고, 평가·학습·보정 진입점은 0 이하의 랠리 수를 오류로 거부한다(`--eval-points`, `--points`). 학습 평가는 Elo와 점유율을 기록하지 않고 `best.zip`을 바꾸지 않는다. `measure()`는 `Trial.valid=False`, `pick()`과 챔피언 후보는 유효한 것만 쓰고 후보가 없으면 오류. `verify_elo()`가 무효이거나 Elo가 유한한 값이 아닌 단계가 있으면 `--deploy`는 파일을 지우기 전에 멈추고 레지스트리 별칭도 바꾸지 않는다(`deploy_tiers()`) |
| 4. 재평가 | 시드를 1,000,000씩 옮겨 같은 랠리 수로 최대 2번 다시 잰다(`MAX_EVAL_RETRIES`, `RETRY_SEED_STEP`). 학습 평가, `measure()`, `verify_elo()` 모두 같은 규칙 |
| 6. 유효 평가가 없는 학습 | `best.zip`, ONNX, 등록을 건너뛰고 `sb3/last.zip`과 태그 `best=none`을 남긴다(`finish_run()`) |

규칙 5(챔피언 직접 대결)는 대결 코드와 함께 PR 3에서 한다.

계획 3-3의 "완료 수" 테스트는 `ml/tests/test_completion.py`에 있다: 무효 평가와 재평가 시드, 재평가 성공, 상한 경기에서 바로 돌아오는 `play_vs_bot`, 무효 `Trial` 제외, 단계 후보 없음 오류, 무효 검증 시 배포 거부(파일 유지), 무효 평가가 `best.zip`을 바꾸지 않음, 평가가 모두 무효인 짧은 학습이 `last.zip`만 남기고 내보내기·등록 없이 끝남.

### 실측: 배포된 모델에 적용하면

배포된 최강 모델(`models:/volley-agent/3`의 `best.zip`)을 `volley-eval --points 300 --seed 49000`(강한 봇 시드 50000)으로 재면, 약한 봇은 300/300이지만 강한 봇은 재평가 2번 뒤에도 239/300에서 결정 한도가 다 됐다. 결과는 `eval/valid=0`이고 Elo는 기록하지 않는다. 이전 코드는 끝난 랠리만으로 Elo를 냈다.

**최강 단계의 `verify_elo()`도 무효가 된다.** 같은 시드(`VERIFY_SEEDS`)로 다시 재니, 이전 코드는 manifest와 같은 1746을 냈지만 강한 봇 상대 16개 중 2개(시드 556, 32)에서 경기가 10분 상한에 걸려 있었다. 이전 코드는 그 경기를 버리고 다음 경기로 넘어갔기 때문에 300랠리를 채웠다. 새 규칙에서는 재평가 2번(시드 +1,000,000, +2,000,000)에서도 상한 경기가 나와 무효다(3번의 시도에서 상한 경기 5개, 마지막 시도 4,587/4,800랠리). 그래서 지금 모델 그대로 `volley-calibrate --deploy`를 다시 돌리면 최강 단계 때문에 배포가 멈춘다. 쉬움·보통·어려움은 상한 경기가 없어 이전과 같은 값이다(아래 5장). 최강 단계를 어떻게 잴지(표집 $T>0$, 상한 경기를 뺀 집계 등)는 PR 3의 보정 작업에서 정한다.

## 4. 8장 문제 2: 스냅샷 상대의 결정 주기

`NetOpponent`는 랠리마다 결정 주기를 0부터 다시 센다. 환경은 득점 뒤 쉬는 프레임을 상대에게 묻지 않고 건너뛰므로, 마지막으로 본 점수가 바뀌었으면 새 랠리로 본다. 쉬는 프레임을 받으면 웹 컨트롤러처럼 입력 0을 내고 카운터를 0으로 둔다.

테스트(`test_net_opponent_restarts_its_decision_cycle_every_rally`)는 무작위 에이전트와 3,000결정을 두고, 모든 랠리의 첫 프레임이 결정 프레임인지 본다. 수정 전 동작을 되살리면 이 테스트가 실패한다(랠리 첫 프레임에서 카운터가 1로 돌아가지 않고 36, 71, 93처럼 이어진다).

이 수정은 self-play(pool) 학습 조건을 바꾼다. 규칙 봇 상대 학습과 모든 평가·보정은 이 상대를 쓰지 않으므로 영향이 없다.

## 5. DQN 결과가 그대로인지

짧은 DQN 학습(`--n-envs 2 --steps 20000 --learning-starts 2000 --buffer-size 20000 --eval-freq 5000 --eval-points 20`, 시드 0)을 이전 코드(`59e0118`)와 새 코드로 돌려 MLflow 지표와 `best.zip`의 `policy.pth`를 비교했다. 시간 지표(`time/`)는 뺐다.

| 비교 | 공통 지표(키, 스텝) | 다른 값 | `best.zip` 가중치 |
|---|---|---|---|
| 이전 코드 두 번 (`--opponent weak`, 결정성 확인) | 38 | 0 | 같음 |
| 이전 vs 새 코드 (`--opponent weak`) | 38 | 0 | 같음 |
| 이전 vs 새 코드 (`--opponent pool --snapshot-freq 5000`) | 38 | 23 | 다름 |
| 이전 vs 새 코드에서 카운터 수정만 되돌린 것 (pool) | 38 | 0 | 같음 |

pool의 차이는 전부 4장의 카운터 수정에서 나온다. 새 코드는 지표를 더 기록한다(`points_requested`, `capped_games`, `valid`, `retries`).

배포 모델 평가:

| 확인 | 이전 코드 | 새 코드 |
|---|---|---|
| `volley-eval` 1단계 `best.zip` (100랠리) | Elo 1556.619, 득점률 약한 봇 1.00 / 강한 봇 0.92 | 같음 |
| `volley-eval` 2단계 `best.zip` (100랠리) | Elo 1682.381, 득점률 약한 봇 0.99 / 강한 봇 0.97 | 같음 |
| `measure()` 격자 값(시드 2024), 4단계 | 945.8 / 1070.4 / 1297.6 / 1778.2 | 같음 |
| `verify_elo()` 쉬움·보통·어려움 | 918.6 / 1085.1 / 1258.1 (manifest 919 / 1085 / 1258) | 같음 |
| `verify_elo()` 최강 | 1746.5 (manifest 1746) | 무효 (3장) |

## 6. 남은 일

- PR 2: PPO 학습 경로(`build_hyper`/`build_model`의 ppo 분기, ReLU 강제, PPO 인자), 표집 평가 기록
- PR 3: 알고리즘별 온도 격자와 기준 온도, 챔피언 직접 대결(규칙 5), `export.py`의 `algo` 전달. 최강 단계 측정 방식 결정
- PPO 배포 때 $T=0$/$T=1$ 기본값(오너 결정 1번)
