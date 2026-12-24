# game_cat 설계안 (MVP)

## Context
game_cat은 사용자가 웹 게임에서 **직접 학습시킨 AI 모델들과 대결**하는 서비스다. 레포는 현재 비어 있다(README/LICENSE만 있음).
지금까지 정해진 내용:
- AI 상대: 직접 학습한 모델 여러 개를 배포 (난이도·세대별 상대)
- 유저 플레이 데이터 수집 → 모델 학습 파이프라인 구축
- **MLflow**를 실험 추적, 모델 레지스트리, 자동 배포의 중심으로 사용
- MVP 범위: 게스트 플레이 + 구글 로그인 회원의 전적, 리더보드
- 첫 게임: "피카츄 배구" 같은 **1:1 실시간 배구** 장르

> ⚠️ 저작권 및 상표: 원작의 이름, 캐릭터, 그림, 사운드는 쓰지 않는다. 메커니즘(1:1 네트 배구, 점프, 스파이크, 슬라이딩)만 참고해서 **오리지널 게임**으로 만든다. 이 게임의 가칭은 `Volley Cat`이다(고양이 캐릭터, 프로젝트명과 맞춤).

---

## 1. 전체 아키텍처

```
[Browser: Next.js]
  ├─ Canvas 렌더러 + TS 게임 코어(결정론적 물리)
  ├─ AI 추론: 브라우저에서 MLP 직접 계산 (ONNX에서 추출한 가중치, 동기 실행으로 학습 환경과 프레임 단위 일치)
  └─ 경기 종료 시 리플레이(seed + 프레임별 입력) 업로드
        │ REST
[API: FastAPI (Python)]
  ├─ 인증(계정), 매치 기록, 리더보드(Elo)
  ├─ 리플레이 검증: Python 게임 코어로 재시뮬레이션해서 결과 위변조 차단
  └─ /models/manifest: 현재 배포된 AI 상대 목록과 ONNX URL
        │
[PostgreSQL]   [GCS: 리플레이, ONNX, MLflow 아티팩트]
        │
[ML 파이프라인 (Python)]
  ├─ Gymnasium 환경 (Python 게임 코어 래핑)
  ├─ 학습: DQN (상대 풀 방식 self-play) + 이후 유저 리플레이 기반 행동 복제(BC)
  ├─ MLflow Tracking: 파라미터, 지표, 체크포인트
  ├─ 평가 잡: 기준 봇 및 기존 챔피언과 대전해서 Elo 산출
  └─ MLflow Model Registry: 통과하면 alias 부여 → 배포 잡이 ONNX를 export하고 manifest 갱신
```

### 핵심 설계 결정
| 항목 | 결정 | 이유 |
|---|---|---|
| 프런트 | Next.js + TypeScript + Tailwind CSS + shadcn/ui, 게임은 Canvas 2D (UI 기준은 5-1) | 실시간 게임 렌더링, 웹 서비스 페이지(로그인, 리더보드)를 한 앱에 |
| 백엔드 | **FastAPI (Python)** | MLflow, 학습 코드, Python 게임 코어(리플레이 검증)와 같은 언어 |
| 게임 코어 | **TS(웹) + Python(학습, 검증) 이중 구현** + 골든 리플레이 테스트로 일치 검증 | 게임이 하나라서 Rust 도입 비용이 더 큼. 게임이 늘어나면 Rust 단일 코어 전환을 검토 |
| 결정론 | 고정 타임스텝, **정수(고정소수점) 물리** | JS와 Python의 부동소수 차이로 리플레이가 어긋나는 것 방지 |
| AI 추론 위치 | 브라우저, TS로 MLP 직접 계산 | 실시간 60fps, 서버 추론 비용 0. 모델이 작음(MLP 18→256→256→9). ONNX가 기준이고, 배포 때 가중치를 추출해 onnxruntime 결과와 일치하는지 검증. onnxruntime-web(WASM 14MB)은 추론이 비동기라 1프레임 늦게 적용되는데, 그것만으로 강한 봇 상대 득점률이 0.90 → 0.82로 떨어져서 쓰지 않음. 합성곱 등 큰 모델이 필요해지면 다시 검토 |
| 모델 관리 | MLflow Registry: 모델명 `volley-agent`, alias `easy`/`normal`/`hard`/`champion` | "여러 모델 배포"를 alias로 표현. 모델마다 리더보드 Elo 부여 |
| DB | PostgreSQL (SQLAlchemy + Alembic) | 계정, 매치, Elo |
| 스토리지 | **GCS** (로컬은 `fake-gcs-server` 에뮬레이터) | 리플레이, ONNX, MLflow 아티팩트 공용. 코드는 처음부터 GCS 클라이언트만 사용 |
| 로컬 실행 | docker compose (postgres, fake-gcs, mlflow, api, web) | 원커맨드 개발 환경, GCP 구성과 1:1 대응 |
| 파이프라인 오케스트레이션 | 로컬 CLI. Cloud Run Jobs + Cloud Scheduler, Vertex AI Pipelines는 추후, 오너 승인 필요 | 초기 복잡도 최소화 |

