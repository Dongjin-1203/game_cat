# game_cat
웹기반 고전 게임 대결 플랫폼

에이전트와 기여자 작업 기준(브랜치·커밋·PR·머지 규칙, 검증 절차)은 [AGENTS.md](AGENTS.md)를 본다.

## 현재 상태
1단계: 로컬 개발 환경과 CI 뼈대만 있다(기능 구현 없음). 코드는 2026-12-18 초기화로 내렸고, 예전 코드(게임 코어, 학습)를 되살리는 일은 2단계에서 한다.

0~8단계 개발 흐름으로 진행하고, 단계마다 GitHub 마일스톤과 이슈로 작업을 나눈다.

## 문서
- [docs/design.md](docs/design.md) — 설계 문서
- [docs/screens/README.md](docs/screens/README.md) — 0단계 화면 명세
- [docs/api/opponents-import.md](docs/api/opponents-import.md) — AI 상대 등록 절차
- [docs/devlog/](docs/devlog/) — 개발 일지 (초기화 전 기록)
- [docs/ppo-integration-plan.md](docs/ppo-integration-plan.md) — PPO 도입 계획 (초기화 전 기록)

## 구성
| 경로 | 내용 | 버전을 적는 파일 |
| --- | --- | --- |
| `apps/api/` | API 서버(FastAPI, uv로 의존성 관리). 지금은 라우트 없음 | `apps/api/.python-version`, `apps/api/uv.lock`, `Dockerfile` |
| `apps/web/` | 웹(Next.js). 지금은 개발 환경 확인용 임시 화면 | `apps/web/.nvmrc`, `apps/web/package-lock.json` |
| `compose.yaml` | 로컬 개발 환경(PostgreSQL, API, 웹) | 이미지 태그를 파일 안에 고정 |
| `openapi.yaml` | API 명세의 유일한 기준. 1-1단계에서 PM이 확정해 추가한다 | |

게임 코어(`packages/game-core-ts`, `game_core_py`), 골든 리플레이(`shared/golden-replays`), 학습 파이프라인(`ml`)은 아직 없다. 2단계에서 복원한다. 학습은 로컬 Python에서 돌리고, MLflow·fake-gcs 컨테이너는 그 코드가 생길 때 `compose.yaml`에 더한다.

## 로컬 실행
필요한 것: Docker(Compose v2 포함), Python 3(`.env` 생성 스크립트용). 명령은 저장소 루트에서 실행한다.

```bash
python scripts/init_env.py        # 처음 한 번: .env를 만든다(DB 비밀번호와 EMAIL_HMAC_KEY는 무작위)
docker compose up --build         # DB, API, 웹을 띄운다
docker compose exec api alembic upgrade head   # 다른 터미널에서: DB 테이블을 만든다(처음 한 번, 마이그레이션이 추가됐을 때)
docker compose exec api python -m game_cat_api.opponents_import /srv/models/manifest.json   # AI 상대를 등록한다(처음 한 번, manifest나 가중치가 바뀌었을 때)
```

- 웹: http://localhost:3000
- API 문서: http://localhost:8000/docs
- 웹은 같은 주소의 `/api/v1`로 API를 부르고, Next 서버가 `API_ORIGIN`으로 넘긴다. 쿠키 때문에 `127.0.0.1`이 아니라 `localhost`로 연다.
- API 없이 화면만 볼 때: `cd apps/web && NEXT_PUBLIC_API_MODE=mock npm run dev`(openapi.yaml 예시로 그리는 가데이터 모드)
- DB: `127.0.0.1:5432`(이 PC에서만 접속)

상대 등록은 위 명령처럼 api 이미지 안의 `/srv/models/manifest.json`으로 한다. 등록 명령은 manifest와 같은 폴더의 가중치(`.bin`)도 읽으므로, manifest만 다른 폴더에 두거나 표준 입력으로 넘기면 상대를 모두 건너뛴다. 끝나면 출력의 `skipped`가 0인지 본다. Windows의 Git Bash는 `/srv/...`를 Windows 경로로 바꾸므로 명령 앞에 `MSYS_NO_PATHCONV=1`을 붙인다(PowerShell은 그대로 쓴다).

