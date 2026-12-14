# game_cat 에이전트 작업 안내

이 문서는 사람과 AI 에이전트가 이 레포에서 일할 때 공통으로 따르는 기준이다. 명령은 모두 실제로 실행해 확인한 것만 적는다.

## 프로젝트 목적
game_cat은 사용자가 웹 게임에서 직접 학습시킨 AI와 대결하는 플랫폼이다. 첫 게임 Volley Cat은 1:1 네트 배구(정수 물리, 60fps 고정 스텝, 15점 선승)다. 같은 규칙을 TypeScript(웹)와 Python(학습) 두 벌로 구현하고, 두 구현이 프레임 단위로 같은지 골든 리플레이로 검증한다. Python에서 DQN으로 학습한 모델을 내보내 브라우저에서 상대로 쓴다. 설계와 마일스톤은 `docs/design.md`가 기준이다. M1(게임 코어)과 M2(학습)가 끝났고, M3(FastAPI 서비스)부터는 아직 코드가 없다.

## 폴더 구조
| 경로 | 내용 |
| --- | --- |
| `packages/game-core-ts/` | Volley Cat 규칙 TS 구현 (`@game-cat/volley-core`), vitest 테스트, 골든 생성 스크립트 |
| `game_core_py/` | 같은 규칙의 Python 구현 (`volley_core`), pytest 골든 일치 테스트. uv 프로젝트 |
| `shared/golden-replays/` | TS/Python 일치 검증용 리플레이 픽스처 (`npm run golden`으로 생성) |
| `apps/web/` | Next.js 16 웹 앱 (`/play`). `public/models/`에 배포된 모델(`.bin`, `manifest.json`) |
| `ml/` | 학습 파이프라인 (Gymnasium env, Double DQN, 평가, ONNX 내보내기, MLflow, 난이도 보정). uv 프로젝트 |
| `docs/` | `design.md` 설계 문서, `devlog/` 개발 일지 |
| `ruff.toml` | Python 린트 설정 (`game_core_py`, `ml` 공통) |
| `.github/workflows/ci.yml` | CI |

npm workspaces 모노레포다(`apps/*`, `packages/*`). Python 두 프로젝트는 npm과 별개로 각 폴더에서 uv로 관리한다. `ml`은 `game_core_py`를 editable 경로 의존성으로 쓴다.

## 환경
- Node.js 26, npm 11 (로컬 확인: node v26.13.1, npm 11.20.0)
- Python 3.12 이상 (`ml`은 3.14 미만), uv (로컬 확인: uv 0.13.1)
- ruff는 설치하지 않고 `uvx ruff@0.17.7`로 실행한다. 버전을 CI와 맞춘다.

## 설치·실행·테스트·린트 명령
모두 레포 루트 기준이다.

```bash
# 설치
npm ci                                             # JS 의존성 (루트에서 한 번)
(cd game_core_py && uv sync --group dev)           # Python 코어
(cd ml && uv sync --group dev)                     # 학습 파이프라인 (torch 포함, 큼)

# 실행
npm run dev                                        # http://localhost:3000/play
npm run build -w @game-cat/web                     # 프로덕션 빌드 (타입 검사 포함)

# 테스트
npm test                                           # TS 코어 vitest (25개)
(cd game_core_py && uv run --group dev pytest)     # Python 코어 + 골든 일치 (15개)
(cd ml && uv run --group dev pytest)               # 학습 파이프라인 (18개, CPU 약 40초)

# 린트·타입 검사
npm run lint -w @game-cat/web                      # ESLint (eslint-config-next)
npm run typecheck -w @game-cat/volley-core         # tsc --noEmit
uvx ruff@0.17.7 check game_core_py ml              # ruff (설정: ruff.toml)

# 규칙을 바꿨을 때
npm run golden                                     # 골든 리플레이 재생성
```

웹 앱 단독 `tsc --noEmit`은 Next가 만드는 타입(`LayoutProps` 등)이 필요하다. 빌드 없이 빠르게 보려면 `cd apps/web && npx next typegen && npx tsc --noEmit`으로 타입을 먼저 생성한다(`next build`나 `next dev`도 같은 타입을 만든다). 완료 전 웹 검증은 아래 절차대로 `npm run build -w @game-cat/web`로 한다.

학습·평가·배포 명령(`volley-train`, `volley-calibrate`, `volley-export`, `check-model`)은 README의 "학습 (ml/)" 절을 따른다. 시간이 오래 걸리고 MLflow 산출물을 만들므로 검증 절차에는 넣지 않는다.