### GCP 배포 구성 (추후, 오너 승인 필요)
- 학습은 로컬에서 한다. MLflow GCP 배포와 클라우드 GPU는 별도 오너 승인 사항이다.
- 웹 프런트 배포는 Vercel 무료 플랜이 기본이다.
- 아래 표의 GCP 구성(Cloud Run·Cloud SQL·GCS 운영, Cloud Run의 MLflow, Vertex AI 학습, Terraform)은 모두 추후 검토 대상이고, 쓰려면 오너 승인이 필요하다.

| 구성요소 | GCP 서비스 | 로컬 대응 |
|---|---|---|
| 웹 (Next.js) | 기본은 Vercel 무료 플랜. Cloud Run은 추후, 오너 승인 필요 | `web` 컨테이너 |
| API (FastAPI) | Cloud Run | `api` 컨테이너 |
| DB | Cloud SQL for PostgreSQL | `postgres` |
| 리플레이, ONNX, 아티팩트 | GCS (ONNX는 Cloud CDN 경유 서빙) | `fake-gcs-server` |
| MLflow 서버 | 추후, 오너 승인 필요: Cloud Run (backend store=Cloud SQL, artifact=`gs://`) + IAP로 내부 접근만 허용 | `mlflow` 컨테이너 |
| 학습 | 추후, 오너 승인 필요: Vertex AI Custom Job (DQN MLP는 CPU로 충분, 클라우드 GPU는 별도 승인) | 로컬 Python (기본) |
| 평가, 배포 잡 | Cloud Run Jobs + Cloud Scheduler | CLI |
| 비밀값 (OAuth 클라이언트, JWT 키) | Secret Manager | `.env` |
| CI/CD | GitHub Actions → Workload Identity Federation → Artifact Registry → Cloud Run | - |
| 인프라 정의 | 추후, 오너 승인 필요: Terraform (`infra/terraform/`) | - |

- 구글 OAuth 클라이언트도 같은 GCP 프로젝트에서 관리
- 컨테이너는 모두 12-factor(환경변수 설정)로 만들어서 로컬 compose와 Cloud Run에서 같은 이미지 사용

## 2. 레포 구조 (모노레포)
```
apps/
  web/                 # Next.js (게임 화면, 로그인, 리더보드)
  api/                 # FastAPI
packages/
  game-core-ts/        # Volley Cat 물리/규칙 (TS)
game_core_py/          # 같은 규칙의 Python 구현 + Gymnasium env
ml/
  train/               # DQN (상대 풀 self-play), BC
  evaluate/            # 대전 평가 + Elo
  deploy/              # Registry alias → ONNX export → GCS + manifest
shared/
  golden-replays/      # TS/Python 일치 검증용 리플레이 픽스처
infra/docker-compose.yml
infra/terraform/       # GCP (추후, 오너 승인 필요)
```