서버가 AI 입력을 대조하기 전(#41 이전)에 등록한 상대는 가중치 해시가 없어 결과 저장이 500으로 실패한다. 이미지를 다시 만들고 상대를 한 번 다시 등록한다. 자세한 절차는 [AI 상대 등록 절차](docs/api/opponents-import.md)를 본다.

`init_env.py`는 `.env`에 폴더마다 다른 `COMPOSE_PROJECT_NAME`을 넣고, `compose.yaml`은 프로젝트 이름을 이 값에서만 가져온다(`name: ${COMPOSE_PROJECT_NAME:?...}`). 그래서 같은 PC에 클론·worktree가 여럿이어도 컨테이너와 DB 볼륨이 섞이지 않고, 한 폴더의 `docker compose down -v`가 다른 폴더의 DB를 지우지 않는다. 값이 없거나 비면 compose가 폴더 이름으로 돌아가지 않고 멈춘다. 이전에 만든 `.env`라 값이 없으면 `python scripts/init_env.py`를 다시 실행한다. `.env`는 그대로 두고 넣을 한 줄을 알려 준다.

API 서버는 `DATABASE_URL`, `GOOGLE_CLIENT_ID`, `EMAIL_HMAC_KEY` 중 하나라도 없거나 약하거나 예시용 자리표시값이면 시작하지 않고(`--lifespan off`로 띄워도 모든 요청을 500으로 거부한다) 이름과 사유만 알린다. DB 비밀번호는 16자, `EMAIL_HMAC_KEY`는 32자 이상이어야 한다. 로컬에서는 `compose.yaml`이 `DATABASE_URL`을 만들고, 나머지 둘은 `.env`에서 온다. `GOOGLE_CLIENT_ID`의 로컬 기본값은 가짜라 구글 로그인만 401로 실패한다. 이 가짜 값은 웹 출처(`ALLOWED_ORIGINS`)와 DB가 모두 로컬일 때만 받는다.

**이미 `.env`가 있으면** 아래 두 이름을 직접 넣는다. `python scripts/init_env.py`를 다시 실행하면 빠진 이름을 알려 주고, `.env`는 바꾸지 않는다.

- `GOOGLE_CLIENT_ID`: `.env.example`의 같은 줄을 복사한다.
- `EMAIL_HMAC_KEY`: `python -c "import secrets; print(secrets.token_urlsafe(32))"`로 만든 값. 직접 정하면 32자 이상으로 하고 영문, 숫자, `-`, `_`만 쓴다(`$`가 있으면 compose가 변수로 풀어 값이 바뀐다).

`apps/api/src`와 `apps/web`의 코드를 고치면 컨테이너가 바로 다시 읽는다. 의존성을 바꾸면 `--build`로 다시 띄운다. 포트가 겹치면 `.env`의 `DB_PORT`, `API_PORT`, `WEB_PORT`를 바꾼다. `.env`는 저장소에 올리지 않는다.

정리 작업: `docker compose exec api python -m game_cat_api.jobs`. 60일 지난 원본 리플레이와 옮기지 않은 게스트, 만료된 세션, 제한 시간이 끝난 호출 제한 행을 지우고 건수를 출력한다. 자동으로 매일 돌리는 연결은 8단계에서 한다.

선택 환경 변수 `TRAINING_COPY_ENABLED`(기본 `false`, 소문자 `true`와 `false`만 허용하고 `TRUE`, `1`, 빈 값 등은 서버와 정리 작업이 시작할 때 거부): 정리 작업이 원본을 지울 때 학습 사본을 만들지 정한다. **지금은 만들지 않는다.** 재식별 문제(F01, 높음)가 열려 있어, 서브 속도를 서버 난수로 바꾸거나 묶음 기준을 올리고 Security 재검수를 통과한 뒤에만 켠다. 자세한 조건은 [back-model.md 7절](docs/api/back-model.md#학습용-익명-사본)에 있다. `compose.yaml`은 이 값을 API에 넘기지 않으므로 `.env`에 적어도 켜지지 않는다.

끄기: `docker compose down`(DB 데이터 유지), `docker compose down -v`(이 폴더의 DB 데이터와 저장된 리플레이까지 삭제).

## 테스트와 검사
CI(GitHub Actions)가 PR마다 같은 검사를 한다. 로컬에서 따로 돌릴 때:

```bash
docker compose run --rm --build api-test      # API 테스트(테스트 전용 DB 사용)
docker compose --profile test rm --stop --force test-db   # 테스트 DB만 끄기(개발 환경은 그대로)
```

Docker 없이 돌릴 때(uv와 Node.js 26 필요):

```bash
cd apps/api && uv sync && uv run ruff check . && uv run ruff format --check . && uv run pytest
cd apps/web && npm ci && npm run lint && npm run typecheck && npm test && npm run build
cd apps/web && npx playwright install chromium && npm run test:e2e   # 화면 E2E(빌드해서 띄운다, 가데이터라 API는 필요 없다). CI `web e2e (mock)` job도 돈다
cd apps/web && npm run test:e2e:stack   # 실제 API로 도는 화면 E2E. 아래처럼 스택을 먼저 띄운다. CI에서는 아직 돌지 않는다
uv run --project apps/api python apps/api/scripts/check_openapi.py   # openapi.yaml 대조(루트에서)
cd apps/web && npm run api:types   # openapi.yaml을 바꾸면 웹 API 타입을 다시 만들어 같이 커밋한다
cd apps/web && npm run api:mock    # openapi.yaml 예시를 바꾸면 화면 가데이터(examples.gen.ts)도 다시 만들어 같이 커밋한다
```

`test:e2e:stack`은 구글 확인만 합성 계정으로 바꾼 스택(`compose.e2e.yaml`, 이 PC에서만 쓴다)에서 돈다. 마이그레이션과 상대 등록은 위 "로컬 실행"과 같다. 포트를 바꿨으면 `WEB_PORT`도 같이 넘긴다.

```bash
docker compose -f compose.yaml -f compose.e2e.yaml up -d --build --wait
```

테스트는 합성 데이터만 쓴다. `TEST_DATABASE_URL`은 판정할 수 없으면 거부한다(fail closed). DB 이름을 주소에 적어야 하고(`PGDATABASE`·사용자 이름에 맡기지 않는다) 그 이름이 `_test`로 끝나야 하며, 개발용 `DATABASE_URL`과 DB 이름이 같으면 호스트와 관계없이 안 된다. `service`·`PGSERVICE`, `hostaddr`·`PGHOSTADDR`, 여러 호스트, 호스트 없음, 소켓 경로도 거부한다. 주소에 없는 host·port는 libpq처럼 `PGHOST`·`PGPORT`로 채워 본다. 판정을 통과하면 실제로 접속해 `current_database()`가 `_test`로 끝나는지 한 번 더 본다. 어기면 테스트를 시작하지 않고 멈춘다(`apps/api/tests/conftest.py`). 실패 출력에 DB 비밀번호가 찍히지 않도록 `--tb=long`·`-l`·`--full-trace`를 붙여도 짧은 출력으로 바꾼다(`tests/test_no_password_in_output.py`가 확인). `--noconftest`는 이 안전장치를 함께 끄므로 쓰지 않고, assert와 오류 메시지에 DB 주소를 넣지 않는다(pytest가 비교 값을 그대로 찍는다).

## CI 검사
| 검사 이름 | 하는 일 |
| --- | --- |
| `api (lint, test)` | ruff 린트·형식, pytest(테스트 전용 PostgreSQL) |
| `web (lint, typecheck, test, build)` | ESLint, TypeScript, Vitest, Next.js 빌드 |
| `openapi.yaml contract` | `openapi.yaml` 형식을 검증하고 FastAPI 문서와 대조한다. 웹 API 타입(`apps/web/src/lib/api/schema.d.ts`)을 다시 만들어 커밋된 파일과 같은지 본다 |
| `dev environment (docker compose)` | 깨끗한 클론에서 위 "로컬 실행"대로 띄워 응답과 컨테이너 테스트를 확인한다 |
| `GitGuardian Security Checks` | 비밀값 검사. 레포에 설치된 GitGuardian 앱이 올린다 |

`openapi.yaml` 대조는 엔드포인트(메서드·경로, `servers`의 `/api/v1` 포함)마다 파라미터(위치·이름·필수 여부·타입), 요청 본문(유무·필수 여부·content-type·스키마), 응답(상태 코드·content-type·스키마), `security`(스킴 정의)를 비교한다. 스키마는 필드 이름·필수 여부·타입(integer와 number 구분)·null 허용·format·enum·배열 항목·additionalProperties·anyOf/oneOf/allOf까지 보고, `$ref` 이름은 달라도 된다. FastAPI 기본 422(HTTPValidationError)는 명세의 422(Error)와 모양이 달라 실패한다. 구현에만 있는 API와 이 항목이 다른 API는 실패, 명세에만 있는 API(미구현)는 경고이고 `OPENAPI_STRICT`를 켜면 실패가 된다(14개가 모두 구현되면 켠다).

비교하지 않는 것: 설명·예시·기본값·제목, 값 제약(minLength·maximum·pattern 등), 응답 헤더, readOnly/writeOnly, `deprecated`. DB healthcheck는 `psql`로 `select 1`을 실행해 사용자와 DB가 있는지까지 본다. API healthcheck에 DB 확인을 넣는 것은 2단계 보강 항목이다(지금 API healthcheck는 서버 응답만 본다).
