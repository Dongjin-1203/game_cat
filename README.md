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
# 실행 예시: 약한 봇 + 강한 봇 상대로 이어서 학습 (일지의 실험에는 쓰지 않음)
uv run volley-train --opponent mix --steps 1000000 --init-from runs:/<run_id>/sb3/best.zip
# 학습 기록은 아래 "MLflow 서버" 절의 서버 하나로 간다 (UI: http://127.0.0.1:5000)
# 난이도 4단계 보정 후 웹 상대 목록에 배포 (apps/web/public/models/)
uv run volley-calibrate --model stage1=runs:/<run_id>/onnx --model stage2=models:/volley-agent/<version> --deploy
# 모델 하나만 올릴 때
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

## MLflow 서버
학습·보정·내보내기 명령은 모두 MLflow 추적 서버 하나에 기록한다. 주소는 환경변수 `MLFLOW_TRACKING_URI`이고, 비어 있으면 `http://127.0.0.1:5000`이다.
서버가 응답하지 않으면 명령은 다른 곳(로컬 `mlflow.db`, `mlruns/`)에 몰래 기록하지 않고 켜는 법을 알려 주며 멈춘다.
artifact(체크포인트, ONNX)는 서버가 받아 저장한다(`--serve-artifacts`). 클라이언트는 HTTP로만 주고받고, run의 artifact 경로는 `mlflow-artifacts:/...`가 된다.

로컬 서버 (Docker Desktop 필요):
```bash
cd ml
docker compose up -d          # http://127.0.0.1:5000 (이 PC에서만 열림)
docker compose ps             # 상태 확인
docker compose down           # 끄기 (기록은 볼륨에 남는다)
```
- 이미지는 `deploy/mlflow/Dockerfile`(공식 `ghcr.io/mlflow/mlflow` + PostgreSQL·GCS 드라이버)이다. 원격 서버도 같은 이미지를 쓴다. 서버 MLflow 버전은 이 파일에서, 클라이언트 버전은 `ml/pyproject.toml`에서 같은 값으로 고정한다.
- 기록과 artifact는 Docker 볼륨 `game-cat-mlflow`에 있다(레포 밖). 작업 폴더(worktree)를 몇 개 만들어도 같은 서버에 모인다. `docker compose down -v`는 볼륨까지 지우므로 쓰지 않는다.
- `restart: unless-stopped`라서 Docker Desktop이 켜지면 서버도 다시 켜진다. 로그인 때 자동으로 켜려면 Docker Desktop 설정의 "Start Docker Desktop when you sign in"이 켜져 있어야 한다.

다른 서버로 바꾸기: 환경변수 하나만 바꾼다.
```bash
MLFLOW_TRACKING_URI=http://127.0.0.1:5001 uv run volley-train ...      # bash
$env:MLFLOW_TRACKING_URI = "http://127.0.0.1:5001"                      # PowerShell
```

주소에는 `http(s)://호스트:포트`만 쓴다(스킴의 대소문자는 구분하지 않고 소문자로 바꿔 MLflow에 넘긴다). 모든 기록을 서버 하나로 모으므로 `sqlite:`, `file:`, `postgresql:`, `databricks`, 로컬 경로 같은 로컬 저장소 주소와 호스트가 없는 주소는 거부한다. 예전 작업 폴더의 `ml/mlflow.db`를 보려면 학습 명령과 별도로 그 DB의 사본을 `uv run mlflow ui --backend-store-uri sqlite:///<사본 경로> --port 5001`로 연다. MLflow는 DB 스키마를 갱신하거나 실험을 새로 만들 수 있어서 원본을 직접 열지 않는다. `user:password@`, `?token=...` 같은 쿼리, `#...`가 들어간 주소는 시작할 때 오류로 거부한다. MLflow가 실행 링크와 오류 메시지에 주소를 그대로 출력하기 때문이다.
인증이 필요하면 MLflow 환경변수를 쓴다: `MLFLOW_TRACKING_USERNAME`과 `MLFLOW_TRACKING_PASSWORD`(Basic), 또는 `MLFLOW_TRACKING_TOKEN`(Bearer). MLflow는 환경변수에 없는 Basic 값을 `~/.mlflow/credentials` 파일에서 채우고, 사용자 이름과 비밀번호가 모두 있으면 토큰보다 Basic을 먼저 쓴다. 토큰을 쓸 때는 이 파일에 Basic 값이 남아 있지 않은지 확인한다. 자체 CA를 쓰는 HTTPS 서버면 `MLFLOW_TRACKING_SERVER_CERT_PATH`를 쓴다.

원격 서버 (GCP): 배포는 별도 작업이며 이 레포에 배포 설정은 없다. 서비스 이름·프로젝트·리전과 접속 인증 방식은 아직 미정이다.
배포 후에는 이 PC에서 프록시를 127.0.0.1:5000에 열고 그대로 학습하는 방식을 쓸 예정이다(로컬 서버는 끄고 연다).
```bash
gcloud run services proxy <service> --project <project> --region <region> --port 5000
```

기존 작업 폴더에 흩어진 `ml/mlflow.db`·`ml/mlruns/`의 기록을 이 서버로 옮기는 일은 최종 서버가 정해진 뒤 따로 한다.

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