## 3. 게임 코어 인터페이스 (양 언어 공통 규약)
- `init(seed) -> State`
- `step(state, inputP1, inputP2) -> State` (입력: left/right/jump/spike 비트마스크, 1프레임 = 1/60s)
- `observe(state, player) -> float[]` (AI 관측 벡터 20개: 공 위치·속도, 양 선수 위치·속도·상태, 점수, 양쪽이 이번 공격권에서 쓴 터치 수. 좌우 대칭 정규화)
- `isTerminal(state)`, `score(state)`
- 리플레이 포맷: `{version, rules_version, seed, inputs: base64(프레임별 1바이트, 하위 4비트=P1, 상위 4비트=P2)}` → 경기당 수 KB

### 3-1. 게임 규칙 (M1 구현 기준, `RULES_VERSION = 2`)
- 단위: 정수 centi-pixel (1px = 100), 60fps 고정 스텝. 코트 800×400px, 네트 높이 100px
- 선수: 좌우 이동, 점프, 다이브(땅에서 스파이크 + 방향키), 스파이크(공중에서 스파이크 키, 방향키로 각도 3종)
- 득점: 공이 상대 코트 바닥에 닿으면 득점, 득점한 쪽이 다음 서브. 15점 선승
- **충돌**: 선수 판정은 몸통 원(반지름 32px)이다. 터치하면 공을 원 밖으로 밀어내고 바닥선 위로 올리므로, 선수에 닿은 공은 같은 프레임에 실점되지 않는다. 연속 터치 방지 쿨다운(12프레임) 중이라도 위에서 선수 쪽으로 떨어지는 공은 맞는다 (v2에서 수정: 이전에는 두 경우 모두 실점 처리됨)
- **터치 제한**: 같은 선수가 연속 4번째로 공을 건드리면 반칙(상대 득점). 머리 위 저글링으로 랠리가 끝나지 않는 문제를 막고, 학습 AI의 같은 악용도 차단
- 규칙 봇: `weak`(공 위치만 따라감, 스파이크 없음)와 `strong`(낙하 지점 예측, 네트 근처 공격, 네트를 넘는지 시뮬레이션 후 스파이크). 강한 봇이 약한 봇을 양쪽 어느 진영에서든 이김
- 상수와 규칙은 `packages/game-core-ts/src/constants.ts`와 `game_core_py/src/volley_core/constants.py`가 같아야 하고, `shared/golden-replays/`로 검증한다. 규칙을 바꾸면 `npm run golden`으로 픽스처를 다시 만들고 `RULES_VERSION`을 올린다

