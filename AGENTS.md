# game_cat 에이전트 작업 안내

이 문서는 사람과 AI 에이전트가 이 레포에서 일할 때 공통으로 따르는 기준이다. 명령은 모두 실제로 실행해 확인한 것만 적는다.

## 프로젝트 목적
game_cat은 사용자가 웹 게임에서 직접 학습시킨 AI와 대결하는 플랫폼이다. 첫 게임 Volley Cat은 1:1 네트 배구(정수 물리, 60fps 고정 스텝, 15점 선승)다. 같은 규칙을 TypeScript(웹)와 Python(학습) 두 벌로 구현하고, 두 구현이 프레임 단위로 같은지 골든 리플레이로 검증한다. Python에서 DQN으로 학습한 모델을 내보내 브라우저에서 상대로 쓴다. 설계는 `docs/design.md`, 화면 명세는 `docs/screens/README.md`가 기준이다.

지금 레포에는 문서와 1단계 개발 환경·CI 뼈대(`apps/api`, `apps/web`, `compose.yaml`)만 있다. 코드는 2026-12-18 초기화로 내렸고, 예전 코드(게임 코어, 학습)는 2단계에서 복원한다.

## 개발 흐름
0~8단계 개발 흐름으로 진행하고, 단계마다 GitHub 마일스톤과 이슈로 작업을 나눈다.

## 폴더 구조
| 경로 | 내용 |
| --- | --- |
| `docs/design.md` | 설계 문서 |
| `docs/screens/` | 0단계 화면 명세와 와이어프레임 캡처 |
| `docs/devlog/` | 개발 일지 (초기화 전 기록) |
| `docs/ppo-integration-plan.md` | PPO 도입 계획 (초기화 전 기록) |
| `apps/api/` | FastAPI 서버(`src/game_cat_api/`), `scripts/check_openapi.py`, `tests/` |
| `apps/web/` | Next.js 웹(`src/app/`, `src/lib/`) |
| `compose.yaml`, `.env.example`, `scripts/init_env.py` | 로컬 개발 환경 |
| `.github/workflows/ci.yml` | CI |

예전 코드 폴더(`packages/game-core-ts/`, `game_core_py/`, `shared/golden-replays/`, `ml/`)는 지금 없다. 2단계에서 복원한다.

## 환경·실행·테스트·린트 명령
명령과 설명은 [README](README.md)의 "로컬 실행", "테스트와 검사"가 기준이다. 요약(저장소 루트에서):

- 개발 환경: `python scripts/init_env.py` 후 `docker compose up --build`
- API 테스트(컨테이너, 테스트 전용 DB): `docker compose run --rm --build api-test`
- API 린트·테스트: `cd apps/api && uv run ruff check . && uv run ruff format --check . && uv run pytest`
- 웹: `cd apps/web && npm ci && npm run lint && npm run typecheck && npm test && npm run build`
- 웹 E2E: `cd apps/web && npx playwright install chromium && npm run test:e2e`(가데이터, CI `web e2e (mock)`), `npm run test:e2e:stack`(실제 API, README "테스트와 검사"대로 스택을 먼저 띄운다, CI에는 없음)
- openapi.yaml 대조: `uv run --project apps/api python apps/api/scripts/check_openapi.py`

## 코딩 규칙 (코드 복원 후 적용)
- 게임 규칙은 두 구현이 같아야 한다. `packages/game-core-ts/src/`와 `game_core_py/src/volley_core/`를 함께 바꾸고, 상수는 `constants.ts`와 `constants.py`를 맞춘다. 규칙을 바꾸면 `npm run golden`으로 픽스처를 다시 만들고 `RULES_VERSION`을 올린다.
- 게임 코어는 정수 연산만 쓴다(1px = 100 단위). 부동소수점이나 비결정적 연산(시간, 난수 전역 상태)을 넣지 않는다.
- TS 공통: ESM, `strict`.
- TS 코어(`packages/game-core-ts`)만: 상대 import에 `.ts` 확장자를 붙인다(코어 `tsconfig.json`의 `verbatimModuleSyntax`, `allowImportingTsExtensions`). 웹(`apps/web`)은 기존 코드처럼 확장자 없이 import한다(예: `./models`).
- 웹 UI는 shadcn/ui 컴포넌트(`apps/web/src/components/ui/`)와 `docs/design.md` 5-1절 디자인 토큰을 쓴다.
- Next.js 16은 학습 데이터와 API가 다를 수 있다. 웹 코드를 고치기 전에 `apps/web/AGENTS.md`를 읽는다(Next가 관리하는 파일이므로 직접 고치지 않는다).
- Python: 3.12 문법, `from __future__ import annotations`, 타입 힌트, 모듈 맨 위 docstring. 패키지는 `src/` 레이아웃이고 테스트는 각 프로젝트의 `tests/`에 둔다.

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
2. 문서: 바꾼 문서의 로컬 링크와 이미지가 열리는지 확인한다.
3. API·웹: 위 "환경·실행·테스트·린트 명령"을 바꾼 영역에 맞춰 실행한다. 게임 코어·ml 검증 명령은 2단계에서 복원한다.

## CI
`.github/workflows/ci.yml`: `api (lint, test)`, `web (lint, typecheck, test, build)`, `web e2e (mock)`, `openapi.yaml contract`, `dev environment (docker compose)`. 비밀값 검사는 GitGuardian 앱(`GitGuardian Security Checks`)이 따로 올린다. main 보호 규칙에서 job을 필수 검사로 두면, job 이름을 바꿀 때 그 필수 검사 이름도 같이 고친다.

## PR 규칙
- `main`에 직접 push하지 않는다. 작업 브랜치를 만들고 PR로 합친다.
- 브랜치·커밋·PR 제목은 Conventional Commits 대신 워크스페이스 공통 규칙을 따른다. 브랜치 `종류/식별자-짧은-영문-설명`(예: `docs/8-screen-spec`), 커밋 `[#n] 종류: 설명`(예: `[#8] docs: 화면 명세 추가`), PR 제목 `[#n] 종류 - 설명`. 종류는 `feat`·`fix`·`docs`·`refactor`·`test`·`chore`다.
- 이슈는 참조 링크로만 연결하고 자동 종료 키워드(`Closes`·`Fixes`)를 쓰지 않는다.
- 오너 승인 후 PM이 머지한다. 영역 봇과 워커는 머지하지 않는다.
- PR 하나에는 한 가지 목적만 담는다. 기능 코드와 문서·CI 정리를 섞지 않는다.
- PR 설명에는 다음을 쓴다: 목적, 변경 사항, 검증 명령과 결과, 실행하지 않은 검사와 그 이유, 남은 위험.
- CI가 복원되면 CI가 통과해야 머지 대상이 된다. 실패하면 원인을 고치고, 검사를 끄지 않는다.
- 작성자가 자기 변경의 최종 검수자가 될 수 없다. 자기 검사 결과를 독립 검수 통과라고 쓰지 않는다.
