# game_cat
웹기반 고전 게임 대결 플랫폼

에이전트와 기여자 작업 기준(명령, 규칙, 검증 절차)은 [AGENTS.md](AGENTS.md)를 본다.

## 구조
- `packages/game-core-ts` — Volley Cat 규칙 (TypeScript, 웹용)
- `game_core_py` — 같은 규칙의 Python 구현 (학습, 리플레이 검증용)
- `shared/golden-replays` — 두 구현이 같은지 확인하는 골든 리플레이
- `apps/web` — Next.js 웹 앱 (`/play`에서 학습 모델 4단계와 대전. 규칙 봇은 학습과 평가에만 씀)
- `ml` — 학습 파이프라인 (Gymnasium 환경, Double DQN, 평가, ONNX 내보내기, MLflow)
- `docs/design.md` — 설계 문서

## 실행
```bash
npm install
npm run dev            # http://localhost:3000/play
npm test               # TS 코어 테스트
npm run golden         # 규칙을 바꿨을 때 골든 리플레이 재생성
cd game_core_py && uv run --group dev pytest   # Python 코어 + 골든 일치 테스트
```

## 학습 (ml/)
```bash
cd ml
uv sync --group dev
# 개발 일지(docs/devlog)의 실험과 같은 설정
uv run volley-train --opponent weak --steps 400000 --run-name stage1-weak     # 1단계: 약한 봇 (나머지는 기본값)
uv run volley-train --opponent pool --steps 1000000 --init-from runs:/<run_id>/sb3/best.zip \
  --touch-reward 0 --eps-start 0.2 --eps-end 0.03 --eps-frac 0.1 --eval-points 100 --register  # 2단계: 상대 풀
# 주의: 배포한 1단계 모델은 40만 스텝 체크포인트다. 지금 Elo 계산으로는 30만 스텝과 동점(1515)이라
# 같은 득점 기록이 나오면 best.zip에는 30만 스텝이 남는다 (개발 일지 4-3)
# PPO (SB3, ReLU MLP). 평가마다 argmax(T=0)와 표집(T=1)을 모두 재고, 온도마다 최고 모델을 따로 남긴다
# (sb3/best_t0.zip·onnx_t0, sb3/best_t1.zip·onnx_t1). 배포 기본 온도는 아직 정하지 않았다
uv run volley-train --algo ppo --opponent weak --steps 400000 --run-name stage1-ppo
# 이어서 학습은 같은 알고리즘의 체크포인트만 받는다 (DQN -> PPO 불가)
uv run volley-train --algo ppo --opponent weak --steps 400000 --init-from runs:/<run_id>/sb3/best_t1.zip
# 이어서 학습할 때 --seed를 생략하면 체크포인트에 저장된 시드를 그대로 쓴다(예전 명령과 같은 결과). 실제로 쓴 시드가
# MLflow 태그·파라미터 seed에 남는다. --seed N을 주면 그 시드로 바꾼다. --seed <체크포인트 시드>는 생략한 것과 같다
# (새 모델은 --seed 생략 시 0)
# 2단계 비교(DQN·PPO, 개발 일지 2026-12-18_ppo-stage3-compare): 1단계 최고 모델에서 상대 풀로 85만 스텝 더.
# 상대 풀의 스냅샷은 --snapshot-temperature로 행동한다(DQN 기본 0 = argmax, PPO 기본 1 = 학습된 확률대로 표집).
# 학습이 끝난 시점의 모델도 sb3/last.zip·onnx_last로 남는다(같은 스텝 예산 비교용, 등록하지 않음)
uv run volley-train --algo ppo --opponent pool --steps 850000 --seed 0 --init-from runs:/<run_id>/sb3/best_t1.zip \
  --touch-reward 0.05 --anneal-frac 0.5 --eval-points 100
# 실행 예시: 약한 봇 + 강한 봇 상대로 이어서 학습 (일지의 실험에는 쓰지 않음)
uv run volley-train --opponent mix --steps 1000000 --init-from runs:/<run_id>/sb3/best.zip
uv run mlflow ui --backend-store-uri sqlite:///mlflow.db                      # http://localhost:5000
# 난이도 4단계 보정 후 웹 상대 목록에 배포 (apps/web/public/models/)
uv run volley-calibrate --model stage1=runs:/<run_id>/onnx --model stage2=models:/volley-agent/<version> --deploy
# 온도 격자는 알고리즘마다 다르다(DQN 0~0.3, PPO 0~5). DQN과 PPO를 한 번에 넣을 수 있고, 모델의 algo는 실행 태그에서
# 읽는다(태그가 없으면 --model-algo NAME=ppo). PPO의 기준 온도(손잡이 없는 상태)는 아직 정하지 않아, 기본으로
# --ppo-base 0(argmax)과 1(학습된 확률) 각각으로 단계를 고른다(calibration/base_t0/, base_t1/). --deploy는 하나만 받는다
uv run volley-calibrate --model dqn=runs:/<run_id>/onnx_last --model ppo=runs:/<run_id>/onnx_last
# 배포 모델과 같은 측정(verify_elo: 시드 8개 x 봇마다 300랠리)으로 여러 모델 비교. PPO는 기본으로 T=0과 T=1을 모두 잰다.
# web:<id>는 웹에 배포된 모델(.bin과 manifest의 손잡이)이다
uv run volley-verify --model champion=web:volley-champion --model ppo-s0=runs:/<run_id>/onnx_last
# 챔피언 교체 대결(400경기, 승률 55% 이상). 10분 상한에 걸린 경기는 빼고 세며, 5%(20경기)를 넘으면 시드를 바꿔 다시 한다.
# 매 서브 직전에 두 선수와 공의 위치를 평소 자리에서 ±60px 안으로 시드에 따라 옮긴다(대결에서만. --start-jitter 0이면 끔)
uv run volley-match --challenger runs:/<run_id>/onnx_last --challenger-temperature 1   # 상대 기본값: web:volley-champion
# --deploy는 웹에 챔피언이 있으면 그대로 둔다. 바꾸려면 이긴 대결 기록을 준다(후보 Elo가 현 챔피언보다 높고, 같은 후보·온도로
# 현 챔피언을 상대로 400경기 55% 이상, 유효한 대결일 때만 교체)
uv run volley-calibrate --model c=runs:/<run_id>/onnx --deploy --champion-match <volley-match 실행 id>
# 현 챔피언(manifest의 champion 항목과 그 file)을 읽어 확인하지 못하면 배포는 아무것도 바꾸지 않고 멈춘다.
# 챔피언이 아직 없는 웹에 처음 배포할 때만 --first-champion을 준다
# 챔피언 파일(volley-champion.bin)만 있고 manifest 항목이 없으면 손상된 폴더로 보고 어떤 배포도 하지 않는다.
# 배포는 폴더 옆 .<폴더>.deploy.lock 잠금 안에서만 한다(volley-export와 공통). 다른 배포가 잡고 있으면 바로 거부한다.
# 배포가 돌고 있지 않은데 잠금 파일이 남아 있으면 폴더를 확인한 뒤 그 파일을 지우고 다시 실행한다
uv run volley-calibrate --model c=runs:/<run_id>/onnx --deploy --first-champion
# 모델 하나만 올릴 때. 챔피언(단계·id·현 챔피언의 파일)은 쓸 수 없다. 교체는 위 --champion-match로만 한다.
# --id는 소문자·숫자·하이픈만(예: dqn-v1). 경로나 점, 대문자는 거부한다
uv run volley-export models:/volley-agent/<version> --id dqn-v1 --name "훈련생 고양이" --difficulty normal
# manifest의 algo(dqn/ppo)는 학습 실행의 MLflow 태그 algo에서 읽는다. 태그가 없으면 --algo로 준다 (둘이 다르면 오류)
# PPO는 배포 온도를 아직 정하지 않아 --temperature(0 = argmax, 1 = 학습된 확률)를 반드시 준다. DQN은 생략하면 0
# 모델 URI: runs:/<run_id>/..., models:/<이름>/<버전|단계|latest>, models:/<이름>@<별칭>은 학습 실행을 찾아 algo 태그와 대조한다.
# 로컬 ONNX 파일은 학습 실행이 없으므로 --algo가 필수다. 실행을 찾지 못하거나 다른 형식이면 아무것도 쓰지 않고 멈춘다
# 온도(학습 평가·volley-eval·volley-export 공통): 0 이상 100 이하, 소수 4자리까지
# PPO를 웹에 넣는 방식(단계 교체/별도 상대 추가)은 아직 정하지 않았다 (docs/ppo-integration-plan.md 4장)
uv run --group dev pytest
cd ../apps/web && npm run check-model -- volley-hard 300 --knobs   # 웹 컨트롤러로 강한 봇과 대전해 Python 결과와 비교
```

## 강화학습 노트북 (ml/notebooks/)
정책 기반 알고리즘을 `VolleyEnv`에서 PyTorch로 직접 구현한 공부 자료다. 실행 결과가 저장돼 있어 그냥 읽어도 된다.
1. `01_reinforce.ipynb` — 가치 기반과 정책 기반의 차이, REINFORCE
2. `02_actor_critic_gae.ipynb` — baseline, Actor-Critic, GAE
3. `03_ppo.ipynb` — PPO의 clipped objective

```bash
cd ml
uv sync --group dev --group notebooks
uv run --group notebooks jupyter nbconvert --to notebook --execute --output-dir /tmp/pg-rerun notebooks/*.ipynb   # 전체 재실행
```
다시 실행한 결과는 임시 폴더에 쓴다. 커밋된 노트북의 출력은 본문 표와 맞춰 둔 값이라 `--inplace`로 덮어쓰지 않는다. 노트북 하나에 CPU로 4~7분 걸린다.
PPO를 학습 파이프라인에 넣는 계획은 `docs/ppo-integration-plan.md`에 있다.
