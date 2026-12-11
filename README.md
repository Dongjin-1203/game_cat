# game_cat
웹기반 고전 게임 대결 플랫폼

## 구조
- `packages/game-core-ts` — Volley Cat 규칙 (TypeScript, 웹용)
- `game_core_py` — 같은 규칙의 Python 구현 (학습, 리플레이 검증용)
- `shared/golden-replays` — 두 구현이 같은지 확인하는 골든 리플레이
- `apps/web` — Next.js 웹 앱 (`/play`에서 규칙 봇, 학습 모델과 대전)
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
uv run volley-train --opponent weak --steps 400000 --run-name stage1-weak     # 1단계: 약한 봇
uv run volley-train --opponent mix --steps 1000000 --init-from runs:/<run_id>/sb3/best.zip --register
uv run volley-train --opponent pool --steps 2000000 --init-from runs:/<run_id>/sb3/best.zip --register  # 2단계: 상대 풀
uv run mlflow ui --backend-store-uri sqlite:///mlflow.db                      # http://localhost:5000
# 난이도 4단계 보정 후 웹 상대 목록에 배포 (apps/web/public/models/)
uv run volley-calibrate --model stage1=runs:/<run_id>/onnx --model stage2=models:/volley-agent/<version> --deploy
# 모델 하나만 올릴 때
uv run volley-export models:/volley-agent/<version> --id dqn-v1 --name "훈련생 고양이" --difficulty normal
uv run --group dev pytest
cd ../apps/web && npm run check-model -- volley-hard 300 --knobs   # 웹 컨트롤러로 강한 봇과 대전해 Python 결과와 비교
```
