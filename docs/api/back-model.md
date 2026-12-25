# 데이터 모델과 서버 규칙 (1단계, Back)

- 상태: 초안, PM 1-1단계 취합용 / 2026-12-23 · 이슈: #16
- 기준: [화면 명세](../screens/README.md)(0단계, 오너 확정 2026-12-23), [설계 문서](../design.md), 아래 오너·PM 결정(2026-12-23), Security 검토 PR #23(`docs/security/auth-review.md`), Front 요청 PR #25(`docs/api/front-requests.md`)
- 이 문서는 PM이 `openapi.yaml`을 쓸 재료다. API의 기준은 `openapi.yaml`이고, 여기 적은 API 후보·오류 코드는 제안이다. 필드 이름과 경기 흐름은 이 문서가 기준이고 #23이 이 문서에 맞춘다(PM 2026-12-23). 경로 모양·응답 모양·오류 코드는 #25와 하나로 맞췄다(PM 2026-12-23).
- 표시: **확정**(오너·PM·명세 결정), **기본값**(개발 흐름 기본값이나 설계 문서를 따름, 이대로 시작), **제안**(Back 추천, PM 확인 필요), **오너 확인**(오너가 정할 안, 추천안 있음). 열린 질문은 [10절](#10-열린-질문)에 모았다.
- 관련 이슈: 유저 Elo 세부 계산식·AI 상대 실행·리플레이 형식은 AI #17, 인증·익명 수집·리플레이 보관은 Security #18(PR #23), 화면별 API 요청은 Front #15(PR #25), 명세 수정과 `openapi.yaml`은 PM #21이다.

### 반영한 결정 (2026-12-23)

| 결정 | 내용 | 이 문서 |
|---|---|---|
| 오너: 리더보드 | 명세대로 유저와 AI를 같은 Elo로 줄 세운다. 유저 Elo는 AI 고정 Elo를 상대로 랠리 단위 갱신, 시작 1000(계산식은 AI #17). 여기에 경기별 **버틴 시간**과 **우승 여부**를 더해 리더보드·결과·전적에 보인다 | 2·4·5·6절 |
| 오너: 다중 게임 | 게임 등록표 `games`를 두고 경기·리플레이·유저 Elo·리더보드에 `game_id`를 넣는다. 등록 게임은 `volleyball` 하나. 유저 Elo·리더보드는 게임별(유저와 게임 조합마다 시작 1000). 게임 선택 화면은 없고 웹은 `volleyball`을 고정으로 쓴다 | 1·2·9절 |
| PM: 없는 ID | 경로의 없는 `game_id`·`match_id`는 `NOT_FOUND` 404. 본문·쿼리의 없는 `game_id`·`opponent_id`는 `VALIDATION_ERROR` 422(`fields.<칸>` = `UNKNOWN`). 404는 경로 값에만 쓴다 | 1·4·9절 |
| PM: 인증 | httpOnly 쿠키 + 서버 세션(토큰 해시 저장, 로그인 시각부터 30일 고정 만료). 설계 1절의 "자체 JWT"와 #25의 14일을 대신한다 | 1·2·3절 |
| PM: 게스트 | 서버가 발급한 httpOnly 게스트 쿠키(토큰 해시 저장, `guest_id`는 내부 값). 설계 5절의 localStorage `guest_id`와 #25의 `X-Guest-Token`·`POST /guests`를 대신한다. 기록 이전은 로그인 직후에만 한다 | 2·3·5절 |
| PM: 출처 | 웹과 API는 같은 출처(Next.js rewrites로 `/api/v1/*`를 API로 전달). CORS를 쓰지 않는다 | 1절 |
| PM: 삭제 요청 본인 확인 | 구글이 확인한 이메일의 HMAC만 저장(`users.email_hmac`, 키 버전 포함) | 2·7절 |
| 오너: 보관(2026-12-24) | 원본 리플레이 60일, 옮기지 않은 게스트 정보·경기 기록 마지막 경기 뒤 60일 | 7절 |
| PM: 다른 계정 결과 | 경기를 시작한 사람과 올린 사람이 다르면 `MATCH_OWNER_MISMATCH` 409로 거부하고, 화면은 그 결과를 지운다(#23 Q-7, #25 Q8) | 4·5절 |
| PM: 닉네임 예약어 | AI 상대 이름, "AI", "운영자" 같은 사칭 닉네임을 막는다 | 3절 |
| PM: 아바타 | MVP 밖. API는 아바타 정보를 주지 않는다 | 3절 |
| PM: 표기 | 필드는 모두 snake_case. Elo는 API에서 정수(반올림), 서버는 소수로 저장. 시간 길이는 밀리초 정수(`_ms`). 상대 ID는 `opponent_id` 하나(배포 ID는 내부 값). 경기 ID는 `match_id` 하나 | 1·2·9절 |
| PM: 멱등 | 경기 시작은 서버가 `match_id`를 새로 발급하며 멱등이 아니다. 결과 저장만 `match_id` 기준 멱등이다(같은 내용이면 처음 결과, 다른 내용이면 `MATCH_ALREADY_RECORDED` 409) | 4절 |
| PM: 기권 경로 | 결과 저장 하나(`end_reason: forfeit`)로 받는다 | 4절 |
| PM: 3차 결정(R-1~R-7, #26 이름, Front 필수 6건) | 상태 `started`/`completed`/`forfeit`, 제출 기한 24시간(오너 확정)·넘기면 `forfeit`. 시각은 서버의 `started_at`·`submitted_at`만(브라우저 `ended_at` 없음). 예약어 닉네임은 422 `RESERVED`. 리플레이 키 `replays/{game_id}/{yyyy}/{mm}/{match_id}.json.gz`. 공개 이름 `completed`·`algorithm`·`match_id`·`user_score`·`ai_score`·`rated_match_count`·`user_side`·`best_survived_ms`. 주인은 경기 행의 주인 종류로 판정 | 1·2·3·4·5·6·9절 |
| PM: 리더보드 동점·페이지·이름 | Elo 높은 순. 같으면 유저 행 먼저·AI 행 뒤, 유저끼리는 최고 버틴 시간 긴 순 → 먼저 기록한 순, AI끼리는 배포 순서. 목록은 커서 + `limit`(기본 50, 최대 100, 101 이상은 422 `TOO_LARGE`). 로그인 요청 필드 `id_token`, 전적 필터 쿼리 `result` | 3·5·6·9절 |

화면 명세와 Figma는 이 문서에서 고치지 않는다(PM #21). 대조표에서 새로 생긴 규칙은 "오너 결정 추가, PM #21에서 명세 반영"으로 따로 적었다.

## 1. 공통

| 항목 | 규칙 | 상태 |
|---|---|---|
| 스택 | FastAPI + PostgreSQL(SQLAlchemy + Alembic), 리플레이 파일은 GCS 비공개 버킷(로컬은 `fake-gcs-server`) | 기본값(design.md 1절) |
| 출처·접두어 | 웹과 API를 같은 출처에 둔다. 화면은 `/api/v1/*`로 부른다. CORS 없음. 아래 경로는 접두어를 생략한다 | 확정(PM), 접두어는 #25 |
| 인증 | httpOnly 쿠키 + 서버 세션. 쿠키 `__Host-gc_session`, 로그인 시각부터 30일 고정 만료(쓸 때 늘리지 않음). 만료 세션 행은 매일 도는 정리 작업이 지운다 | 확정(PM, #23) |
| 게스트 | httpOnly 쿠키 `__Host-gc_guest`. 첫 경기 시작 때 쿠키가 없으면 서버가 발급한다. 화면 스크립트는 게스트 값을 읽지도 보내지도 않는다. `guest_id`는 내부 값이라 응답에 넣지 않는다 | 확정(PM, #23) |
| 식별자 | 회원·게스트·경기는 UUID. 게임은 소문자 문자열 `game_id`(예: `volleyball`). AI 상대는 `opponent_id`(manifest의 `id`, 예: `volley-easy`) 하나만 API에 쓴다. 배포 ID(`deployment_id`)는 서버 내부 값이다. 경기는 서버가 시작 때 만든 `match_id` 하나로 구분한다(브라우저가 만드는 경기 ID나 별도 경기 토큰은 두지 않는다) | 확정(PM) |
| 게임 | 경기·리플레이·유저 Elo·리더보드·AI 상대는 `game_id`에 속한다. 게임별 API는 `/games/{game_id}/...`, 회원 본인 것은 `/games/{game_id}/me/...` | 확정(오너, 경로는 PM·#25) |
| 없는 ID | 경로의 `game_id`가 `games`에 없거나, 경로의 `match_id`가 없거나 남의 것이거나 경로의 게임과 다르면 `NOT_FOUND` 404. 본문·쿼리의 `game_id`·`opponent_id`가 없으면 `VALIDATION_ERROR` 422(`fields.<칸>` = `UNKNOWN`). 404는 경로 값에만 쓴다 | 확정(PM) |
| 시각 | 시간대를 포함해 저장한다(`timestamptz`, UTC). API는 ISO 8601로 주고, 화면이 한국 시간으로 표시한다("12월 23일 14:02"). 형식은 제안 | 제안 |
| 서버 시각만 | 경기 시각은 서버가 받은 시각 둘만 기록한다: `started_at`(시작을 받은 시각), `submitted_at`(결과를 받은 시각). 브라우저가 보낸 끝난 시각(`ended_at`)은 받지도 기록하지도 않는다. 목록 정렬·표시, Elo 다시 계산 순서, 보관 만료(`started_at` + 60일)는 모두 `started_at` 기준 | 확정(PM R-1~R-7) |
| 시간 길이 | 밀리초 정수, 이름은 `_ms`로 끝난다(`duration_ms`, `survived_ms`, `best_survived_ms`). 서버는 틱(프레임, 60틱 = 1초) 수로 저장하고 응답 때 `round(틱 × 1000 / 60)`으로 바꾼다. 브라우저가 보낸 시간은 쓰지 않는다. 학습 파일 안의 틱 값(`total_ticks`, `rallies`)은 AI 쪽 이름 그대로 둔다([4절](#버틴-시간-서버-계산)) | 확정(PM, #25) |
| Elo 값 | 서버는 소수로 저장한다(`double precision`). API는 정수로 반올림해 준다(`elo`, `elo_delta` 등). 값이 없으면 `null` | 확정(PM, #25) |
| 비율 | 0~1 소수(예: `0.583`). 표본이 없으면 `null` | 확정(#25) |
| 필드 이름 | API 필드, 리플레이 파일 필드, manifest 필드 모두 snake_case(예: `game_id`, `rules_version`, `match_id`, `user_score`, `ai_score`, `rated_match_count`, `user_side`, `best_survived_ms`). 버전 필드 이름은 `rules_version`. DB 칸과 같다. 옛 코드·design.md의 camelCase 이름(`rulesVersion`, `obsSize` 등)은 코드 복원 때 바꾼다([Q9](#10-열린-질문)) | 확정(PM 2026-12-23) |
| 코드 값 | `result`: `win` / `loss`만 쓴다. 포기는 `status` = `forfeit`, `result` = `loss`로 나눈다(#25 방식). `end_reason`(요청): `completed` / `forfeit`. 경기 상태 `status`(내부): `started` / `completed` / `forfeit`. `difficulty`: `easy` / `normal` / `hard` / `champion`. `algorithm`: `dqn`. `kind`: `user` / `ai`. `user_side`: 항상 `left` | 확정(PM, #25·#26 이름 맞춤) |
| 오류 응답 | `{ "code": "VALIDATION_ERROR", "message": "...", "fields": { "nickname": "TOO_LONG" } }`. `code`는 대문자 스네이크, `fields`는 칸 이름과 사유 코드. 받은 값을 되돌려 주지 않는다(FastAPI 기본 422 응답을 직접 정의해 입력값을 뺀다). 목록은 [9절](#9-api-후보-pm이-openapiyaml에서-확정) | 확정(형식, PM·#25) |
| 개인정보 | 구글 실명·이메일 원문·프로필 사진은 저장하지 않는다. 구글 계정은 `google_sub`로, 삭제 요청 확인은 `email_hmac`으로만 구분한다. 로그·테스트·문서에는 합성 데이터만 쓴다 | 확정(PM, L-02 실명 비공개) |

## 2. 데이터 모델 (MVP 화면에 필요한 필드만)

테이블은 `games`, `users`, `sessions`, `user_game_ratings`, `guests`, `ai_models`, `matches` 7개다. design.md 5절의 `users`·`guests`·`matches`에 게임 등록표(오너), 로그인 세션(PM), 게임별 유저 Elo(오너), AI 상대 목록(리더보드 AI 행·상대 카드·경기의 상대 기록)을 더했다.

### games

| 필드 | 타입 | 규칙 | 상태 |
|---|---|---|---|
| `game_id` | 문자열 | PK. 소문자·숫자·`-`만. MVP 등록 게임은 `volleyball` 하나 | 확정(오너), 형식은 제안 |
| `name` | 문자열 | 표시 이름(예: `Volley Cat`) | 확정(오너) |
| `rules_version` | 정수 | 지금 서버 코어의 규칙 버전(Volley Cat은 `RULES_VERSION`, 옛 코드 기준 2). 경기 시작·리플레이 검증에 쓴다 | 확정(오너), 값은 코어 복원 때 맞춤 |
| `created_at` | 일시 | 필수 | 제안 |

- 행은 마이그레이션으로 넣는다. 게임을 추가하는 API는 두지 않는다. 규칙 버전을 올리면 이 값을 같은 PR에서 올린다(AGENTS.md의 `RULES_VERSION` 규칙). 제안.

### users

| 필드 | 타입 | 규칙 | 상태 |
|---|---|---|---|
| `user_id` | UUID | PK. 본인 응답(`GET /me`, 로그인 응답)에만 준다. 리더보드·남의 화면에는 주지 않는다 | 확정(#25 응답 모양), 비공개 범위는 #23 |
| `google_sub` | 문자열 | 필수, 유일. 구글 ID 토큰의 `sub`. 응답에 내보내지 않는다 | 기본값(design.md), 비공개는 확정(#23) |
| `email_hmac` | 문자열 또는 null | 구글 ID 토큰의 `email_verified`가 true일 때만, 이메일의 HMAC-SHA256(서버 비밀 키). 원문은 저장하지 않는다. 로그인할 때마다 다시 계산해 바꾼다 | 확정(PM) |
| `email_hmac_key_version` | 정수 또는 null | `email_hmac`을 만든 키 버전. 키를 바꾸면 다음 로그인 때 새 키로 다시 계산한다 | 확정(PM, 키 버전 칸) |
| `nickname` | 문자열 또는 null | 첫 로그인 직후는 null. 정하면 바꿀 수 없다. 규칙은 [3절](#3-회원과-닉네임) | 확정(L-02) |
| `nickname_key` | 문자열 또는 null | 중복·예약어 검사용 정규화 값(NFC, 영문 소문자). 유일 제약 | 제안 |
| `terms_accepted_at` | 일시 | 첫 로그인 시각. L-01 "계속하면 동의" 문구에 따른 동의 시각이다. 체크박스는 없다 | 제안 |
| `created_at`, `updated_at` | 일시 | 필수 | 제안 |

### sessions

| 필드 | 타입 | 규칙 | 상태 |
|---|---|---|---|
| `token_hash` | 문자열 | PK. 세션 토큰(`secrets.token_urlsafe(32)`)의 SHA-256. 토큰 원문은 저장하지 않는다 | 확정(PM, #23) |
| `user_id` | UUID | `users` FK | 확정 |
| `claim_guest_id` | UUID 또는 null | 로그인 요청에 게스트 쿠키가 붙어 있었으면 그 게스트. 기록 이전은 이 게스트만, 이 세션에서 한 번만 한다(로그인 직후에만 이전) | 확정(PM: 로그인 직후만), 칸은 제안 |
| `created_at` | 일시 | 로그인 시각 | 확정 |
| `expires_at` | 일시 | `created_at` + 30일. 고정, 갱신 없음 | 확정(PM) |

- 로그인할 때마다 새 토큰을 만든다. 로그아웃하면 그 행을 지운다. 만료된 행은 매일 도는 정리 작업이 지운다. 확정(PM).

### user_game_ratings (게임별 유저 Elo와 리더보드 값)

| 필드 | 타입 | 규칙 | 상태 |
|---|---|---|---|
| `user_id`, `game_id` | UUID, 문자열 | 복합 PK. 유저와 게임 조합마다 1행. 그 게임의 첫 회원 경기를 저장할 때 만든다 | 확정(오너), 생성 시점은 제안 |
| `elo` | 숫자 | 그 게임의 현재 Elo(소수). 시작값 1000 | 확정(LB-01, 오너, PM: 소수 저장) |
| `rated_match_count` | 정수 | 그 게임에서 Elo에 반영된 회원 경기 수(포기 포함). 리더보드 5경기 조건에 쓴다 | 확정(5경기), 칸은 제안 |
| `best_survived_ticks` | 정수 또는 null | 그 게임 회원 경기 중 `status` = `completed`인 경기의 가장 긴 버틴 시간(프레임). `forfeit` 경기(30분 상한, 24시간 기한, 스스로 포기)는 넣지 않는다. 응답 `best_survived_ms`, 리더보드 동점 2순위 | 확정(오너 결정 추가, PM 동점 규칙, `completed`만은 PM) |
| `last_rated_at` | 일시 또는 null | 지금 Elo를 만든 마지막 경기의 `started_at`. 리더보드 동점 3순위("먼저 기록한 순") | 확정(PM 동점 규칙), 칸은 제안 |
| `updated_at` | 일시 | 필수 | 제안 |

- 행이 없으면 그 게임 경기가 없는 것이다. 응답에서는 `elo` 1000, 경기 수 0으로 보인다. 확정(#25).
- 값은 모두 `matches`에서 다시 계산할 수 있는 집계다. 경기 저장 트랜잭션에서 함께 갱신하고, 어긋나면 다시 만드는 관리 명령을 2단계에 둔다. 제안.
- Elo 변동 기록 테이블은 따로 두지 않는다. 경기마다 `user_elo_before`·`user_elo_after`를 저장하므로 그것이 변동 기록이다(S-01 "지난 경기 증감", R-01 "이전 → 이후"). 제안.

### guests

| 필드 | 타입 | 규칙 | 상태 |
|---|---|---|---|
| `guest_id` | UUID | PK. 서버 내부 ID. 화면·응답에 내보내지 않는다(로그에는 이 내부 ID만 남긴다) | 확정(PM) |
| `token_hash` | 문자열 | 유일. 게스트 토큰(`secrets.token_urlsafe(32)`)의 SHA-256. 원문은 쿠키에만 있다 | 확정(PM, #23) |
| `created_at` | 일시 | 필수 | 확정 |
| `linked_user_id` | UUID 또는 null | 더 쓰지 않는다. 옮길 때 행을 지우므로 항상 비어 있다. 칸은 나중에 없앤다 | 제안(#46) |
| `linked_at` | 일시 또는 null | 위와 같음 | 제안(#46) |

- 회원으로 옮기지 않은 게스트는 마지막 경기 시작 뒤 60일(경기가 없으면 `created_at` 뒤 60일)에 게스트 행, 경기 행, 남은 리플레이 파일을 함께 지운다([7절](#7-리플레이-보관과-삭제)). 마지막 경기 시각은 `matches`에서 구한다. 확정(오너 2026-12-24). 회원으로 옮긴 게스트의 행은 옮기는 그 자리에서 지운다([5절](#게스트-기록-이전-post-meguest-claims-l-01)). 확정(오너 2026-12-24).

### ai_models (배포된 AI 상대)

배포 잡이 manifest를 쓸 때 같은 내용을 이 테이블에 넣는다(제안. 넣는 명령은 2단계에서 Back이 만들고, 배포 잡에서 부르는 것은 AI·DevOps와 정한다).

| 필드 | 타입 | 규칙 | 상태 |
|---|---|---|---|
| `deployment_id` | UUID | PK. 서버 내부 값(API에 내보내지 않음). 같은 `opponent_id`를 다시 배포하면 새 행 | 확정(PM: 내부 값) |
| `game_id` | 문자열 | 이 AI가 속한 게임(`games` FK). 게임별 상대 목록·리더보드 AI 행에 쓴다 | 제안(게임별 리더보드에 필요) |
| `opponent_id` | 문자열 | manifest `id`(예: `volley-easy`). API의 상대 ID. 한 게임 안에서 현재 배포(`retired_at` null)는 `opponent_id`마다 하나 | 확정(PM, #25) |
| `name`, `tagline` | 문자열 | 이름(아기 고양이 등), 한 줄 소개 | 확정(H-01 상대 카드), 칸 이름은 #25 |
| `character_key` | 문자열 | 화면이 캐릭터 그림을 고르는 키. 쉬움부터 `kitten`, `trainee`, `veteran`, `champion` | 확정(#25 응답 모양, 값은 PM 2026-12-24 #58) |
| `difficulty` | 코드 | `easy` / `normal` / `hard` / `champion`(화면 배지 초급 AI·중급 AI·고급 AI·최강 AI) | 확정(H-01, design.md 4-2) |
| `algorithm` | 코드 | `dqn`. 응답에는 남기고 화면에는 표시하지 않는다(오너 결정 2026-12-24). 다른 알고리즘은 그때 오너가 정한다 | 확정(H-01, #25) |
| `elo` | 숫자 또는 null | 배포 때 잰 고정 Elo(AI #17). 없으면 null("Elo 배포 때 측정"). API는 정수 | 확정(H-01, LB-01) |
| `model` | JSON | 브라우저 실행값: 가중치 파일 URL, `layers`, `rules_version`, `obs_size`, `num_actions`, `frame_skip`, `temperature`, `reaction_delay`(서버의 AI 입력 대조에도 쓴다). 서버 전용 칸 `weights_sha256`과 `score_blind`(등록 때 가중치 첫 층의 점수 두 칸이 모두 0인 것을 확인했으면 true, 아니면 칸이 없음)는 응답에 내보내지 않는다 | 기본값(옛 manifest), 모양은 #25 |
| `source` | 문자열 | MLflow 모델 버전(예: `models:/volley-agent/3`). 응답에 내보내지 않는다 | 기본값(옛 manifest) |
| `deployed_at` | 일시 | 배포일(LB-01 열) | 확정(LB-01) |
| `retired_at` | 일시 또는 null | 다음 배포로 내려간 시각. null이면 현재 배포 | 제안 |

- `model.rules_version`·`obs_size`·`num_actions`가 현재 코어와 다르면 상대 목록에서 뺀다(design.md 4-1).

### matches

경기 시작 API가 행을 `started` 상태로 만들고, 결과 저장이 `completed`나 `forfeit`으로 끝낸다.

| 필드 | 타입 | 규칙 | 상태 |
|---|---|---|---|
| `match_id` | UUID | PK. 경기 시작 때마다 서버가 무작위로 새로 만든다. 결과 저장 멱등·보관 결과의 기준 | 확정(PM, #23) |
| `game_id` | 문자열 | 경기한 게임(`games` FK). 시작 경로에서 정하고, 저장 요청의 값은 대조에만 쓴다 | 확정(오너, #23) |
| `deployment_id` | UUID | 상대 AI 배포(내부). 시작 때 `opponent_id`의 현재 배포로 정한다. 응답의 `opponent`(OpponentRef)는 이 배포 행에서 만들므로 재배포 뒤에도 지난 경기 표시가 바뀌지 않는다 | 확정(PM, #25) |
| `user_id` | UUID 또는 null | 회원이 시작한 경기면 그 회원. 게스트 이전 때 채운다 | 기본값(design.md `player_ref`) |
| `guest_id` | UUID 또는 null | 게스트가 시작한 경기면 그 게스트. 회원으로 옮기면 비운다 | 확정(오너 2026-12-24) |
| `migrated_from_guest` | 참/거짓 | 기본 `false`. 게스트에서 옮긴 경기면 `true`. 어느 게스트였는지는 남기지 않는다 | 확정(#25 표시, 칸은 #46) |
| `status` | 코드 | `started` / `completed` / `forfeit` | 확정(#25 `end_reason`과 같은 값) |
| `seed` | 정수 또는 null | 서버가 시작 때 정한 시드. 원본 리플레이를 지울 때 비운다([7절](#학습용-익명-사본)) | 확정(PM, #23), 비우기는 오너 2026-12-24 |
| `rules_version` | 정수 | 시작 때 `games.rules_version`. 저장된 리플레이의 값과 같아야 한다 | 확정(오너: 리플레이에 규칙 버전 저장) |
| `started_at` | 일시 | 서버가 시작을 받은 시각. Elo 계산 순서·60일 보관의 기준 | 확정(PM, 서버 시각) |
| `submit_deadline` | 일시 | 서버 `started_at` + 24시간. 이 안에 결과가 오지 않으면 `forfeit`(`result` = `loss`) | 확정(오너 2026-12-23, [Q3](#10-열린-질문)) |
| `submitted_at` | 일시 또는 null | 서버가 결과를 받은 시각. 시각 검사(검증 4번)에만 쓴다 | 제안 |
| `result` | 코드 또는 null | `win` / `loss`만. 포기(사용자 포기, 기한 초과)는 `status` = `forfeit`이고 `result` = `loss`다. 우승 여부(`record.won`)는 `result = win` | 확정(PM, G-02, LB-01, #25, 오너 결정 추가) |
| `user_score`, `ai_score` | 정수 또는 null | 재시뮬레이션으로 서버가 계산한 실제 점수. 포기면 포기 시점 점수. API 이름도 같다 | 확정(#25, [Q11](#10-열린-질문)) |
| `rally_results` | 비트열 또는 null | 랠리 순서별 득점자(유저 1, AI 0). Elo 계산은 `user_score`·`ai_score`만 쓴다. 원본 리플레이를 지울 때 비운다([7절](#학습용-익명-사본)) | 제안, 비우기는 오너 2026-12-24 |
| `point_frames` | 정수 배열 또는 null | 득점한 프레임 번호. V-01 이전·다음 득점 이동에 준다 | 제안(#25 리플레이 응답) |
| `frames` | 정수 또는 null | 리플레이 전체 프레임 수. 응답 `duration_ms`(R-01 경기 시간) | 제안 |
| `survived_ticks` | 정수 또는 null | 버틴 시간. 일시정지를 뺀 실제 플레이 틱 수([4절](#버틴-시간-서버-계산)). 응답 `record.survived_ms` = `round(틱 × 1000 / 60)` | 확정(오너 2026-12-23, [Q2](#10-열린-질문)) |
| `user_side` | 코드 | 항상 `left`(P1). 경기 응답에 그대로 준다 | 확정(G-01 왼쪽 고정, PM 공개 이름) |
| `ai_elo_at_match` | 숫자 또는 null | 시작 때 상대 AI의 고정 Elo를 복사. 다시 계산해도 같은 값이 나오게 한다 | 제안 |
| `user_elo_before`, `user_elo_after` | 숫자 또는 null | 회원 경기의 Elo 변화(소수). 게스트 경기와 Elo 없는 AI 상대 경기는 null. 응답 `elo.before`·`elo.after`·`elo.delta`는 각각 반올림한 정수이고 `delta` = `after − before`(반올림한 값끼리) | 확정(R-01, PM 정수), null 규칙은 [Q5](#10-열린-질문) |
| `replay_version` | 정수 또는 null | 리플레이 형식 버전(형식은 AI #17) | 확정(design.md 3절) |
| `replay_key` | 문자열 또는 null | GCS 객체 키 `replays/{game_id}/{yyyy}/{mm}/{match_id}.json.gz`. 연월은 서버 `started_at`(UTC) 기준. 파일은 gzip으로 압축한 JSON(`.json.gz`)이고, 안의 필드 형식은 AI #17이 정한다. 키에 회원·게스트 정보는 넣지 않는다(`match_id`는 무작위 UUID). GCS 객체 메타데이터에 `game_id`·`rules_version`을 적는다 | 확정(PM) |
| `ai_check_count` | 정수 | 기본 0. AI 입력 대조를 계산한 횟수([8절](#8-권한과-호출-제한) 경기별 한도). 차례가 오지 않았거나(429) 서버가 대조하지 못한 경우(500)는 세지 않는다 | 제안(#64, SEC-33-13) |
| `replay_deleted_at` | 일시 또는 null | 60일 만료·삭제 요청으로 지운 시각(파일이 없던 경기도 정리 작업이 확인한 시각을 적는다). 응답 `replay_available` = `replay_key`가 있고 60일이 지나지 않음 | 제안 |

## 3. 회원과 닉네임

| 항목 | 규칙 | 상태 |
|---|---|---|
| 로그인 | 구글 하나. 화면이 구글 ID 토큰을 `POST /auth/google`의 `id_token`으로 보내고, API가 라이브러리로 서명·`aud`·`iss`·`exp`를 확인한다. `google_sub`로 회원을 찾거나 만들고 새 세션 쿠키를 준다. 응답 `{ user: { user_id, nickname }, is_new_user }` | 확정(구글 하나, PM 쿠키 세션), 검증은 #23 2절, 모양은 #25 |
| 검증 실패 | 401 `INVALID_CREDENTIALS` 하나로 답한다(사유를 나누지 않음). 화면은 "로그인하지 못했어요. 다시 시도해 주세요". #25의 `GOOGLE_AUTH_FAILED`는 이 이름으로 바꾼다 | 확정(PM, #23, L-01) |
| 로그인 CSRF | `Origin`이 허용 출처인지 보고, 본문은 `application/json`만 받는다. 기록 이전은 로그인과 별도 요청이다 | #23 2절 |
| 첫 로그인 | 회원을 만들고 `nickname`은 null로 둔다. 화면은 `nickname: null`이면 L-02를 연다. 게임별 Elo는 그 게임 첫 경기 때 1000으로 시작한다 | 확정(L-02, 시작 1000, #25) |
| 닉네임 형식 | 앞뒤 공백을 지우고 NFC 정규화한 뒤 `^[가-힣A-Za-z0-9]{2,12}$`. 공백·기호·자모(ㄱ, ㅏ) 불가. 사유 코드(`fields.nickname`): 빈 값 `REQUIRED`, 2자 미만 `TOO_SHORT`, 12자 초과 `TOO_LONG`, 허용 문자 밖 `INVALID_FORMAT`. 화면 문구는 모두 같다 | 확정(2~12자, 한글·영문·숫자), 정규식은 #23, 사유 코드는 공통 사유 코드 규칙 |
| 닉네임 중복 | 영문 대소문자를 구분하지 않고 겹치면 `NICKNAME_TAKEN` 409(이 코드는 중복에만 쓴다). 유일 제약으로 동시 요청도 막는다 | 확정(중복 불가), 대소문자는 #23·#25 |
| 닉네임 예약어 | AI 상대 이름(`ai_models.name` 전체, 예: 아기 고양이·챔피언 고양이), `AI`, `운영자`, `관리자`, `admin`, `gamecat`. 공백을 뺀 `nickname_key`가 예약어와 같거나 예약어를 포함하면 거부한다. 응답은 `VALIDATION_ERROR` 422(`fields.nickname` = `RESERVED`) | 확정(PM), 목록은 제안 |
| 닉네임 변경 | 한 번 정하면 바꿀 수 없다. 다시 정하려 하면 `NICKNAME_ALREADY_SET` 409 | 확정(MVP 변경 불가) |
| 닉네임 전 | 로그인과 경기 저장(Elo 갱신 포함)은 된다. 리더보드에는 오르지 않는다. 다음 접속 때 `GET /me`의 `nickname: null`로 다시 L-02 | 확정(L-02), Elo 갱신은 제안 |
| 로그인 만료 | 401 `UNAUTHORIZED`. 화면은 결과를 `match_id`와 함께 보관했다가 다시 로그인한 뒤 같은 `match_id`로 올린다([5절](#로그인-만료-중-보관한-결과)) | 확정(README 공통 상태) |
| 로그아웃 | `POST /auth/logout`. 세션 행을 지우고 쿠키 삭제 `Set-Cookie`를 준다. 세션이 없거나 만료여도 204. `Origin` 확인에 실패하면 401 `UNAUTHORIZED`. 화면 버튼 위치는 PM #21 | 확정(PM, #25), #23 2절 |
| 아바타 | MVP 밖. 구글 사진을 저장하지 않고 API도 아바타 값을 주지 않는다 | 확정(PM) |
| 남의 정보 | 다른 회원의 전적·리플레이 API는 두지 않는다. 리더보드에는 닉네임과 리더보드 값만 보인다 | 확정(MVP 제외) |
| 계정 삭제 | `DELETE /me`. 계정 화면에서 회원이 직접 지운다. 세션과 `Origin`을 확인하고 본문 `{"confirm": true, "user_id": "<화면이 확인한 계정 ID>"}`를 받는다. `user_id`가 세션의 계정과 다르면 `ACCOUNT_MISMATCH` 409로 거절하고 아무것도 지우지 않는다(기록 삭제도 같다). 문의 메일로도 받는다. 범위는 [7절](#7-리플레이-보관과-삭제) | 확정(오너 2026-12-24, #50) |

## 4. 경기 시작·저장과 검증

### 경기 시작 (`POST /games/{game_id}/matches`)

- 받는 값: `{ opponent_id }`. 규칙 버전은 시작에서 받지 않고 결과 저장에서만 확인한다. 회원이면 세션 쿠키, 아니면 게스트 쿠키로 주인을 정한다. 게스트 쿠키도 없으면 새 게스트를 만들고 `__Host-gc_guest` 쿠키를 준다. 확정(PM, #23, #25).
- 세션 쿠키가 왔는데 만료됐거나 없는 세션이면 게스트로 넘기지 않고 `UNAUTHORIZED` 401(회원 경기로 시작하려던 요청이다. 화면은 L-01을 연다). 확정(PM).
- `opponent_id`가 그 게임의 현재 배포에 없으면 `VALIDATION_ERROR` 422(`fields.opponent_id` = `UNKNOWN`). 확정(PM: 본문 값은 422).
- 서버가 정한다: `match_id`, `seed`, `rules_version`(그때의 `games.rules_version`을 행에 기록), `started_at`, `submit_deadline`. 시드는 요청에서 받지 않는다(#23 C-07).
- `matches` 행을 `started`로 만든다. `game_id`, `deployment_id`, `seed`, `rules_version`, `ai_elo_at_match`를 이때 기록한다.
- 응답 201: `{ game_id, match_id, seed, started_at, user_side, opponent }`(`user_side`는 항상 `left`, `opponent`는 OpponentRef `{ opponent_id, name, difficulty, algorithm }`). 확정(#25, PM).
- 멱등 아님: 경기 시작은 부를 때마다 서버가 `match_id`를 새로 발급한다. 네트워크 재시도로 다시 부르면 새 경기가 되고, 응답을 받지 못한 경기는 기한이 지나면 정리된다(아래). 확정(PM).
- G-02 "처음부터 다시"(회원)는 지금 경기를 포기로 저장한 뒤 새 경기를 시작한다. 게스트는 지금 경기를 저장하지 않고 새로 시작한다(지금 경기는 지우지 않고, 서버 `started_at` 기준 24시간이 지나면 서버가 `status` = `forfeit`, `result` = `loss`로 끝낸다. 아래 기한이 지난 경기).

### 결과 저장 (`POST /games/{game_id}/matches/{match_id}/result`)

- 받는 값: `{ end_reason, rules_version, replay }`. `end_reason`은 `completed`/`forfeit`, `replay`는 `{ game_id, version, rules_version, seed, inputs }`(형식은 AI #17). 점수·승패·경기 시간·버틴 시간·Elo는 서버가 리플레이를 재현해 정한다. 화면이 계산한 결과(`client_result`)는 받지 않는다. 확정(PM).
- 규칙 버전: 규칙 버전 확인은 결과 저장에서만 한다. 요청의 `rules_version`이 서버 규칙(`games.rules_version`)과 다르면 `RULES_OUTDATED` 409로 막는다. 배포 뒤 열어 둔 오래된 화면은 결과 저장 때 이 응답을 받고, 보관한 결과를 지운 뒤 새로 고침 안내를 보인다. 확정(PM).
- 경로의 `match_id`가 없거나, 경로의 `game_id`가 그 경기의 게임과 다르면 `NOT_FOUND` 404.
- 주인 확인은 **경기 행의 주인 종류**로 한다(요청에 세션과 게스트 쿠키가 함께 와도 어느 쪽을 우선하지 않는다). 확정(PM, Front 필수).
  - 회원 경기(`user_id` 있음): 유효한 세션이 없으면 `UNAUTHORIZED` 401(화면은 결과를 보관하고 L-01을 연다). 세션의 회원이 다르면 `MATCH_OWNER_MISMATCH` 409(화면은 보관한 결과를 지운다). 게스트 쿠키는 보지 않는다.
  - 게스트 경기(`guest_id`만 있음): 게스트 쿠키로 비교한다. 세션은 보지 않는다. 쿠키가 없거나 다른 게스트면 `MATCH_OWNER_MISMATCH` 409.
  - 근거: 경기 중 세션이 만료되고 게스트 쿠키가 남은 경우(401이어야 함), 게스트 결과를 보관한 채 로그인한 경우(게스트로 비교해야 함)를 둘 다 맞게 처리한다. #23 Q-7, #25 Q8.
- `replay.game_id`가 `games`에 없으면 `VALIDATION_ERROR` 422(`fields.replay.game_id` = `UNKNOWN`). 있지만 그 경기의 게임과 다르면 `REPLAY_REJECTED`(`MISMATCH`). 게임·상대·시드·규칙 버전은 `match_id`에 서버가 기록한 값을 쓴다. 확정(PM, #23).
- 게스트가 스스로 끝내는 경기는 `completed`(15점)만 올린다. 게스트 포기·"처음부터 다시"는 기록하지 않는다(G-02). `NOT_ALLOWED`는 게스트가 30분(108,000틱) 전에 스스로 보낸 `forfeit` 요청에만 쓴다(`VALIDATION_ERROR`, `fields.end_reason` = `NOT_ALLOWED`). 30분에 닿은 리플레이와 24시간 기한 초과는 서버가 끝내는 경우라 게스트 경기도 `status` = `forfeit`, `result` = `loss`로 끝낸다(30분 리플레이는 요청 `end_reason`과 관계없이 받는다, 아래 검증 2번). 확정(PM).
- 크기 상한: 프레임 108,000개(60fps로 30분). 넘으면 `VALIDATION_ERROR`(`fields.replay.inputs` = `TOO_LONG`). 15점 경기는 보통 수 KB다(design.md 3절). 확정(PM 지시, #25).
- 멱등: 같은 `match_id`와 같은 내용이면 처음 결과를 그대로 200으로 준다(로그인 만료 뒤 재저장, 네트워크 재시도 안전). 다른 내용이면 `MATCH_ALREADY_RECORDED` 409. 기한이 지나 포기로 처리된 경기에 올려도 409다. 같은 내용은 본문(`end_reason`, `rules_version`, `replay`)이 바이트 단위로 같은 것이다. 확정(PM).
- 기한: `submit_deadline`(서버 `started_at` + 24시간)이 지나면 저장을 받지 않는다. 기한이 지났는지는 서버가 서버 시각으로 판정한다. 확정(오너, [Q3](#10-열린-질문), 서버 판정은 PM).

### 검증 (한 트랜잭션)

1. 리플레이의 `version`(리플레이 형식 버전)이 서버가 읽을 수 있는 형식인지 본다. 아니면 `REPLAY_REJECTED`(`fields.replay` = `UNSUPPORTED_VERSION`). 규칙 버전은 둘로 나눈다: 결과 저장 요청의 `rules_version`이 서버 규칙과 다르면 `RULES_OUTDATED` 409(위 결과 저장), 리플레이 안의 `rules_version`이 시작 때 행에 기록한 값과 다르면 `REPLAY_REJECTED`(`MISMATCH`). `UNSUPPORTED_VERSION`은 리플레이 형식 버전만 뜻하고, 규칙 버전 차이에는 쓰지 않는다. 확정(PM).
2. 행의 `game_id`에 맞는 Python 코어로, 행의 시드로 재시뮬레이션한다. `completed`는 마지막 프레임에서 경기가 끝나 있어야 하고(한쪽 15점), `forfeit`은 끝나 있지 않아야 한다. 경기가 끝난 뒤의 프레임이 남아 있어도 거부한다. 예외로, 프레임이 정확히 108,000개(30분)이고 그때까지 15점이 나지 않은 리플레이는 30분 상한 종료로 보고, 요청 `end_reason`과 관계없이 `status` = `forfeit`, `result` = `loss`로 저장한다(회원·게스트 모두, 아래 버틴 시간 6번). 확정(PM). 리플레이의 `seed`가 행과 다르거나 결과가 어긋나면 `REPLAY_REJECTED`(`MISMATCH`).
3. AI 쪽 입력(P2)을 행의 배포 모델과 `model` 손잡이 값으로 서버가 다시 만들어 비교한다. 다르면 `REPLAY_REJECTED`(`MISMATCH`). 온도 난수의 시드 규칙은 AI #17과 정한다([Q4](#10-열린-질문)). 확정(#23 4절 권장), 방법은 AI #17.
   - 전제: 서버가 AI 입력을 다시 만들려면 AI의 난수(온도 샘플링 등)가 경기 시드에서 나온 시드 난수여야 하고, 같은 관측에 Python 모델과 TS(브라우저) 모델의 출력이 비트 단위로 같아야 한다. 이 비트 일치 테스트는 2단계 요구사항이다.
   - 서버가 대조하지 못하면(가중치 파일 없음, 해시 불일치, 모델 오류, 계산 한도 초과) 건너뛰지 않고 `INTERNAL_ERROR` 500으로 거부한다. 경기는 `started`로 남아 다시 보낼 수 있다. 확정(PM 2026-12-24, #41).
   - 다른 검사(재시뮬레이션·종료 상태·시각)를 먼저 하고 AI 대조는 마지막에 한다. 요청 안에서 기다리되 별도 프로세스 하나에서 계산한다(대기 20초, 계산 90초). 기다리는 요청이 8개를 넘거나 20초 안에 차례가 오지 않으면 `RATE_LIMITED` 429와 `Retry-After`를 준다. 기다리는 동안 DB 잠금을 풀고, 끝나면 다시 잠가 경기 상태·기한·본문 해시를 확인한다. 확정(DevOps 2026-12-24, #41).
   - 경기마다 AI 대조 계산은 3번까지다(설정값, [8절](#8-권한과-호출-제한)). 넘으면 계산하지 않고 `RATE_LIMITED` 429와 남은 기한(초)을 `Retry-After`로 준다. 마지막 틱만 바꾼 리플레이를 거듭 보내 매번 전체 계산을 시키는 것을 막는다. 정상 경기는 한 번에 저장되고, 저장된 뒤 같은 본문 재전송은 계산 없이 처음 결과를 준다. 제안(#64, SEC-33-13).
4. 시각 검사: `submitted_at − started_at`이 `frames ÷ 60`초보다 2초 넘게 짧으면 거부한다(`REPLAY_REJECTED`, `MISMATCH`. 시각 검사 실패라는 것은 서버 로그와 이상치 감시에만 남긴다). 실제 시간보다 빨리 만든 리플레이를 막는다.
5. 점수·승패·랠리 순서·득점 프레임·`frames`·`survived_ticks`를 재시뮬레이션 결과로 정한다. 왼쪽(P1)이 유저다.
6. 리플레이 파일을 GCS에 올리고 행을 `completed`/`forfeit`으로 바꾼다. 회원 경기면 그 게임의 `user_game_ratings`(Elo와 집계 칸)를 갱신한다([5절](#5-elo와-전적)).

- 같은 회원·같은 게임의 결과 처리는 `user_game_ratings` 행을 잠그고(`SELECT … FOR UPDATE`, 없으면 만들고 잠금) 순서대로 한다. Elo가 동시에 두 번 갱신되지 않게 한다.
- GCS 업로드가 실패하면 행을 `started`로 두고 `INTERNAL_ERROR`를 준다. 화면은 R-01 "기록을 저장하지 못했어요. 다시 시도"로 같은 `match_id`를 다시 올린다.
- `REPLAY_REJECTED`의 사유 코드는 `fields.replay`에 하나 준다: `UNSUPPORTED_VERSION`, `MISMATCH` 둘뿐이다. 불일치는 리플레이 안의 규칙 버전·재시뮬레이션·시드·게임·AI 입력·서버 시각 검사 어느 쪽이든 공개 API에서는 `MISMATCH` 하나로 합친다. 어느 쪽이 어긋났는지는 서버 로그와 이상치 감시에만 남긴다(부정 사용자에게 판정 단서를 덜 주기 위해). `REPLAY_REJECTED`를 받으면 화면은 보관한 결과를 지운다(다시 보내도 같은 결과다). 화면은 `UNSUPPORTED_VERSION`만 따로 새로 고침 안내를 보인다(형식 버전 차이는 오래된 화면 탓이라 부정 판정 단서가 되지 않는다). `MISMATCH`는 하나로 처리해 사유를 나눠 보이지 않고, 다시 시도 없이 저장 실패 문구를 보인다. 확정(PM 2026-12-23).

### 기한이 지난 경기 (`started`인 채 `submit_deadline` 지남)

- 회원 경기: 포기 패로 처리한다(`status` = `forfeit`, `result` = `loss`). 점수를 모르므로 0 : 0에서 포기한 것으로 보고, Elo는 남은 랠리 15개를 모두 AI 득점으로 센다. 버틴 시간은 null(최고 기록에 영향 없음), `duration_ms` 0. 확정(오너 2026-12-23: 24시간 안에 결과가 없으면 `forfeit`, `result` = `loss`, [Q3](#10-열린-질문)).
- 게스트 경기: 서버 `started_at` 기준 24시간이 지나면 서버가 `status` = `forfeit`, `result` = `loss`로 끝낸다(버틴 시간 null). 게스트는 Elo가 없으므로 Elo 반영은 없다. 확정(PM 2026-12-23).
- 매일 도는 정리 작업과, 그 회원의 다음 결과 처리 때 함께 처리한다(다음 경기 Elo가 순서대로 계산되게).
- 질 것 같은 경기를 꺼서(탭 닫기·연결 끊기) Elo와 승률을 지키는 플레이를 막는다.

### 버틴 시간 (서버 계산)

목표: 브라우저가 보낸 시간을 믿지 않고, 일부러 경기를 끄거나 늦추는 플레이가 유리해지지 않게 한다. 확정(오너 2026-12-23): **일시정지를 뺀 실제 플레이 틱을 `round(틱 × 1000 / 60)` ms로 바꾼 값**(`survived_ms`). 리더보드에는 그 사람의 `best_survived_ms`와 `has_won_vs_ai`(그 회원이 회원 경기에서 AI를 한 번이라도 이긴 적이 있는지)를 함께 보이고, 순위는 Elo다([Q1·Q2](#10-열린-질문)).

1. **실제 플레이 틱만 센다.** 재시뮬레이션한 리플레이의 틱을 센다. G-02 일시정지 중에는 게임이 진행되지 않아 리플레이에 프레임이 없으므로 저절로 빠진다. 탭 전환·창 포커스 잃음도 G-02로 멈추므로 같다. 득점 뒤 서브 대기(`POINT_PAUSE_FRAMES`, 60틱)는 일시정지가 아니므로 플레이 틱에 넣는다.
2. **끝까지 센다.** 우승이면 유저가 15점을 낸 프레임까지, 패배면 AI가 15점을 낸 프레임까지다. 랠리를 더 하면 시간이 늘기만 하므로 중간에 끝내서 더 긴 기록을 얻을 수 없다.
3. **기권.** 포기는 패배이고 버틴 시간은 포기한 프레임까지다. 계속했으면 같거나 더 길었을 시간이라 시간 면에서 유리하지 않다. Elo는 남은 랠리를 모두 AI 득점으로 세므로 끝까지 져도 포기보다 나쁘지 않다. 포기 경기의 버틴 시간은 그 경기에만 기록하고 최고 기록(`best_survived_ms`)과 `is_best_survival`에는 넣지 않는다. 확정(PM).
4. **연결 끊김·탭 닫기.** 기한 안에 저장이 없으면 회원 경기는 포기 패(버틴 시간 없음)다. 끄는 것이 끝까지 하는 것보다 유리하지 않다.
5. **서버 시각 대조.** 서버가 시작 시각과 시드를 정하고(시드 고르기 불가), 저장 시각과 프레임 수를 비교한다(검증 4번). 저장은 기한 안에만 받는다.
6. **상한·하한.** 한 경기는 플레이 시간 30분(108,000틱)까지다. 화면은 108,000틱에서 경기를 멈추고 그 리플레이를 결과 저장으로 보낸다. 새 `end_reason` 값은 만들지 않고, 이때 화면의 `end_reason`은 `completed`로 고정한다(PM). 서버는 리플레이가 108,000틱에 닿았는지로 판정해 요청 `end_reason`과 관계없이 `status` = `forfeit`, `result` = `loss`로 끝낸다(검증 2번). 버틴 시간(`survived_ms`)은 실제 플레이 시간(약 30분) 그대로 그 경기에 기록하지만 `forfeit`이므로 최고 기록과 `is_best_survival`에는 넣지 않고(일부러 30분까지 끄는 플레이가 유리하지 않게, PM), 회원 Elo는 기존 포기 규칙(남은 랠리를 모두 AI 득점)으로 계산한다. 회원·게스트 경기 모두 같다(게스트는 Elo 반영 없음). 확정(오너 2026-12-23, 게스트·판정 방식은 PM). 108,000틱을 넘는 리플레이는 받지 않는다. `completed`는 득점 15번 이상이 있어야 하므로 따로 하한을 두지 않는다.
7. **AI 입력 대조.** 시각 검사만으로는 AI 쪽 입력을 꾸며 AI를 멈추게 한 리플레이를 막지 못하므로 검증 3번이 함께 필요하다.
8. 사람 대신 자동 입력 프로그램이 실제 시간에 맞춰 둔 경기는 서버가 구분하지 못한다. MVP에서는 수용하고 위험으로 기록한다([Q6](#10-열린-질문), #23 R-11).

### 응답 (R-01)

`{ game_id, match_id, status, result, started_at, duration_ms, user_side, record, is_best_survival, elo }`. `record`는 MatchRecord `{ won, survived_ms, user_score, ai_score }`, `elo`는 `{ before, after, delta }`(정수, 게스트와 Elo 없는 상대는 `null`). 요청의 `end_reason`은 응답에 넣지 않는다. 포기는 `status` = `forfeit`으로 알 수 있다. 확정(#25, PM).

- `is_best_survival`: 이번 경기가 이 사용자의 이 게임 최고 버틴 시간(`best_survived_ticks`)을 새로 세웠으면 `true`. 회원의 `status` = `completed` 경기만 계산하고, 게스트 경기와 `forfeit` 경기(30분 상한, 24시간 기한, 스스로 포기)는 `false`. 같은 값과 같으면 새 기록이 아니다(`false`). 멱등 재전송은 처음 응답의 값을 그대로 준다. 확정(PM, Front 재검수 필수).

### 기권(포기) 처리

| 항목 | 규칙 | 상태 |
|---|---|---|
| 대상 | 회원의 G-02 "경기 포기하고 홈으로", "처음부터 다시"(확인 창 뒤). 둘 다 `end_reason: forfeit`으로 올리고, 서버는 `status` = `forfeit`, `result` = `loss`로 저장한다 | 확정(G-02, #25) |
| Elo | 포기 시점부터 AI가 15점이 될 때까지의 남은 랠리를 모두 AI 득점으로 세어 계산한다. 예: 7 : 5에서 포기하면 AI 득점 10랠리를 `rally_results` 뒤에 더해 계산한다 | 확정(LB-01, R-01, G-02) |
| 점수 | 실제 포기 시점 점수와 포기 배지를 저장·표시한다 | 확정([Q11](#10-열린-질문), #25) |
| 버틴 시간 | 포기한 프레임까지. 그 경기의 `survived_ms`로만 기록하고 최고 기록(`best_survived_ms`)과 `is_best_survival`에는 넣지 않는다 | 확정(오너, [Q2](#10-열린-질문), 최고 기록 제외는 PM) |
| 경로 | 결과 저장과 같은 경로(`end_reason: forfeit`)를 쓴다. 별도 `/forfeit` 경로는 두지 않는다. 포기 시점까지의 랠리를 Elo에 넣으려면 리플레이가 필요하기 때문이다([Q12](#10-열린-질문)) | 확정(PM 2026-12-23) |
| 게스트 | 스스로 포기는 기록 없음(서버가 끝내는 30분 상한·24시간 기한은 `forfeit`으로 남는다, [4절](#4-경기-시작저장과-검증)) | 확정(G-02, 서버 종료는 PM) |

### 유저 승률 (회원, AI별)

- 정의: 회원 경기 중 유저가 이긴 비율 = 유저 승 ÷ 회원 경기 수. 포기(기한 초과 포기 포함)는 유저 패로 센다. 게스트 경기는 세지 않는다(옮기기 전 게스트 경기도 세지 않는다). 확정(LB-01, design.md 4-2).
- LB-01 AI 행의 값(`user_win_rate`)은 그 AI와 둔 회원 경기만 센다(AI는 한 게임에 속하므로 게임별로 나뉜다). 재배포 때 나눠 셀지는 [Q13](#10-열린-질문).
- 경기 수가 0이면 null("—"). 0과 구분한다. 확정(#25).
- 같은 값을 design.md 4-2 "출시 후 보정"에 쓴다. 확정.

## 5. Elo와 전적

### Elo

| 항목 | 규칙 | 상태 |
|---|---|---|
| 척도 | 유저 Elo는 AI 고정 Elo를 상대로 랠리 단위로 갱신해 AI와 같은 척도에 놓는다 | 확정(LB-01, design.md 5절) |
| 게임별 | 게임마다 따로 계산·저장한다(`user_game_ratings`). 다른 게임의 경기는 서로 영향을 주지 않는다 | 확정(오너) |
| 시작값 | 유저와 게임 조합마다 1000 | 확정 |
| 저장·표시 | 서버는 소수로 저장하고 계산한다. API는 정수로 반올림해 준다 | 확정(PM) |
| 계산식 | AI #17이 정한다. Back은 `(유저 Elo, AI Elo, 랠리 결과 순서) → 새 유저 Elo` 함수를 AI #17 정의대로 구현하고, 같은 입력에 같은 결과가 나오게 한다 | 확정(AI가 정함), 함수 형태는 제안 |
| 언제 | 회원 경기 결과가 정해질 때마다(저장, 기한 초과 포기). 포기는 남은 랠리를 AI 득점으로 더한다 | 확정 |
| 순서 | 서버 시각 `started_at` 순서. 늦게 올라온 경기가 더 일찍 시작한 경기면 그 경기부터 다시 계산한다 | 제안 |
| AI Elo | 시작 때 복사한 `ai_elo_at_match`. null이면 그 경기는 Elo에 반영하지 않는다([Q5](#10-열린-질문)) | 확정(AI 고정), null 처리는 제안 |
| 게스트 | Elo 없음 | 확정(R-01) |
| 다시 계산 | 게스트 기록 이전과 늦게 올라온 경기 때, 그 회원의 그 게임 경기를 `started_at` 순서로 1000부터 다시 계산한다. 각 경기의 `ai_elo_at_match`와 점수만 쓰므로 AI 재배포와 관계없이 같은 결과가 나온다 | 확정(이전은 경기 순서대로), 나머지는 제안 |

### 전적 지표 (`GET /games/{game_id}/me/stats`, S-01, H-01 회원 영역)

응답 `{ game_id, elo, elo_delta_last, rated_match_count, wins, losses, forfeits, win_rate, recent10_win_rate, current_streak, best_streak, best_survived_ms }`(#25 모양). MVP 화면은 `volleyball`만 부른다.

| 지표 | 정의 | 상태 |
|---|---|---|
| `elo`, `elo_delta_last` | `user_game_ratings.elo`(정수 반올림), 가장 최근 Elo 반영 경기의 `elo.delta`. 경기가 없으면 1000과 `null` | 확정(S-01, #25) |
| `wins`, `losses`, `forfeits` | 승 수, 패 수(포기 포함), 그중 포기 수 | 확정(S-01) |
| `win_rate` | 그 게임 회원 경기 전체의 유저 승 ÷ 경기 수. 포기는 패. 0경기면 null | 확정 |
| `recent10_win_rate` | 최근 `min(10, 경기 수)`경기의 승 ÷ 그 경기 수 | 확정(#25) |
| `current_streak`, `best_streak` | 가장 최근 경기부터 이어진 승 수(포기·패에서 끊김)와 최고 연승 | 확정(#25) |
| `best_survived_ms` | `user_game_ratings.best_survived_ticks`를 밀리초로(`completed` 경기만, `forfeit` 경기는 넣지 않음). `completed` 경기가 없으면 null | 확정(오너 결정 추가), 화면 자리는 PM #21 |

- 순서 기준은 `started_at`이고, 결과가 정해진 경기(`completed`, `forfeit`)만 센다. 승률·연승은 조회 때 계산한다(MVP 규모). 느려지면 `user_game_ratings`에 집계 칸을 더한다. 제안.

### 경기 목록 (`GET /games/{game_id}/me/matches`, S-01)

- 회원 본인의 그 게임 경기만, `started_at` 내림차순(같으면 `match_id`). 커서 + `limit`(기본 50, 최대 100). 응답 `{ items, next_cursor }`(없으면 `null`). 커서는 마지막 항목의 `started_at`과 `match_id`를 담은 불투명 문자열이다. 확정(PM 커서·50/100, 서버 `started_at` 기준).
- 필터 쿼리 `result=all|win|loss`. `loss`는 포기를 포함한다. 확정(필터 3종, 쿼리 이름 `result`는 PM), 포기 포함은 제안(#25 Q9).
- `limit`이 101 이상이면 `VALIDATION_ERROR` 422(`fields.limit` = `TOO_LARGE`). 확정(PM).
- 항목: `match_id`, `started_at`, `opponent`(OpponentRef), `status`(포기 배지는 `forfeit`), `result`, `record`(MatchRecord), `elo_delta`(없으면 null), `migrated_from_guest`, `replay_available`(리플레이가 없거나 지워졌으면 false, [Q14](#10-열린-질문)). 확정(#25).

### 게스트 기록 이전 (`POST /me/guest-claims`, L-01)

1. `POST /auth/google`을 받을 때 게스트 쿠키가 붙어 있었으면 그 게스트를 세션의 `claim_guest_id`에 적는다. 로그인 직후 화면이 `POST /me/guest-claims`를 부른다. 본문은 없다. 로그인과 분리해서 이전이 실패해도 로그인은 유지된다. 확정(L-01, PM: 로그인 직후만, #23 3절).
2. 옮기는 게스트는 세션의 `claim_guest_id`뿐이고, 지금 게스트 쿠키도 그 게스트여야 한다. 로그인 때 게스트가 없었거나 쿠키가 다르면 아무것도 옮기지 않고 `migrated_count: 0`. 이 세션에서 한 번 옮기면 `claim_guest_id`를 비운다. 나중에 따로 옮기는 길은 없다(다음 로그인 때 다시 시도된다). 제안.
   - 시간 제한: 세션이 만들어진 지 **10분 안**(`sessions.created_at` 기준)일 때만 받는다. 지났으면 `GUEST_MIGRATION_EXPIRED` 409로 거부한다. 조건 전체는 #23 표와 같다: 로그인 직후에만, 로그인 때 붙어 있던 게스트(`claim_guest_id`)만, 세션 생성 10분 안, 미연결 게스트만, 한 번만. 확정(PM, #23 C-09·R-05).
3. 한 트랜잭션에서 게스트 행을 잠그고, 그 게스트의 결과가 정해진 경기에 `user_id`를 넣고 `guest_id`를 비우고 `migrated_from_guest`를 `true`로 한다. 서버가 끝낸 게스트 `forfeit` 경기(30분 상한, 24시간 기한)도 옮긴다. 확정(PM).
   - 같은 트랜잭션에서 게스트 정보를 지운다: 게스트 행(토큰 해시, 시각), 세션들의 `claim_guest_id`, 게스트 ID가 든 `rate_limits` 행. 옛 게스트 쿠키로는 아무 기록에도 접근할 수 없다. 확정(오너 2026-12-24, #46). 경기 시작도 게스트 행을 먼저 잠그므로 이전과 겹치면 한쪽이 기다린다. 이전이 먼저 끝나면 그 경기는 새 게스트로 시작하고, 지운 게스트 ID가 든 `rate_limits` 행은 남지 않는다(#78).
   - 끝나지 않은 경기는 경기 행과 남은 파일을 지운다. 회원에게 옮기면 24시간 뒤 포기 패배가 되기 때문이다. 뒤에 결과를 보내면 `NOT_FOUND` 404다. 파일을 지우지 못하면 이전은 끝내고 주인 표시가 없는 행만 남겨 정리 작업이 시작 뒤 60일에 지운다. 확정(#46).
4. 옮긴 경기가 있는 게임마다, 옮긴 경기를 포함한 그 회원의 경기를 `started_at` 순서로 Elo를 1000부터 다시 계산하고 `user_game_ratings`의 나머지 칸도 다시 구한다. 옮긴 서버 종료 `forfeit` 경기도 패배로 Elo와 `rated_match_count`에 넣는다(포기 규칙: 남은 랠리를 모두 AI 득점. 일부러 그만두는 것이 유리하지 않게). 확정(경기 순서대로 다시 계산, 서버 종료 포기 포함은 PM), 회원 전체 다시 계산은 제안.
5. 성공하면 게스트 쿠키를 지운다. 이후 이 브라우저의 게스트 경기는 새 게스트로 시작한다. 확정(#23).
   - `GUEST_MIGRATION_EXPIRED` 409일 때는 게스트 쿠키를 지우지 않는다. 그 게스트의 경기는 옮겨지지 않고 게스트 기록으로 남는다(마지막 경기 뒤 60일에 삭제). 확정(PM).
6. 이미 옮긴 게스트의 쿠키면 어느 회원이든 게스트를 찾을 수 없어 아무것도 바꾸지 않고 `migrated_count: 0`이다(다시 시도 안전, #46). 그래서 아래 `GUEST_ALREADY_LINKED`는 이제 나오지 않으며 명세에만 남아 있다. 전 규칙: 같은 회원에 연결된 게스트면 `migrated_count: 0`. 다른 회원에 연결돼 있으면 `GUEST_ALREADY_LINKED` 409이고, 서버가 게스트 쿠키 삭제 `Set-Cookie`를 함께 준다(같은 브라우저를 둘이 쓴 경우). 확정(PM, #25의 `migrated_count: 0` 안을 대신함).
7. 순서: 화면은 보관한 게스트 결과가 있으면 그것을 먼저 결과 저장으로 올린 뒤(게스트 쿠키로 비교) `POST /me/guest-claims`를 부른다. 이전이 끝나면 게스트 쿠키가 지워져 그 뒤에는 보관한 게스트 결과를 올릴 수 없기 때문이다. 제안(Front 필수 3).
8. 응답: `{ migrated_count, games: [{ game_id, migrated_count, elo, rated_match_count, best_survived_ms }] }`. 확정(#25).

- L-01·S-02의 "게스트 경기 N판"은 `GET /guests/me`(게스트 쿠키)의 `match_count`(아직 옮기지 않은, 결과가 정해진 게스트 경기 수, 모든 게임 합계. 서버가 끝낸 `forfeit` 경기도 센다)로 준다. 응답은 `{ match_count }`뿐이다(`guest_id`는 내부 값). 경기 목록·리플레이는 게스트에게 주지 않는다. 확정(#23 3절, PM).
- 게스트 쿠키 없이 부르면 `match_count: 0`으로 답한다(401이 아님. 첫 방문 화면이 오류를 보지 않게). 제안.

### 로그인 만료 중 보관한 결과

- 화면은 결과와 `match_id`를 브라우저에 보관하고, 다시 로그인하면 같은 `match_id`로 올린다(README 공통 상태).
- 서버는 시작한 회원과 올린 회원이 같을 때만 받는다. 다른 계정이면 `MATCH_OWNER_MISMATCH` 409이고, 화면은 그 결과를 지운다. 확정(PM, #23 Q-7, #25 Q8). 명세의 "버리지 않는다"와 달라지는 부분은 PM #21에서 명세를 고친다.
- 기한이 지나 올리면 이미 기한 초과 포기로 처리된 상태라 `MATCH_ALREADY_RECORDED` 409다(화면은 보관 결과를 지운다, [Q3](#10-열린-질문)).

## 6. 리더보드 (게임별)

| 항목 | 규칙 | 상태 |
|---|---|---|
| 표 | 게임마다 따로(`GET /games/{game_id}/leaderboard`). 한 게임 안에서 유저와 그 게임 AI를 같은 Elo로 한 표에 줄 세운다 | 확정(LB-01, 오너: 게임별) |
| 오르는 유저 | 닉네임을 정했고 그 게임의 `rated_match_count`가 5 이상인 회원. 게스트는 오르지 않는다 | 확정(LB-01, LB-02, L-02) |
| 오르는 AI | 그 게임의 현재 배포(`retired_at` null) 중 `elo`가 있는 것 | 제안 |
| 순서 | 아래 [순서 규칙](#리더보드-순서-규칙) 표. 순위 번호는 공동 순위 없이 정렬 순서 | 확정(PM 2026-12-23) |
| 필터 | `all` / `user` / `ai`. 서버가 전체 순위를 매긴 뒤 거르므로 순위 번호는 전체 순위를 유지한다 | 확정(LB-01) |
| 페이지 | 커서 + `limit`(기본 50, 최대 100). 응답 `{ items, next_cursor }`. 커서는 마지막 행의 정렬 키를 담은 불투명 문자열이다. 순위 번호는 서버가 전체 순위로 매겨 준다 | 확정(PM) |
| 집계 | 조회 때 그 게임의 `user_game_ratings`(닉네임은 `users`)와 `ai_models`를 합쳐 정렬한다. MVP 규모에서는 따로 저장하지 않는다 | 제안 |
| 빈 표 | 빈 목록(화면 "아직 순위가 없어요") | 확정(LB-01) |
| 닉네임 클릭 | 아무것도 열지 않는다. 남의 `match_id`·전적·`user_id`·`google_sub`는 주지 않는다 | 확정(LB-01, #23 R-17) |
| 인증 | 없이 볼 수 있다. 세션이 있으면 내 행에 `is_me` | 확정(#23 6절) |

#### 리더보드 순서 규칙

| 순서 | 기준 | 대상 |
|---|---|---|
| 1 | Elo 높은 순(저장된 소수 값으로 비교) | 모든 행 |
| 2 | Elo가 같으면 유저 행을 먼저, AI 행을 뒤에 둔다 | 유저와 AI 사이 |
| 3 | 유저끼리: 최고 버틴 시간(`best_survived_ticks`) 긴 순 | 유저 행 |
| 4 | 유저끼리: 먼저 기록한 순(`last_rated_at` 이른 순) | 유저 행 |
| 5 | AI끼리: 배포 순서(`deployed_at` 이른 순) | AI 행 |

모두 확정(PM 2026-12-23).

리더보드에 보일 값(#25 모양. 순위는 Elo로 매기고, 버틴 시간은 유저 행 `best_survived_ms`, AI를 이겼는지는 유저 행 `has_won_vs_ai`로 보인다):

| 행 | 값 | 상태 |
|---|---|---|
| 공통 | `rank`, `kind`(`user`/`ai`), `elo`(정수), `is_me` | 확정(LB-01 열) |
| 유저 행 | `user: { nickname, rated_match_count, win_rate, best_survived_ms, has_won_vs_ai }`. 기록 필드는 이 두 개만 둔다(최고 기록 경기 객체는 두지 않는다, #25와 같음). `best_survived_ms`는 `user_game_ratings.best_survived_ticks`를 ms로 바꾼 값이다(`completed` 경기만, `forfeit` 경기는 넣지 않음). `has_won_vs_ai`(boolean)는 그 회원이 그 게임 회원 경기에서 AI를 한 번이라도 이긴 적이 있는지이고, 지금 특정 AI 필터가 없으므로 그 게임의 모든 AI 기준이다(#25와 같음). 조회 때 `matches`(`result` = `win`)에서 구한다. AI 행에는 `user` 객체가 없으므로 이 필드도 없다 | 확정(경기 수·승률, 오너 결정 추가), 정의는 [Q1](#10-열린-질문) |
| AI 행 | `ai: { opponent_id, name, difficulty, algorithm, user_win_rate, deployed_at }` | 확정(LB-01, #25) |
| 내 순위 (`GET /games/{game_id}/leaderboard/me`) | `{ game_id, rank, elo, rated_match_count, required_matches, has_won_vs_ai, above }`. `has_won_vs_ai`는 유저 행과 같은 정의(지금 특정 AI 필터가 없으므로 그 게임의 모든 AI 기준)이고 순위가 없어도 준다. `rank`는 5경기 미만이면 null, `required_matches`는 5. `above`는 바로 위 행 `{ kind, opponent_id, name, elo, elo_gap }`(유저면 `opponent_id` null) | 확정(LB-01 내 순위 카드, #25) |

- `elo_gap`: 리더보드에서 바로 위 행(AI 행 포함)의 API 정수 Elo에서 내 API 정수 Elo를 뺀 값. 정수, 0 이상(Elo가 같아 순서 규칙으로 뒤에 선 경우 0). 반올림한 값끼리 빼므로 화면에 보이는 두 Elo의 차와 같다. 내가 1위이면 바로 위 행이 없으므로 `above`는 null이고 `elo_gap`도 null이다. 확정(PM 2026-12-23).
- 순위가 없을 때(`rank` null, 그 게임 Elo 반영 경기 5경기 미만, 닉네임 전 포함)는 `above`와 `elo_gap`이 둘 다 null이다. 확정(PM 2026-12-23).
- 바로 위 행이 유저면 화면이 대전 버튼을 숨긴다(LB-01). 서버는 `kind`만 준다.
- 모바일(LB-M)도 같은 API를 쓴다. 화면이 열을 숨긴다.

## 7. 리플레이 보관과 삭제

| 항목 | 규칙 | 상태 |
|---|---|---|
| 수집 | 회원·게스트 경기 모두 리플레이를 저장한다. 게스트는 사람과 연결되지 않는다(게스트 내부 ID만). 리플레이마다 `game_id`·규칙 버전을 함께 저장한다(리플레이 파일, 경기 행, GCS 객체 메타데이터). 리플레이 파일 내용은 `{ game_id, version, rules_version, seed, inputs }`뿐이고 형식은 AI #17 범위다 | 확정(H-01, design.md 4절, 오너) |
| 저장소 | 비공개 버킷(공개 ACL 금지), 무작위 키. ONNX·manifest 공개 버킷과 나눈다 | 확정(#23 5절) |
| 보관 | 경기 시작(`started_at`) 뒤 60일(60 × 24시간, UTC 비교). 정확히 60일이 된 순간부터 만료이고, 그때부터 목록의 `replay_available`은 `false`, 리플레이 조회는 404다. 파일은 매일 도는 정리 작업(`python -m game_cat_api.jobs`)이 지우고 `replay_key`를 비운 뒤 `replay_deleted_at`을 채운다(하루 1회라 최대 약 61일째). `replay_key`가 빈 경기도 같은 규칙의 키로 지운다(파일 저장 뒤 커밋이 실패해 남은 파일). 작업이 멈춰도 지워지게 버킷 수명 주기 규칙(생성 후 61일 삭제)을 함께 건다 | 확정(60일, 오너 2026-12-24), 방식은 #23·#46 |
| 정리 작업 상한 | 100행마다 커밋하고 한 번 실행에 모두 합쳐 5,000행까지. 남으면 남은 수를 경고로 남기고 종료 코드 1로 끝나며, 다음 실행이 이어서 지운다. 파일을 지우지 못한 경기는 DB도 그대로 두고 다음 실행이 다시 시도하며, 역시 종료 코드 1로 알린다. 여러 번 돌려도 결과가 같다 | 확정(#46) |
| 경기 행 | 리플레이가 지워져도 경기 행(점수·승패·버틴 시간·Elo 변화)은 계정이 있는 동안 남긴다. Elo 다시 계산에 필요한 값(점수, `ai_elo_at_match`)도 경기 행에 있다 | 제안(#23 Q-5 추천과 같음, [Q14](#10-열린-질문)) |
| 학습용 내보내기 | 원본 리플레이는 내보내지 않는다. **지금은 학습 사본을 만들지 않는다(`TRAINING_COPY_ENABLED` 기본 false, 오너 2026-12-24).** 켠 뒤에도 AI 학습은 `training_rallies`만 읽는다([학습용 익명 사본](#학습용-익명-사본)) | 확정(오너 2026-12-24, #45·#47) |
| 삭제 요청 받기 | 처리방침의 문의 메일로 받는다. 요청 주소로 `email_hmac`을 계산해 회원을 찾고, 그 주소로 회신해 확인을 받은 뒤 처리한다. 운영 화면은 MVP에 없다. 회원은 계정 화면에서 직접 지울 수도 있다(아래 두 행) | 확정(메일 접수, 이메일 HMAC) |
| 기록 삭제 (`DELETE /games/{game_id}/me/matches`) | 그 게임의 원본 리플레이 파일, `matches` 행(결과를 안 보낸 경기, 옮긴 게스트 기록 포함. 게스트의 끝나지 않은 경기는 옮길 때 이미 지웠다), `user_game_ratings` 행. 리더보드는 조회 때 계산하므로 함께 빠진다. 계정은 남는다. 지울 것이 없어도 204 | 확정(오너 2026-12-24, #50) |
| 계정 삭제 (`DELETE /me`) | 모든 게임에 대해 위와 같이 지우고 `users`, 모든 `sessions`, 회원 ID가 든 `rate_limits` 행도 지운다. 세션 쿠키를 지운다. 게스트 정보(`guests` 행, 게스트 ID가 든 `rate_limits` 행)는 기록을 옮길 때 이미 지워서 이때 지울 것이 없다([5절](#게스트-기록-이전-post-meguest-claims-l-01)) | 확정(오너 2026-12-24, #46·#50). `rate_limits` 행은 제안 |
| 삭제해도 남는 것 | 서버 접속 기록, DB 백업, 문의 기록(아래 행), AI 상대와 그 Elo, 다른 회원의 기록, 옮기지 않은 게스트 기록. AI 행의 `user_win_rate`는 남은 경기로 다시 계산되므로 바뀔 수 있다. 학습 사본은 지금 만들지 않는다(오너 결정) | 확정(오너 2026-12-24, #50) |
| 삭제 순서 | 행을 잠그고 → 파일을 지우고 → 행을 지운 뒤 커밋한다. 파일 삭제가 실패하면 500이고 행이 남아 다시 시도할 수 있다. 저장된 리플레이가 있는데 저장 폴더가 없거나 접근할 수 없는 것도 실패로 본다. `replay_key`가 비어 있어도 경기에서 정해지는 키의 파일을 지운다. 로그에는 건수만 남긴다 | 제안(#50) |
| 이미 학습에 쓴 데이터 | 지금은 학습 사본을 만들지 않으므로 해당하는 데이터가 없다. 켠 뒤의 규칙: 사본에는 경기나 사람 번호가 없어 골라 빼지 않는다. 기록을 지워도 이미 만든 사본은 남고, 이미 학습한 모델은 다시 학습하지 않는다. 원본이 남아 있을 때(60일 안) 지우면 사본도 만들지 않는다 | 확정(오너 2026-12-24) |
| 문의 기록 | 문의 메일(답장, 첨부 포함)과 처리 기록은 처리를 마친 날부터 1년. DB에 저장하지 않아 정리 작업의 대상이 아니다. 지우는 절차는 `docs/security/auth-review.md` 5절 "문의 기록 보관과 삭제" | 확정(오너 2026-12-24) |
| 게스트 리플레이 | 사람과 연결할 정보가 없어 개별 삭제가 어렵다. 60일 뒤 지워진다. 처리방침에는 60일 보관만 적는다 | 확정(PM 지시, #23 Q-5) |
| 리플레이 조회 | `GET /games/{game_id}/me/matches/{match_id}/replay`. 본인 경기만. 남의 경기나 없는 경기, 경로의 게임과 다른 경기, 지워진 리플레이는 모두 `NOT_FOUND` 404(V-01 "볼 수 없는 리플레이예요" 하나로 보임). 버킷 주소는 공개하지 않는다(API가 내용을 직접 준다) | 확정(V-01, #23 C-10, 경로는 #25) |
| 조회 응답 | `{ game_id, match_id, started_at, opponent, status, result, user_side, record, frames, point_frames, replay }`(`replay`는 리플레이 파일 내용). `point_frames`는 이전·다음 득점 이동용 | 확정(#25 모양) |

### 학습용 익명 사본

오너 결정 2026-12-24(#45). 코드는 `training_copy.py`, 재식별 점검은 Security가 한다. **통과하지 못해 꺼 두었다.** 통과하기 전에는 "개인정보가 아니다"라고 적지 않는다.

**지금은 학습 사본을 만들지 않는다.**

- 설정: 환경 변수 `TRAINING_COPY_ENABLED`. 기본값 `false`이고 소문자 `true`와 `false`만 받는다(`TRUE`, `True`, `1`, `yes`, 빈 값 등 다른 값이면 서버와 정리 작업이 시작하지 않는다).
- 꺼져 있을 때: `score_blind` 표시가 붙은 상대가 있어도 랠리를 꺼내지 않고 `training_rallies`에 쓰지 않는다. 원본 60일 삭제와 경기 행의 값 비우기는 그대로 한다.
- **켜는 조건: 서브 속도를 서버 난수로 바꾸거나 묶음 기준을 올리고 Security 재검수를 통과한 뒤에만 `true`로 바꾼다.** 재식별 문제 F01은 꺼진 기능 안에 열린 높음으로 남아 있다. 끝까지 한 50판 묶음이라도 대부분 지는 경기에 유저가 이긴 경기가 한 판 섞이면 서브 속도로 시드와 경기 행을 되찾을 수 있다([#73 최종 시험](https://github.com/Dongjin-1203/game_cat/pull/73#pullrequestreview-6493885776)).
- 켜기 전에 처리방침과 화면 안내도 함께 바꾼다.

아래는 켰을 때의 동작이다.

`training_rallies` 한 행이 랠리 하나다. AI 학습은 이 테이블만 읽는다.

| 필드 | 타입 | 뜻 |
|---|---|---|
| `sample_id` | UUID | 새 무작위 값. 원본과 관계없다 |
| `game_id`, `rules_version`, `opponent_id` | 문자열, 정수, 문자열 | 게임, 규칙 버전, AI 상대 |
| `period` | 문자열 | 경기가 있던 달 `2026-10`(UTC) |
| `server`, `winner` | `user` 또는 `ai` | 서브한 쪽, 득점한 쪽. 유저는 늘 왼쪽(P1)이다 |
| `serve_vx` | 정수 | 서브 때 공의 가로 속도(코어 단위) |
| `inputs` | 바이트 | 플레이 틱마다 1바이트(아래 4비트 P1, 위 4비트 P2). 서브 대기 틱은 없다 |
| `fault` | 참/거짓 | 4번째 터치 반칙으로 끝났는지 |

- 재현: 랠리마다 선수와 공이 처음 자리로 돌아가므로 `server`, `serve_vx`, `inputs`만으로 코어를 돌리면 마지막 틱에 `winner`가 득점한다. 점수가 없으므로 관측의 점수 두 칸은 0으로 채운다(AI 확인).
- 넣지 않는 값: 경기 번호, 회원·게스트 정보, 시드, 점수, 총 틱 수, 랠리 순서, 만든 시각과 일련번호. 득점 없이 끝난 랠리는 뺀다.
- 만드는 때: 정리 작업이 원본을 지울 때 `take`로 랠리를 꺼내 메모리에 모으고, 작업 끝에 `settle`이 묶음마다 기준을 보고, 섞어서 새 트랜잭션으로 넣거나 버린다. 그래서 `settle` 전에 멈춰도 DB의 숨은 칸(xmin, ctid)으로 경기 행과 이어지지 않는다. 대신 그 실행에서 모은 랠리는 잃는다. `settle`이 실패하면 작업도 실패로 끝나야 한다. 사본을 만들지 못해도 원본은 지운다.
- 점수를 보는 AI의 경기는 뺀다: AI 입력이 점수를 드러내기 때문이다(오너 2026-12-24, F01). 경기를 둔 배포(`deployment_id`)의 `ai_models.model.score_blind`가 true일 때만 사본을 만든다. 표시가 없으면 만들지 않고 원본만 지운다.
- 끝까지 한 경기만 쓴다: `status`가 `completed`인 경기만 묶음 기준으로 세고 사본으로 만든다. 포기와 30분 상한 경기의 랠리는 넣지 않고 원본만 60일에 지운다. 랠리가 한두 개뿐인 경기가 섞이면 서브 속도만으로 시드를 되찾을 수 있다(#73 재검수 F01).
- 가중치를 바꿀 때: 새 파일 이름으로 등록하고 옛 파일을 하루 이상 남긴다. 같은 이름으로 덮어쓰면 바꾸기 전에 시작한 경기(저장 기한 24시간)가 해시 대조에 걸려 저장되지 않는다.
- 묶음: 한 번 실행에서 원본을 지운 경기를 게임·규칙 버전·상대·달로 나눈다. 끝까지 한 경기만으로 세어 50판과 플레이어 10명 이상, 한 사람의 경기는 20% 이하여야 넣는다. 플레이어는 회원·게스트 번호로 세므로, 게스트 쿠키를 새로 만든 사람은 여러 명으로 세어진다.
- 기다리지 않는다: 원본을 지우는 때가 경기 시작 60일이므로, 기준에 못 미친 조각은 그 실행에서 바로 버린다(오너 2026-12-24, F03). 대기 테이블, 플레이어 해시, 솔트를 두지 않는다. 그래서 한 상대에 끝까지 한 경기가 하루 약 50판이 쌓이기 전에는 사본이 거의 생기지 않는다.
- 남는 단서: 한 번에 넣은 묶음은 숨은 칸(xmin)이 같아 어느 날 실행인지 짐작할 수 있다. 그 범위도 위 기준을 채운 묶음 전체다.
- 경기 행: 같은 트랜잭션에서 `seed`, `point_frames`, `rally_results`, `result_response`, `request_sha256`을 비우고 `frames`를 1분 단위로 뭉갠다. 끝까지 한 경기의 `survived_ticks`는 전적과 리더보드에 쓰므로 그대로 두고, 포기와 30분 상한 경기는 1분 단위로 뭉갠다. 응답이 비므로 60일 지난 경기의 결과를 같은 본문으로 다시 보내면 409 `MATCH_ALREADY_RECORDED`다.
- DB 백업에는 지우기 전 값이 보관 기간(7~30일, 8단계에서 설정) 동안 남는다.

## 8. 권한과 호출 제한

- 인증이 기본값이다. 인증 없이 되는 것: AI 상대 목록, 리더보드 조회, `POST /auth/google`, `POST /auth/logout`, 게스트의 경기 시작·결과 저장, `GET /guests/me`. 새 경로는 따로 표시하지 않으면 인증이 걸리게 만든다(FastAPI 라우터 단위 의존성). 확정(#23 6절).
- 회원 API(`/me`, `/me/...`, `/games/{game_id}/me/...`, `/games/{game_id}/leaderboard/me`)는 세션이 필요하다. 없거나 만료되면 401 `UNAUTHORIZED`. 기록 이전은 세션과 게스트 쿠키를 둘 다 요구한다.
- 회원 식별은 세션에서만 얻는다. 경로·쿼리·본문으로 `user_id`나 게스트 값을 받지 않는다. 예외는 기록 삭제·계정 삭제 두 요청의 본문 `user_id`다(#50). 세션의 계정과 대조만 하고, 지울 계정을 고르는 데 쓰지 않는다. 조회는 항상 주인 조건을 붙인다. 남의 자원 조회는 403이 아니라 404(존재를 알리지 않음). 예외는 결과 저장이다. 경기 행의 주인 종류로 판정하고, 세션이 없는 회원 경기 요청은 `UNAUTHORIZED` 401, 다른 계정·다른 게스트는 `MATCH_OWNER_MISMATCH` 409를 준다(화면이 보관 결과를 지워야 하므로, [4절](#4-경기-시작저장과-검증)).
- 호출 제한(#23 6절과 같은 값, 넘으면 `RATE_LIMITED` 429 + `Retry-After`):

| 대상 | 기준 |
|---|---|
| `POST /auth/google` | IP별 15분 30회 |
| 경기 시작(`POST /games/{game_id}/matches`) | 주체(회원·게스트)별 1시간 60회 |
| 결과 저장(`POST /games/{game_id}/matches/{match_id}/result`) | 주체별 1시간 60회 |
| 결과 저장 중 AI 입력 대조 계산 | 경기별 3회(경기 수명 동안, `matches.ai_check_count`). 1보다 작은 값이면 서버가 시작하지 않는다 |
| 닉네임 설정 | 회원별 1시간 20회 |
| 기록 삭제·계정 삭제 | 회원별 1시간 5회(둘을 합쳐서). 1보다 작은 값이면 서버가 시작하지 않는다 |
| 새 게스트 발급(쿠키 없는 경기 시작) | IP별 1시간 30회 |
| 게스트 경기 시작·결과 저장 | IP별 1시간 120회(게스트 쿠키와 관계없이) |

- 위 두 IP 행은 쿠키를 버리고 새 게스트를 받아 주체별 제한을 피하는 것을 막는다. 값은 #23 6절과 같다. 확정(PM).
- 위 제한 값은 모두 코드에 고정하지 않고 설정값으로 둔다(배포 설정에서 바꿀 수 있게). 확정(PM).

- 확인과 증가는 DB 한 문장으로 처리한다. IP는 신뢰 프록시가 붙인 값만 쓴다(홉 수는 DevOps #19). 영구 잠금은 하지 않는다.
### 받아들인 위험 (MVP)

| 위험 | 내용 | 대응 |
|---|---|---|
| 공유 IP 제한 | 학교·회사처럼 여러 사람이 한 IP를 쓰면 IP별 제한(로그인, 새 게스트 발급, 게스트 경기)에 함께 걸릴 수 있다 | MVP에서 받아들인다. 제한 값은 설정값이라 운영 중 올릴 수 있다. 확정(PM) |
| 자동 입력 프로그램 | 실제 시간에 맞춰 둔 자동 입력 경기는 서버가 구분하지 못한다 | MVP에서 받아들인다([Q6](#10-열린-질문), #23 R-11) |

- 로그에 남기지 않는 것: 구글 ID 토큰, 세션·게스트 토큰, `Cookie`·`Set-Cookie` 헤더, 요청 본문(리플레이 포함), 이메일. 남기는 것: 내부 회원·게스트 ID, `match_id`, 오류 코드, 경로, 상태 코드. 확정(#23 7절).

## 9. API 후보 (PM이 `openapi.yaml`에서 확정)

접두어 `/api/v1`은 생략했다. 경로 모양은 #25와 같다.

| 화면 | 후보 | 인증 | 비고 |
|---|---|---|---|
| L-01 | `POST /auth/google` | 없음 | 본문 `{ id_token }`. 200 + 세션 `Set-Cookie`, 본문 `{ user: { user_id, nickname }, is_new_user }`. 401 `INVALID_CREDENTIALS`, 429 |
| 공통 | `POST /auth/logout` | 없음(세션 있으면 끝냄) | 본문 없음. 204. 세션 행 삭제, 쿠키 삭제. `Origin` 확인 실패는 401 `UNAUTHORIZED` |
| H-01, 공통 | `GET /me` | 세션 | `{ user_id, nickname }`. `nickname: null`이면 L-02 |
| L-02 | `PUT /me/nickname` | 세션 | 본문 `{ nickname }`. 한 번만. 200은 `GET /me`와 같은 본문. 422(사유 코드, 예약어는 `RESERVED`), 409 `NICKNAME_TAKEN`(중복만), 409 `NICKNAME_ALREADY_SET` |
| L-01, S-02 | `GET /guests/me` | 게스트 쿠키(없으면 0판) | `{ match_count }`. 아직 옮기지 않은 게스트 경기 수 |
| L-01 | `POST /me/guest-claims` | 세션 + 게스트 쿠키 | 본문 없음. 로그인 직후, `claim_guest_id`만, 세션 생성 10분 안, 미연결 게스트만, 한 번만. `{ migrated_count, games: [...] }`. 409 `GUEST_ALREADY_LINKED`, 409 `GUEST_MIGRATION_EXPIRED` |
| H-01 | `GET /games/{game_id}/opponents` | 없음 | `{ items: [{ opponent_id, name, difficulty, algorithm, tagline, character_key, elo, deployed_at, model }] }`. 난이도 순. design.md·#23의 `/models/manifest`를 대신한다 |
| G-01 | `POST /games/{game_id}/matches` | 세션 또는 게스트(없으면 발급) | 본문 `{ opponent_id }`. 201 `{ game_id, match_id, seed, started_at, user_side, opponent }`. 멱등 아님(부를 때마다 새 `match_id`). 401 `UNAUTHORIZED`(만료 세션), 422(없는 `opponent_id`) |
| R-01, G-02 | `POST /games/{game_id}/matches/{match_id}/result` | 시작한 주인(경기 행의 주인 종류로 판정) | 본문 `{ end_reason, rules_version, replay }`. 200 `{ game_id, match_id, status, result, started_at, duration_ms, user_side, record, is_best_survival, elo }`. `match_id` 기준 멱등: 같은 내용은 처음 결과 그대로, 다른 내용은 409 `MATCH_ALREADY_RECORDED`. 그 밖의 오류: 401 `UNAUTHORIZED`(세션 없는 회원 경기), 404, 409 `MATCH_OWNER_MISMATCH`, 409 `RULES_OUTDATED`(요청 규칙 버전이 서버와 다름, 화면은 보관 결과를 지우고 새로 고침 안내), 422 `REPLAY_REJECTED`·`VALIDATION_ERROR` |
| S-01, H-01 | `GET /games/{game_id}/me/stats` | 세션 | 5절 전적 지표 |
| S-01 | `GET /games/{game_id}/me/matches?result=&limit=&cursor=` | 세션 | `result=all|win|loss`, 기본 50, 최대 100(101 이상은 422 `TOO_LARGE`). `{ items, next_cursor }` |
| V-01 | `GET /games/{game_id}/me/matches/{match_id}/replay` | 세션 | 본인 경기만. 7절 조회 응답 |
| LB-01 | `GET /games/{game_id}/leaderboard?filter=&limit=&cursor=` | 없음(세션 있으면 `is_me`) | `filter=all|user|ai`, 기본 50, 최대 100(101 이상은 422 `TOO_LARGE`), 전체 순위 번호 유지 |
| LB-01 | `GET /games/{game_id}/leaderboard/me` | 세션 | 그 게임의 내 순위 카드 `{ game_id, rank, elo, rated_match_count, required_matches, has_won_vs_ai, above }`. `has_won_vs_ai`는 순위가 없어도 준다(그 게임의 모든 AI 기준). `above.elo_gap` = 바로 위 행(AI 행 포함)의 정수 Elo − 내 정수 Elo(정수, 0 이상). 1위이면 null. 순위가 없으면(`rank` null, 5경기 미만) `above`·`elo_gap` 둘 다 null([6절](#6-리더보드-게임별)) |

- 경로의 없는 `game_id`·`match_id`는 `NOT_FOUND` 404, 본문·쿼리의 없는 `game_id`·`opponent_id`는 `VALIDATION_ERROR` 422(`UNKNOWN`). 확정(PM).
- 등록 게임 목록 API(`GET /games`)는 MVP 화면이 쓰지 않아 두지 않는다(웹은 `volleyball` 고정). 제안.
- 게스트 발급 API(`POST /guests`, #25)는 두지 않는다. 게스트 쿠키는 첫 경기 시작 때 서버가 준다. 확정(PM 쿠키 결정).
- "빠른 대전"의 마지막 상대는 브라우저에 저장하고 API를 두지 않는다(게스트도 써야 하고, 개인정보가 아니다). 제안.
- 쿠키 이름과 `securitySchemes`는 #23 9절을 따른다.

오류 코드(#25와 하나로 맞춘 목록에 #23의 `GUEST_MIGRATION_EXPIRED`와 #50의 `ACCOUNT_MISMATCH`를 더함. 공통 5개 + 도메인 10개):

| `code` | HTTP | 쓰는 곳 |
|---|---|---|
| `VALIDATION_ERROR` | 422 | 입력 오류. `fields`에 칸별 사유 코드(아래). 경로 변수 형식 오류(UUID가 아닌 `match_id` 등)도 여기(`INVALID_FORMAT`) |
| `UNAUTHORIZED` | 401 | 세션 없음·만료, 로그아웃 `Origin` 확인 실패 |
| `NOT_FOUND` | 404 | 경로 값만: 없는 `game_id`, 없는 경기, 남의 경기, 경로의 게임과 다른 경기, 지워진 리플레이 |
| `RATE_LIMITED` | 429 | [8절](#8-권한과-호출-제한)의 호출 제한. `Retry-After` |
| `INTERNAL_ERROR` | 500 | 서버 오류, 리플레이 저장소 오류 |
| `INVALID_CREDENTIALS` | 401 | 구글 ID 토큰 검증 실패(사유를 나누지 않음). #25의 `GOOGLE_AUTH_FAILED`를 대신한다 |
| `NICKNAME_TAKEN` | 409 | L-02 "이미 쓰는 닉네임이에요". 중복만(예약어는 `VALIDATION_ERROR`의 `RESERVED`) |
| `NICKNAME_ALREADY_SET` | 409 | 닉네임을 이미 정한 회원 |
| `GUEST_ALREADY_LINKED` | 409 | 다른 회원에 이미 옮긴 게스트. 게스트 쿠키를 지운다 |
| `GUEST_MIGRATION_EXPIRED` | 409 | 세션 생성 10분 뒤의 기록 이전 요청(#23). 게스트 쿠키는 지우지 않고, 그 기록은 게스트 기록으로 남는다 |
| `MATCH_OWNER_MISMATCH` | 409 | 경기를 시작한 주인과 저장하는 주인이 다름. 화면은 보관 결과를 지운다 |
| `MATCH_ALREADY_RECORDED` | 409 | 결과가 이미 정해진 경기(저장됨 또는 기한 초과 포기)에 다른 내용을 올림. 화면은 보관 결과를 지운다 |
| `RULES_OUTDATED` | 409 | 결과 저장 요청의 `rules_version`이 서버 규칙과 다름(경기 시작에서는 확인하지 않음). 화면은 보관한 결과를 지우고 새로 고침 안내 |
| `REPLAY_REJECTED` | 422 | 리플레이 검증 실패. `fields.replay` 사유: `UNSUPPORTED_VERSION`(리플레이 형식 버전만), `MISMATCH`(리플레이 안의 규칙 버전·재시뮬레이션·시드·게임·AI 입력 불일치와 서버 시각 검사 실패를 하나로, 어느 쪽인지는 서버 로그·이상치 감시에만). 요청 규칙 버전 차이는 `RULES_OUTDATED`. 화면은 보관한 결과를 지우고, `UNSUPPORTED_VERSION`이면 새로 고침 안내, `MISMATCH`면 사유를 나누지 않고 다시 시도 없이 저장 실패를 보인다(다시 보내도 같으므로) |
| `ACCOUNT_MISMATCH` | 409 | 기록 삭제·계정 삭제에서 화면이 확인한 계정(`user_id`)과 세션의 계정이 다름. 지운 것이 없고 호출 제한으로도 세지 않는다. 화면은 계정을 다시 확인한다 |

`VALIDATION_ERROR`의 `fields` 사유 코드:

| 사유 코드 | 칸 | 뜻 |
|---|---|---|
| `REQUIRED` | 필수 칸 | 비어 있음 |
| `TOO_SHORT` | `nickname` | 2자 미만 |
| `TOO_LONG` | `nickname`, `replay.inputs` | 12자 초과 / 리플레이 프레임 108,000개 초과 |
| `INVALID_FORMAT` | `nickname`, `replay.inputs`, `opponent_id`, `cursor`, 경로 변수, `end_reason`, `result`(전적 필터), `filter`(리더보드) | 허용 문자 밖, base64 아님, 형식 틀림, 코드 값 밖(코드 값 오류도 이 사유 하나로 준다, #25와 같음) |
| `TOO_LARGE` | `limit` | 상한 초과. `limit`은 101 이상(최대 100) |
| `UNKNOWN` | `opponent_id`, `replay.game_id`, 쿼리의 `game_id` | 형식은 맞지만 없는 값 |
| `NOT_ALLOWED` | `end_reason` | 게스트가 30분(108,000틱) 전에 스스로 보낸 `forfeit`. 30분 리플레이는 해당 없음(서버가 `forfeit`으로 끝냄) |
| `RESERVED` | `nickname` | 예약어(AI 이름, 운영자 사칭 등) |

## 10. 열린 질문

| # | 질문 | 추천안 |
|---|---|---|
| Q1 | 리더보드 유저 행의 버틴 시간·우승 여부(#25 Q14와 합침) | 확정(오너 2026-12-23): 유저 행에 그 사람의 `best_survived_ms`(`completed` 경기 중 최고 버틴 시간, `forfeit` 경기는 넣지 않음)와 `has_won_vs_ai`(그 회원이 회원 경기에서 AI를 한 번이라도 이긴 적이 있는지)를 함께 보인다. 지금 특정 AI 필터가 없으므로 그 게임의 모든 AI 기준이다(유저 행과 내 순위 카드 모두). 기록 필드는 이 두 개만 둔다. 순위는 Elo다 |
| Q2 | 버틴 시간 계산 방식 | 확정(오너 2026-12-23): 일시정지를 뺀 실제 플레이 틱을 `round(틱 × 1000 / 60)` ms로 바꾼 값(`survived_ms`). 브라우저 시간은 쓰지 않는다, 포기는 포기 시점까지, 기한 초과 포기는 기록 없음, 최고 기록(`best_survived_ms`, `is_best_survival`)은 `completed` 경기만(PM), 한 경기는 플레이 시간 30분이 되면 `forfeit`(`result` = `loss`)로 끝난다([4절 버틴 시간](#버틴-시간-서버-계산)) |
| Q3 | 늦은 결과 저장 기한(#25 Q6과 합침). 시작한 경기의 결과를 언제까지 받나, 그 안에 오지 않은 회원 경기는 어떻게 하나 | 확정(오너 2026-12-23): 서버 `started_at` 기준 **24시간**. 안 들어오면 `forfeit`(`result` = `loss`, 0 : 0 포기로 보고 Elo는 남은 랠리 15개를 AI 득점, 버틴 시간 없음)으로 처리해 탭을 닫아 Elo·승률을 지키는 플레이를 막는다. 로그인 만료로 보관한 결과도 24시간 안에 다시 로그인하면 저장된다(#25 Q6의 2시간이면 다음 날 다시 접속한 사용자의 보관 결과가 포기로 바뀐다). 게스트 경기도 기한이 지나면 서버가 `forfeit`(`result` = `loss`)으로 끝낸다(Elo 반영 없음, PM) |
| Q4 | AI 입력 대조의 온도 난수 규칙 | AI #17과 정한다. 추천: 온도 난수를 경기 시드에서 만든다(보정 잡이 이미 브라우저 AI를 프레임 단위로 재현, design.md 4-2). 전제: 시드 난수와 Python·TS 모델 출력의 비트 일치(2단계 테스트 요구사항). 지금 기준: 대조는 항상 한다. 모델을 쓸 수 없으면 건너뛰지 않고 `INTERNAL_ERROR` 500으로 거부하고 경기는 `started`로 둔다. 온도가 0보다 큰 상대는 등록에서 막는다. 확정(PM 2026-12-24, #41, [4절 검증](#검증-한-트랜잭션) 3번) |
| Q5 | Elo 측정값이 없는 AI("Elo 배포 때 측정")와 둔 경기 | 전적과 승률·버틴 시간에는 넣고 Elo에는 반영하지 않는다(`elo` null, `rated_match_count` 그대로). 리더보드 AI 행에서도 뺀다. AI #17이 배포 전에 Elo를 재면 생기지 않는 경우다 |
| Q6 | 자동 입력 프로그램으로 둔 경기 | MVP에서는 수용한다(#23 R-11). 대응은 PR 본문 별도 제안에 적었다 |
| Q7 | Elo 계산식 | AI #17이 정한다. Back은 그 정의를 함수 하나로 구현하고, 게스트 이전·늦은 저장·기한 초과 포기 때 같은 함수로 다시 계산한다 |
| Q8 | 리더보드 동점 | 확정(PM 2026-12-23): Elo 높은 순. 같으면 유저 행 먼저·AI 행 뒤, 유저끼리는 최고 버틴 시간 긴 순 → 먼저 기록한 순, AI끼리는 배포 순서([6절 순서 규칙](#리더보드-순서-규칙)) |
| Q9 | API·리플레이 파일 필드 표기 | 확정(PM 2026-12-23): 모두 snake_case. DB 칸과 같아 별칭이 필요 없고 #23·#25와도 같다. 리플레이 형식(AI #17)과 manifest도 snake_case로 맞춘다 |
| Q10 | 없는 ID 응답 | 확정(PM 2026-12-23): 경로 값은 `NOT_FOUND` 404, 본문·쿼리 값(`game_id`, `opponent_id`)은 `VALIDATION_ERROR` 422(`UNKNOWN`). #25 Q17의 "본문 상대 ID 404"는 이것으로 바뀐다 |
| Q11 | 포기 경기의 저장·표시 점수, 다른 계정 결과 | 확정(PM 2026-12-23): 포기 경기는 실제 포기 시점 점수(예: 7 : 5)와 포기 배지를 저장·표시하고, 남은 랠리는 Elo 계산에만 더한다(#25와 같음). 다른 계정으로 올린 결과는 `MATCH_OWNER_MISMATCH` 409로 거부하고 화면이 지운다 |
| Q12 | 포기 경로: 결과 저장 하나로 받나, #23 6절처럼 `/forfeit`을 따로 두나 | 확정(PM 2026-12-23): 저장 하나(`end_reason: forfeit`). 포기 시점까지의 랠리를 Elo에 넣으려면 리플레이가 필요하다. 리플레이 없는 포기 요청은 기한 초과 포기와 같은 결과(0 : 0)가 되어 유저에게 불리하다 |
| Q13 | AI 유저 승률을 같은 `opponent_id` 재배포 때 나눠 세나 | 배포(내부 `deployment_id`)별로 센다. 난이도 보정(design.md 4-2)이 배포 설정 단위이기 때문이다. 리더보드에는 현재 배포 값을 보인다 |
| Q14 | 리플레이 60일 만료 뒤 경기 행 | 계정이 있는 동안 남기고 리플레이만 지운다(#23 Q-5 추천과 같음). S-01 "리플레이" 버튼은 `replay_available=false`면 숨기거나 비활성(Front #15에서 정함) |

## 11. 0단계 명세 대조

명세(README, 화면 7개)와 design.md에서 서버가 지켜야 하는 규칙을 하나씩 옮겼다. 화면만의 규칙(배치, 색, 키 안내 등)은 빼고, 서버와 경계가 닿는 화면 규칙은 "화면 규칙"으로 남겼다.

| # | 명세의 서버 규칙 | 출처 | 이 문서 |
|---|---|---|---|
| 1 | 불러오기 실패 시 다시 시도 | README 공통 상태 | 1절 오류 응답, 9절 |
| 2 | 처리 중 중복 제출 방지 | README 공통 상태 | 화면 규칙. 서버는 4절 결과 저장 멱등 |
| 3 | 로그인 만료 시 다시 로그인하고 결과 자동 재저장 | README, R-01 | 3절 로그인 만료, 5절 로그인 만료 중 보관한 결과 |
| 4 | 로그인 취소 시 결과를 브라우저에 보관, 다음 로그인 때 저장, 버리지 않음 | README, R-01 | 5절 로그인 만료 중 보관한 결과. 다른 계정이면 거부·삭제(PM 결정, PM #21에서 명세 수정), 기한(Q3) |
| 5 | 키보드 없는 기기 판정과 비활성 | README | 화면 규칙. 서버 영향 없음 |
| 6 | MVP 제외: 유저 검색, 남의 전적·리플레이, 운영 화면 | README | 3절 남의 정보, 7절 삭제 요청, 9절(해당 API 없음) |
| 7 | 빠른 대전 상대는 마지막 상대, 첫 판은 아기 고양이 | H-01 | 9절(브라우저 저장, API 없음) |
| 8 | 게스트 리플레이 익명 수집 | H-01, design.md 4·5절 | 2절 guests·matches, 7절 수집 |
| 9 | 로그인하면 전적 저장, 게스트 기록 이전 | H-01, L-01 | 5절 게스트 기록 이전 |
| 10 | 리플레이 60일 보관 | H-01, L-01, design.md 4절 | 7절 보관 |
| 11 | 삭제 요청은 처리방침의 문의 메일 | H-01, design.md 4절 | 7절 삭제 요청 받기·범위, 2절 users `email_hmac` |
| 12 | 계정·기록 삭제(오너 2026-12-24, #50) | 계정 화면 | 3절 계정 삭제, 7절 기록 삭제·계정 삭제 |
| 13 | 회원 동의는 안내 문구로, 체크박스 없음 | H-01, L-01 | 2절 users `terms_accepted_at` |
| 14 | 상대 카드: 이름, 난이도 배지, 한 줄 소개, Elo. 학습 방식은 표시하지 않는다(오너 결정 2026-12-24) | H-01 | 2절 ai_models, 9절 `GET /games/{game_id}/opponents` |
| 15 | AI Elo는 배포 때 잰 값, 없으면 "배포 때 측정" | H-01, LB-01 | 2절 ai_models `elo` null, Q5 |
| 16 | 인사말 닉네임, 회원 영역에 S-01 지표 | H-01 | 9절 `GET /me`, `GET /games/{game_id}/me/stats` |
| 17 | 진영은 왼쪽 고정 | G-01, design.md 5절 | 2절 matches `user_side`(항상 `left`), 4절 검증 5번·응답 |
| 18 | 15점 선승으로 경기 끝 | G-01 | 4절 검증 2번 |
| 19 | 회원 "처음부터 다시"는 지금 경기를 포기로 기록하고 새 경기 | G-02 | 4절 경기 시작, 기권 처리 |
| 20 | 회원 포기는 패배, Elo에도 반영 | G-02 | 4절 기권 처리, 5절 Elo |
| 21 | 게스트 포기·다시 시작은 기록 없음 | G-02 | 4절 결과 저장, 경기 시작, 기한이 지난 경기 |
| 22 | 리플레이 업로드 실패 시 R-01 "다시 시도" | G-01, R-01 | 4절 검증(GCS 실패), 9절 `INTERNAL_ERROR` |
| 23 | 탭 전환·포커스 잃으면 일시정지 | G-01 | 화면 규칙. 서버는 4절 버틴 시간 1번(정지 시간 제외) |
| 24 | 결과: 승패, 최종 점수, 상대, 경기 시간 | R-01 | 4절 응답 |
| 25 | 회원 Elo 변화 "이전 → 이후 (증감)" | R-01 | 2절 `user_elo_before/after`, 4절 응답 `elo` |
| 26 | 유저 Elo 랠리 단위, 시작 1000 | R-01, LB-01, design.md 5절 | 5절 Elo, 2절 user_game_ratings |
| 27 | 포기는 남은 랠리를 상대 득점으로 셈 | R-01, LB-01, design.md 5절 | 4절 기권 처리, 5절 Elo |
| 28 | 세부 Elo 계산식은 1단계에서 AI가 확정 | LB-01, design.md 5절 | 5절 Elo 계산식(AI #17), Q7 |
| 29 | 게스트 경기는 전적과 Elo에 반영 안 함 | R-01 | 4절 응답(게스트 `elo` null), 5절 Elo, 6절 오르는 유저 |
| 30 | 결과 저장 중·저장 실패 상태 | R-01 | 4절 검증·응답 |
| 31 | 로그인은 구글 하나 | L-01 | 3절 로그인 |
| 32 | 게스트 경기 N판 안내(이 브라우저에 있을 때만) | L-01, S-02 | 5절 `GET /guests/me` |
| 33 | 옮긴 경기도 전적에 보이고, 경기 순서대로 Elo 다시 계산 | L-01 | 5절 게스트 기록 이전 3·4번, 경기 목록 `migrated_from_guest`, Elo 다시 계산 |
| 34 | 리플레이는 이름 없이 AI 학습에 쓰임 | L-01, design.md 4절 | 7절 학습용 내보내기(지금은 학습 사본을 만들지 않음), 2절 `replay_key` |
| 35 | 닉네임 2~12자, 한글·영문·숫자 | L-02 | 3절 닉네임 형식 |
| 36 | 닉네임 중복 불가, "이미 쓰는 닉네임이에요" | L-02 | 3절 닉네임 중복·예약어, 9절 `NICKNAME_TAKEN`(중복), `RESERVED`(예약어) |
| 37 | 닉네임 MVP 변경 불가 | L-02 | 3절 닉네임 변경 |
| 38 | 구글 실명 비공개, 리더보드는 닉네임 | L-02 | 1절 개인정보, 2절 users, 6절 보일 값 |
| 39 | 닉네임 전에는 로그인 유지, 리더보드 미등록, 다음 접속 때 L-02 | L-02 | 3절 첫 로그인·닉네임 전 |
| 40 | 구글 로그인 실패·취소 안내 | L-01 | 3절 검증 실패, 9절 `INVALID_CREDENTIALS` |
| 41 | 기록 이전 실패 시 로그인 유지, 다음 로그인 때 다시 | L-01 | 5절 게스트 기록 이전 1·2번 |
| 42 | 지표 4개: 내 Elo(지난 경기 증감), 전적(승·패, 포기 수), 승률(전체, 최근 10경기), 연승(최고 연승) | S-01 | 5절 전적 지표 |
| 43 | 경기 목록 열: 날짜·시간, 상대·난이도, 결과(승·패·포기), 점수, Elo 변화, 리플레이 | S-01 | 5절 경기 목록 |
| 44 | 최근 순, 더 보기, 필터 전체·승·패 | S-01 | 5절 경기 목록(커서, 기본 50) |
| 45 | 회원인데 경기가 없음 상태 | S-02 | 5절 경기 목록(빈 목록) |
| 46 | 리플레이는 본인 경기만 | V-01 | 7절 리플레이 조회, 8절 |
| 47 | 리플레이 화면: 날짜, 상대, 최종 점수·결과, 이전·다음 득점 | V-01 | 7절 조회 응답(`point_frames`) |
| 48 | 남의 경기나 없는 경기는 "볼 수 없는 리플레이예요" | V-01 | 7절 리플레이 조회(`NOT_FOUND`) |
| 49 | 유저와 AI를 같은 Elo로 줄 세움, 유저는 5경기 이상 | LB-01 | 6절 표·오르는 유저 |
| 50 | 필터 전체·유저·AI, 필터에도 전체 순위 번호 유지 | LB-01 | 6절 필터 |
| 51 | 내 순위: 순위, Elo, 바로 위 상대와 차이, 바로 위가 유저면 대전 버튼 숨김, 5경기 미만 안내 | LB-01 | 6절 내 순위(`above`, `required_matches`) |
| 52 | 순위표 열: 순위, 이름, Elo, 성적, 배포일 | LB-01 | 6절 보일 값 |
| 53 | AI 행 유저 승률: 회원 경기 중 유저 승 비율, 포기는 유저 패, 게스트 제외 | LB-01, design.md 4-2 | 4절 유저 승률, Q13 |
| 54 | 유저 행 성적: 경기 수와 승률 | LB-01 | 6절 보일 값(유저 행) |
| 55 | 20위씩 더 보기 | LB-01 | 6절 페이지. PM 결정으로 기본 50(최대 100), PM #21에서 명세 반영 |
| 56 | 닉네임을 눌러도 아무것도 안 열림 | LB-01 | 6절 닉네임 클릭, 3절 남의 정보 |
| 57 | 유저 Elo는 경기마다 갱신, AI는 배포 때 잰 값 | LB-01 | 5절 Elo, 2절 ai_models |
| 58 | 게스트는 순위에 안 오름 | LB-02 | 6절 오르는 유저 |
| 59 | 모바일은 순위·이름·Elo만, 나머지 펼침 | LB-M | 화면 규칙. 같은 API(6절) |
| 60 | 순위표가 비면 "아직 순위가 없어요" | LB-01 | 6절 빈 표 |
| 61 | 리플레이 재시뮬레이션으로 결과 위변조 차단 | design.md 1·4절 | 4절 검증, 버틴 시간 |
| 62 | manifest의 `obs_size`·`num_actions`·`rules_version`이 코어와 다른 모델은 목록에서 뺌 | design.md 4-1 | 2절 ai_models |
| 63 | 구글 ID 토큰 검증 후 로그인 상태 발급 | design.md 5절 | 1절 인증(쿠키 세션으로 대체, PM 결정), 3절 로그인 |
| 64 | 유저 승률로 출시 후 난이도 보정 | design.md 4-2 | 4절 유저 승률 |

오너 결정 추가(2026-12-23), PM #21에서 명세 반영(D7~D10은 서버 내부 규칙이라 화면 명세 변경 없음):

| # | 규칙 | 이 문서 |
|---|---|---|
| D1 | 경기별 우승 여부 저장 | 2절 matches `result`, 응답 `record.won` |
| D2 | 경기별 버틴 시간 저장 | 2절 matches `survived_ticks`, 응답 `record.survived_ms` |
| D3 | 버틴 시간을 서버 검증 관점으로 계산, 일부러 끄는 플레이가 유리하지 않게 | 4절 버틴 시간·기한이 지난 경기, Q2·Q3 |
| D4 | 리더보드에 최고 버틴 시간·우승 여부 표시 | 2절 user_game_ratings, 6절 보일 값(`best_survived_ms`, `has_won_vs_ai`)·순서, Q1 |
| D5 | 결과(R-01)에 같은 값 | 4절 응답 `record` |
| D6 | 전적(S-01)에 같은 값 | 5절 전적 지표 `best_survived_ms`, 경기 목록 `record` |
| D7 | 게임 등록표 `games`(game_id, 이름, 규칙 버전), 등록 게임은 `volleyball` 하나 | 2절 games |
| D8 | 경기·리플레이·유저 Elo·리더보드에 `game_id`, 게임별 Elo·리더보드(조합마다 시작 1000) | 2절 matches·user_game_ratings·ai_models, 5절 Elo, 6절 표 |
| D9 | 리플레이에 `game_id`와 규칙 버전 저장(형식은 AI #17) | 2절 matches, 7절 수집 |
| D10 | API 경로 게임별, 경로의 없는 ID는 404·본문과 쿼리는 422, 게임 선택 화면 없음 | 1절 게임·없는 ID, 9절, Q10 |

빠진 규칙: 0건. 명세 규칙 64개와 오너 결정 추가 10개 모두 대응 위치가 있다. PM 결정으로 명세 문구와 달라지는 행은 #4(보관 결과를 다른 계정이면 거부), #55(리더보드 한 번에 50개), #63(JWT 대신 쿠키 세션) 3개이고, 해당 행에 적었다.
