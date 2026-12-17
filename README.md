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
# 실행 예시: 약한 봇 + 강한 봇 상대로 이어서 학습 (일지의 실험에는 쓰지 않음)
uv run volley-train --opponent mix --steps 1000000 --init-from runs:/<run_id>/sb3/best.zip
uv run mlflow ui --backend-store-uri sqlite:///mlflow.db                      # http://localhost:5000
# 난이도 4단계 보정 후 웹 상대 목록에 배포 (apps/web/public/models/)
uv run volley-calibrate --model stage1=runs:/<run_id>/onnx --model stage2=models:/volley-agent/<version> --deploy
# 모델 하나만 올릴 때
uv run volley-export models:/volley-agent/<version> --id dqn-v1 --name "훈련생 고양이" --difficulty normal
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