## 코딩 규칙 (기존 코드 기준)
- 게임 규칙은 두 구현이 같아야 한다. `packages/game-core-ts/src/`와 `game_core_py/src/volley_core/`를 함께 바꾸고, 상수는 `constants.ts`와 `constants.py`를 맞춘다. 규칙을 바꾸면 `npm run golden`으로 픽스처를 다시 만들고 `RULES_VERSION`을 올린다.
- 게임 코어는 정수 연산만 쓴다(1px = 100 단위). 부동소수점이나 비결정적 연산(시간, 난수 전역 상태)을 넣지 않는다.
- TS 공통: ESM, `strict`.
- TS 코어(`packages/game-core-ts`)만: 상대 import에 `.ts` 확장자를 붙인다(코어 `tsconfig.json`의 `verbatimModuleSyntax`, `allowImportingTsExtensions`). 웹(`apps/web`)은 기존 코드처럼 확장자 없이 import한다(예: `./models`).
- 웹 UI는 shadcn/ui 컴포넌트(`apps/web/src/components/ui/`)와 `docs/design.md` 5-1절 디자인 토큰을 쓴다.
- Next.js 16은 학습 데이터와 API가 다를 수 있다. 웹 코드를 고치기 전에 `apps/web/AGENTS.md`를 읽는다(Next가 관리하는 파일이므로 직접 고치지 않는다).
- Python: 3.12 문법, `from __future__ import annotations`, 타입 힌트, 모듈 맨 위 docstring. 패키지는 `src/` 레이아웃이고 테스트는 각 프로젝트의 `tests/`에 둔다.
- 커밋 메시지는 Conventional Commits 형식이다(`feat(core): ...`, `fix(web): ...`, `docs: ...`). 범위는 `core`, `web`, `ml`처럼 영역 이름을 쓴다.

## 금지사항
- 비밀값을 커밋하지 않는다: `.env*`, OAuth 클라이언트 시크릿, GCP 서비스 계정 키, API 토큰. `.env` 파일은 열거나 복사하지 않는다.
- 학습 산출물과 체크포인트를 커밋하지 않는다: `ml/mlflow.db`, `ml/mlruns/`, `ml/mlartifacts/`, `*.zip`(SB3 체크포인트), `*.onnx`, `*.pt`, 로그. 예외는 웹 배포용으로 내보낸 작은 모델(`apps/web/public/models/*.bin`, `manifest.json`)뿐이며, 이것도 `volley-export`/`volley-calibrate`로 만든 결과만 넣는다.
- 빌드 결과와 의존성 폴더를 커밋하지 않는다: `node_modules/`, `.next/`, `.venv/`, `dist/`.
- 골든 리플레이(`shared/golden-replays/`)를 손으로 고치지 않는다. 항상 `npm run golden`으로 다시 만든다.
- `apps/web/AGENTS.md`의 Next 관리 블록을 지우거나 고치지 않는다.
- 사용자 플레이 데이터나 실제 계정 정보를 테스트·문서·로그에 넣지 않는다. 테스트에는 시드로 만든 합성 데이터만 쓴다.
- 린트 오류를 없애려고 규칙을 끄거나 `noqa`를 늘리지 않는다. 기능 변경 PR에 대규모 자동 포맷을 섞지 않는다.

## 작업 완료 전 검증 절차
바꾼 영역에 맞춰 아래를 실행하고 결과를 PR에 적는다. 실행하지 못한 것은 이유와 함께 적는다.

1. 공통: `git status`와 `git diff`로 의도한 파일만 바뀌었는지, 금지 파일이 없는지 확인한다.
2. 게임 코어(TS·Python 어느 쪽이든): `npm test`, `npm run typecheck -w @game-cat/volley-core`, `(cd game_core_py && uv run --group dev pytest)`. 규칙 변경이면 `npm run golden` 후 다시 실행한다.
3. 웹: `npm run lint -w @game-cat/web`, `npm run build -w @game-cat/web`. 화면 변경은 `npm run dev`로 `/play`를 열어 직접 확인한다.
4. ml: `(cd ml && uv run --group dev pytest)`. 관측값·모델 포맷을 바꿨으면 `cd apps/web && npm run check-model -- volley-hard 300 --knobs`로 웹 컨트롤러 결과도 맞춰 본다.
5. Python 공통: `uvx ruff@0.17.7 check game_core_py ml`.

## CI
`.github/workflows/ci.yml`이 push(`main`)와 모든 PR에서 돈다.
- `node`: `npm ci` → ESLint → 코어 tsc → vitest → 웹 `next build`
- `python`: ruff → `game_core_py` pytest

`ml` 테스트는 CI에서 돌리지 않는다. Linux용 `ml/uv.lock`이 CUDA판 torch와 nvidia 패키지(수 GB)를 받기 때문이다. `ml`을 바꿨으면 로컬에서 위 4번을 반드시 실행한다.

## PR 규칙
- `main`에 직접 push하지 않는다. 작업 브랜치를 만들고 PR로 합친다. 머지는 사용자가 한다.
- PR 하나에는 한 가지 목적만 담는다. 기능 코드와 문서·CI 정리를 섞지 않는다.
- PR 설명에는 다음을 쓴다: 목적, 변경 사항, 검증 명령과 결과, 실행하지 않은 검사와 그 이유, 남은 위험.
- CI가 통과해야 머지 대상이 된다. 실패하면 원인을 고치고, 검사를 끄지 않는다.
- 작성자가 자기 변경의 최종 검수자가 될 수 없다. 자기 검사 결과를 독립 검수 통과라고 쓰지 않는다.