## 4. 데이터 및 학습 흐름
1. 유저가 AI와 경기 → 리플레이 업로드 → API가 Python 코어로 재시뮬레이션해서 결과 검증 → 매치, Elo 저장
2. 리플레이는 GCS에 쌓이고, 학습 시 (관측, 행동) 쌍으로 변환 (학습 사본은 지금 만들지 않는다. 만들게 되면 누구 것인지 알아볼 수 없게 바꾼 사본만 쓰고 미리 알린다(오너 결정, #50). 원본 리플레이는 경기 검증용으로 60일 보관한다. 안내는 H-01·L-01 문구와 개인정보 처리방침 P-01로 하고 체크박스는 두지 않는다. 삭제 요청은 처리방침에 적은 문의 메일로 받고, 회원은 계정 화면에서 기록이나 계정을 직접 지울 수도 있다. (오너 확정 2026-12-24))
3. 학습: 초기에는 **DQN**으로 시작 (아래 4-1 참고) → 데이터가 쌓이면 BC로 "사람다운" 모델 추가. PPO는 같은 env와 평가 잡으로 나중에 비교 실험
4. 평가 잡이 후보 모델을 기준 봇(규칙 기반) 및 현 챔피언과 N경기 → MLflow에 Elo 기록
5. 기준을 통과하면 Registry alias 갱신 → 배포 잡이 ONNX export, GCS 업로드, manifest 갱신 → 웹이 다음 로드 때 새 모델 사용

### 4-1. DQN 학습 설계
- **행동 공간(이산)**: {정지, 좌, 우} × {없음, 점프, 스파이크/다이브} = 9개 행동. 게임 입력 비트마스크로 매핑
- **결정 주기**: frame-skip 4 (60fps 기준 15Hz로 행동 결정, 같은 입력 4프레임 유지)
- **관측**: `observe()` 정규화 벡터 20개 (속도는 상태에 들어 있어 프레임 차분은 쓰지 않음). 좌우 대칭 정규화로 어느 쪽에 서든 같은 모델 사용
  - 터치 수(내 것, 상대 것 / 3)를 포함한다. 4번째 터치가 반칙이므로, 이게 없으면 AI가 지금 몇 번째 터치인지 모른 채 판단하게 된다 (처음 학습한 18개 관측 모델의 빈틈)
  - 관측 구성이 바뀌면 기존 모델은 쓸 수 없다. 웹은 manifest의 `obs_size`, `num_actions`, `rules_version`이 현재 코어와 다른 모델을 목록에서 뺀다
- **보상**: 득점 +1, 실점 −1 (희소). 학습 초기에만 "공을 받아 넘김" 같은 보조 보상을 작게 주고 점차 0으로 줄임. 4번째 터치 반칙에는 보조 보상을 주지 않아서, 그 점수로 경기가 끝나든 아니든 보상이 −1로 같다
- **비정상성 대응 (DQN의 약점 보완)**: 상대를 고정된 **상대 풀**에서 샘플링
  - 1단계: 규칙 기반 봇 상대로만 학습
  - 2단계: 일정 스텝마다 현재 Q-네트워크를 얼려서 상대 풀에 추가 (과거 자신 + 규칙 봇 혼합)
  - 상대 풀을 바꾸는 시점에는 리플레이 버퍼를 일부 비워서 오래된 경험의 비중을 줄임
- **구현**: Stable-Baselines3 DQN (Double DQN, target network) + 벡터화 env, MLflow로 하이퍼파라미터, 승률, Elo, 체크포인트 기록. 필요하면 Dueling, PER 같은 확장은 실험으로 비교
- **배포**: Q-네트워크(MLP)를 ONNX로 export → 브라우저에서 Q값 계산 → 난이도별 선택 규칙 적용

### 4-2. 난이도 기준
원칙: 난이도는 **학습 스텝 수가 아니라 측정된 실력(Elo)**으로 정의한다. 처음에는 봇끼리 대전해서 정하고, 출시 후에는 실제 사람 상대 승률로 보정한다.

1. **기준점(앵커) 고정**: 규칙 기반 봇 2종을 고정 Elo로 둔다. `bot-weak`=800, `bot-strong`=1100. 모든 모델 Elo를 이 척도로 측정해서 학습 세대가 바뀌어도 비교 가능
   - Elo는 **랠리(득점) 단위**로 잰다. 한 경기 15점보다 표본이 훨씬 많아 평가가 빠르고 안정적이다
   - `bot-strong` 값은 실측: 봇끼리 400랠리에서 강한 봇의 득점 비율로 계산한 차이가 +301 (`uv run volley-eval --anchor-gap`, RULES_VERSION 2). 규칙이 바뀌면 다시 잰다
   - 두 앵커의 결과는 **공동 최대우도**로 합친다: 두 앵커에게서 기대되는 득점 수의 합이 실제 딴 득점 수와 같아지는 Elo. 같은 랠리 수에서 득점이 늘면 Elo가 내려가지 않는다 (앵커별 추정치를 정보량으로 가중 평균하던 이전 방식은 둘 다 좋아져도 내려갈 수 있었다)
2. **난이도 손잡이 3가지** (한 모델에 조합해서 적용, 재학습 없이 조정 가능):
   - 체크포인트 선택: 학습 초기, 중기, 후기 모델
   - 반응 지연: 관측을 N프레임 늦게 받음 (0~16프레임). 사람이 보기에 "느린 상대"로 자연스럽게 느껴짐
   - 행동 노이즈: Q값 softmax 온도. 너무 높으면 "멍청하게 랜덤"해 보이므로 지연을 우선 사용
3. **보정 잡** (`uv run volley-calibrate`, MLflow run `calibration`으로 기록): 브라우저 AI 컨트롤러를 프레임 단위로 그대로 재현해서, (모델 × 지연 × 온도) 조합마다 두 앵커와 300랠리씩 대전 → Elo 산출 → 목표에 가장 가까운 조합을 해당 alias에 배정
   - 목표 ±40 안에 드는 조합이 여럿이면 온도가 낮은 것(랜덤 없음), 그다음 지연이 짧은 것을 고른다
   - 고른 설정은 시드 8개 × 300랠리로 다시 재서 그 값을 표시 Elo로 쓴다. 한 경기 안의 랠리끼리는 서로 영향을 주므로(점수, 위치) 300랠리 한 번으로는 성능이 급변하는 지연 구간에서 ±50쯤 틀릴 수 있다 (실측: hard 설정의 강한 봇 득점률이 시드에 따라 0.58~0.74)
   - `--deploy`: 4단계를 웹 manifest에 배포하고, Registry alias(`easy`/`normal`/`hard`/`champion`)를 해당 모델 버전에 걸고, 손잡이 값을 버전 태그 `knobs.<tier>`에 남긴다
   | alias | 웹 이름 | 난이도 배지 | 목표 Elo (봇 기준, 랠리 단위) |
   |---|---|---|---|
   | `easy` | 아기 고양이 | 초급 AI | 950 |
   | `normal` | 훈련생 고양이 | 중급 AI | 1100 |
   | `hard` | 베테랑 고양이 | 고급 AI | 1250 |
   | `champion` | 챔피언 고양이 | 최강 AI | 최고 모델, 손잡이 없음 |
   - 이름은 고양이 이름이고, 난이도 이름은 배지나 부제로 따로 보인다. 학습 방식(DQN 등)은 화면에 표시하지 않는다(오너 결정 2026-12-24)
   - **목표를 이렇게 잡은 근거** (2026-12-12 첫 사람 플레이): 개발자가 Elo 1625 모델에게 15점 중 1점 → 사람 쪽 추정 약 1155 (목표를 정할 때는 이전 계산식의 1595, 1125를 썼다). 처음 표(900/1300/1700)는 사람에게 너무 어려웠다
   - 15점 선승 경기는 랠리의 작은 차이를 크게 키운다. 랠리 단위 Elo가 55만 앞서도 경기는 약 80% 이긴다 (+20 → 62%, +100 → 94%). 그래서 "유저가 80%/50%/20% 이김" 목표대로면 단계 간격이 약 55밖에 안 되는데, 사람마다 실력이 달라 구분이 안 되므로 간격을 150으로 넓혔다
   - 한 사람, 한 경기 기준이라 추정치다. M3부터 쌓이는 실제 대전 기록(난이도별 사람 승률)으로 다시 맞춘다
   - 보정 결과 (지금 배포, RULES_VERSION 3, `apps/web/public/models/manifest.json`): 점수 입력을 끊은 가중치(#45, `docs/api/ai-plan.md` 4-2)에 지연을 달리했다. easy = 지연 7 → 936, normal = 지연 6 → 1093, hard = 지연 4 → 1255, champion = 손잡이 없음 → 2119. 온도는 모두 0이다. 점수 입력을 끊기 전에는 easy = 지연 8 → 918, normal = 지연 6 → 1076, hard = 지연 4 → 1261, champion → 2201이었다
   - 이전 보정(RULES_VERSION 2, 2026-12-17 공동 추정으로 재측정)은 easy = stage2 + 지연 4 + 온도 0.05 → 919, normal = stage1 + 지연 6 → 1085, hard = stage1 + 지연 4 → 1258, champion = stage2 → 1746이었다. 그때 지연이 4→6→8프레임으로 늘면 강한 봇 득점률이 0.72 → 0.47 → 0.30으로 가파르게 떨어졌다
4. **챔피언 교체 조건**: 새 후보가 현 챔피언 상대로 400경기에서 승률 55% 이상일 때만 교체 (우연한 교체 방지)
   - 예외: #45의 점수 입력 끊기는 실력이 아니라 보안 때문이라 이 조건 없이 오너 결정(2026-12-24)으로 교체했다. 이전 챔피언과 800경기 승률은 54.4%였다
5. **출시 후 보정**: 모델별 "유저 승률"을 집계해서 목표 범위(예: `normal` 40~60%)를 벗어나면 지연과 온도만 조정해 재배포. 이 파라미터는 MLflow 모델 버전 태그와 manifest에 저장하므로 재학습이 필요 없음
   - 유저 승률: 그 AI와 둔 회원 경기에서 유저가 이긴 비율. 포기는 유저 패로 세고, 게스트 경기는 세지 않는다. 리더보드의 "유저 승률"과 같은 값이다
6. 봇 기준 Elo와 사람 기준 체감은 다를 수 있으므로 표의 Elo 값은 초기 추정치. 실제 데이터로 조정

## 5. 서비스 기능 (MVP)
- 대전 방식: 한 화면(코트)에서 **한쪽은 사람, 한쪽은 AI**. 사람끼리 하는 로컬 2인 모드나 온라인 PvP는 없음. MVP는 왼쪽 진영 고정, 선택 화면 없음(오너 확정 2026-12-23)
  - AI는 관측을 좌우 대칭으로 정규화해 양쪽 진영으로 학습돼 있으므로, 진영 선택은 나중에 추가할 수 있다
- 플레이어 측 입력은 `PlayerController` 인터페이스로 추상화: `KeyboardController`(사람), `ModelAgentController`(학습 모델), `RuleBotController`(기준 봇). 학습 및 평가 때는 AI 대 AI로 같은 인터페이스 재사용
- 계정 정책: **게스트 + 선택 가입**
  - 게스트: 가입 없이 바로 플레이. 브라우저(localStorage)에 익명 `guest_id` 발급, 첫 화면에 경기 기록 안내(H-01)
  - 회원: **구글 OAuth** 로그인 (API에서 Google ID 토큰 검증 → 자체 JWT 발급). 전적 저장, Elo, 리더보드 등록은 회원만
  - 가입 시 해당 `guest_id`의 경기 기록을 계정으로 이전
  - DB: `users`(google_sub, 닉네임) / `guests`(guest_id, linked_user_id) / `matches`(player_ref, model_version, 결과, replay_key)
- 상대 선택 화면: manifest의 모델 목록(이름, 난이도, Elo)
- 전적: 내 경기 목록, 리플레이 재생
- 리더보드: 유저 Elo와 AI 모델 Elo를 같은 척도로 표시 
  - 유저 Elo도 AI의 고정 Elo를 상대로 랠리 단위로 갱신해 유저와 AI가 같은 척도에 놓인다. 시작값은 1000이고, 포기한 경기는 남은 랠리를 모두 상대 득점으로 센다. 세부 계산식은 1단계에서 AI가 확정한다 (오너 확정 2026-12-23)

## 5-1. UI 디자인 가이드
game_cat 화면은 전용 테마 **B 캔디 아케이드**를 따른다. 토큰 이름은 아래 디자인 시스템과 같고, 값·글꼴·배지 색은 [화면 명세](screens/README.md)의 "시각 테마" 절이 기준이다.

참고 디자인: Figma "My-Front-Design" (`tq7jtmtNqN50pvj9hqhteY`)의 Foundation, Components, Templates 페이지.
이 디자인 시스템은 토큰 이름이 **shadcn/ui CSS 변수와 같다**. 그래서 웹은 **Tailwind CSS + shadcn/ui**로 만들고, 아래 토큰을 `globals.css`의 CSS 변수로 그대로 옮긴다. 컴포넌트는 시맨틱 토큰만 쓰고 hex 값을 직접 쓰지 않는다.

### 색상 (시맨틱 토큰, 라이트/다크)
| 토큰 | Light | Dark |
|---|---|---|
| `--background` | #ffffff | #0a0a0a |
| `--foreground` | #0a0a0a | #fafafa |
| `--card` / `--popover` | #ffffff | #171717 |
| `--card-foreground` / `--popover-foreground` | #0a0a0a | #fafafa |
| `--primary` | #2563eb | #3b82f6 |
| `--primary-foreground` | #ffffff | #ffffff |
| `--primary-subtle` | #dbeafe | #172554 |
| `--primary-muted` | #60a5fa | #1e40af |
| `--secondary` / `--muted` / `--accent` | #f5f5f5 | #262626 |
| `--secondary-foreground` / `--accent-foreground` | #171717 | #fafafa |
| `--muted-foreground` | #737373 | #a3a3a3 |
| `--destructive` | #dc2626 | #ef4444 |
| `--destructive-foreground` | #ffffff | #ffffff |
| `--border` | #e5e5e5 | #262626 |
| `--input` | #e5e5e5 | #404040 |
| `--ring` | #3b82f6 | #60a5fa |
| `--status-positive` / `-subtle` | #16a34a / #f0fdf4 | #22c55e / #052e16 |
| `--status-cautionary` / `-subtle` | #d97706 / #fffbeb | #fbbf24 / #451a03 |
| `--status-negative` / `-subtle` | #dc2626 / #fef2f2 | #ef4444 / #450a0a |

라이트/다크 모드를 모두 지원한다 (`class="dark"` 전환, 기본값은 시스템 설정).

### 타이포그래피
- 폰트: **Inter**, 한글은 **Pretendard**로 fallback (`font-family: Inter, Pretendard, sans-serif`)
- 자간(letter-spacing)은 Figma 값을 % 단위로 해석해서 em으로 변환한다 (예: −2.36% → `-0.0236em`)

| 스타일 | 크기/행간 | 굵기 | 자간 |
|---|---|---|---|
| Display/1, 2, 3 | 56/72, 40/52, 36/48 | Bold 700 | −3.19%, −2.82%, −2.7% |
| Title/1, 2, 3 | 32/44, 28/38, 24/32 | Bold 700 | −2.53%, −2.36%, −2.3% |
| Heading/1, 2 | 22/30, 20/28 | SemiBold 600 | −1.94%, −1.2% |
| Headline/1, 2 | 18/26, 17/24 | SemiBold 600 | −0.2%, 0 |
| Body/1 Normal, Reading | 16/24, 16/26 | Regular 400 | 0.57% |
| Body/2 Normal, Reading | 15/22, 15/24 | Regular 400 | 0.96% |
| Label/1 Normal, Reading | 14/20, 14/22 | Medium 500 | 1.45% |
| Label/2 | 13/18 | Medium 500 | 1.94% |
| Caption/1, 2 | 12/16, 11/14 | Regular 400 | 2.52%, 3.11% |

### 간격, 모서리, 그림자
- 간격: 4px 기본 단위 (`--spacing`=4px). 사용 값: 2, 4, 6, 8, 12, 16, 20, 24, 32, 40, 48, 64
- 모서리: `--radius-xs` 4, `sm` 6, `md` 8 (버튼, 입력), `lg` 12 (카드), `xl` 16, `full` 9999 (배지, 아바타)
- 그림자(Elevation):
  - XSmall `0 1px 2px #0000000F`
  - Small `0 0 1px #00000014, 0 1px 4px #00000014` (카드)
  - Medium `0 0 1px #00000014, 0 4px 12px #0000001A`
  - Large `0 0 2px #00000014, 0 8px 24px #0000001F` (팝오버)
  - XLarge `0 0 4px #00000014, 0 16px 40px #00000029` (모달)

### 컴포넌트 (shadcn/ui로 구현, Figma 변형과 1:1 대응)
- Button: Primary, Secondary, Outline, Ghost, Destructive × sm(32), md(40), lg(48) × Default, Disabled
- Input: Default, Focus(ring), Error, Disabled. 라벨과 도움말 포함 높이 88
- Badge: Default, Secondary, Outline, Positive, Cautionary, Negative (높이 20, radius full)
- Checkbox, Switch, Avatar(sm 32, md 40, lg 56), Card

### 화면 매핑 (Templates → game_cat)
공통 레이아웃은 Templates의 사이드바와 상단바 대신 [화면 명세](screens/README.md)의 "상단 간판"을 쓴다(오너 결정 2026-12-24, #52). 나머지 요소는 Templates를 따른다.

| Template 요소 | game_cat 화면 |
|---|---|
| 사이드바 (로고 + 내비게이션) | 상단 간판의 탭(MVP): 홈, 전적, 리더보드. 설정과 AI 모델 상세는 MVP 제외 |
| 상단바 (브레드크럼, 검색, 알림, 아바타) | 상단 간판 오른쪽의 "로그인" 또는 내 고양이 얼굴과 닉네임. 브레드크럼은 쓰지 않는다. 유저 검색은 MVP 제외 |
| 인사말 + 우측 버튼 ("새 프로젝트") | 쓰지 않는다. 홈은 경기 무대와 **"한 판 시작!"** 단추([H-01](screens/H-01.md)) |
| 지표 카드 4개 (값 + 증감 배지) | 내 Elo(증감), 전적(승/패), 승률, 최근 연승 |
| 주간 막대 차트 | 최근 12주 경기 수 또는 Elo 추이 |
| 최근 활동 리스트 | 최근 경기 (상대 모델, 점수, 시간) |
| 프로젝트 테이블 (이름, 담당자, 상태 배지, 진행률 바, 날짜) | **AI 모델 / 리더보드 테이블**: 상대 이름(고양이 이름), 난이도 배지(초급 AI·중급 AI·고급 AI·최강 AI, 색은 [화면 명세](screens/README.md) 시각 테마), Elo, 유저 승률 바, 배포일 |
| 모바일 홈 (요약 카드 + 탭 필터 + 리스트) | 홈 375([H-01](screens/H-01.md))와 리더보드 375(LB-M) |
| 모바일 상세 (헤더 이미지 + 정보 + 하단 버튼) | AI 모델 상세 (MVP 제외) |

- 게임 플레이 화면은 대시보드 레이아웃 밖의 전체 화면(Canvas)이다. 점수판, 일시정지 메뉴 같은 오버레이 UI는 같은 토큰(card, primary, radius-lg)을 쓴다.
- 게임 내부 그림(고양이 캐릭터, 코트, 공)은 이 디자인 시스템과 별도로 오리지널 에셋을 만든다. 팔레트는 B 캔디 아케이드 테마에 맞춘다.

## 6. 구현 순서 (마일스톤)
1. **M1 게임 코어** (완료, 코드는 2026-12-18 초기화로 보관 중. 복원 여부는 1단계 계획에서 정함): TS 코어 + Canvas. 코트 좌우 중 한쪽은 사람(키보드), 다른 한쪽은 AI(처음에는 규칙 기반 봇). Python 코어 포팅 + 골든 리플레이 일치 테스트
2. **M2 학습** (완료, 코드는 2026-12-18 초기화로 보관 중. 복원 여부는 1단계 계획에서 정함): Gymnasium env, DQN (규칙 봇 상대 → 상대 풀 self-play), MLflow 추적, ONNX export → 브라우저에서 AI 대전
3. **M3 서비스**: FastAPI + Postgres, 게스트 ID 및 구글 OAuth, 리플레이 업로드 및 검증, 전적, Elo 리더보드
4. **M4 자동화**: 평가 잡 → Registry alias → 자동 배포 + manifest, docker compose 통합
5. **M5 데이터 루프**: 유저 리플레이 → BC 학습 → 다중 모델 배포
6. **M6 GCP 배포** (추후, 오너 승인 필요): Terraform, Cloud Run, Cloud SQL, GCS, Vertex AI, GitHub Actions CI/CD

## 검증 방법
- 골든 리플레이 테스트: 같은 리플레이를 TS(vitest)와 Python(pytest)에서 돌려 프레임별 상태 해시가 같은지 CI에서 확인
- 학습 확인: MLflow UI에서 에피소드 보상, Q값, 규칙 봇 상대 승률 상승 확인. 규칙 봇 상대 승률이 80% 이상이면 2단계(상대 풀)로 진행
- E2E: `docker compose up` → 게스트로 한 판 → 구글 로그인 후 게스트 기록이 이전됐는지 확인 → AI와 한 판 → 전적과 리더보드 반영 → 배포 잡 실행 후 새 모델이 상대 목록에 나타나는지 확인
