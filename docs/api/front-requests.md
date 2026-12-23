# Front API 요청 (1단계)

- 상태: Front 요청안 / 2026-12-23 · 이슈: #15 · 받는 사람: PM(1-1단계 `openapi.yaml` 취합)
- 기준: [화면 명세 7개](../screens/README.md)(오너 확정 2026-12-23), [설계 문서](../design.md), 오너 결정 "버틴 시간·우승 여부 추가"(2026-12-23, 아래)
- 이 문서는 요청서다. API의 기준은 PM이 확정하는 `openapi.yaml` 하나이고, 메서드·경로·필드 이름은 모두 안이다. 확정되면 이 문서가 아니라 `openapi.yaml`을 따른다.
- 응답 예시는 가데이터 자동 생성용이다. `openapi.yaml`의 각 스키마에 `example`로 넣어 주길 요청한다. 값은 모두 합성 값이다(닉네임 `테스트냥01`, ID `...-0000-4000-8000-...` 꼴).
- 유저 Elo 세부 계산식은 AI 몫이라 이 문서에서 정하지 않는다. 화면은 서버가 준 값(`elo.before`, `elo.after`, `elo.delta`)을 그대로 보여 준다.

### 오너 결정: 버틴 시간·우승 여부 추가 (2026-12-23)

- 화면 명세 그대로: 유저 Elo는 AI 고정 Elo를 상대로 랠리 단위로 갱신하고 시작값 1000, 포기는 남은 랠리를 상대 득점으로 센다. 리더보드 순위 기준은 Elo다.
- 리더보드와 결과(R-01)·전적(S-01)에 **버틴 시간**과 **우승(승리) 여부**를 더한다. 화면 명세의 칸 추가는 PM이 #21에서 한다. 이 문서에서 그 칸을 쓰는 곳은 "명세 #21"로 표시했다.
- 버틴 시간 계산 방식(실제 랠리 시간만 셀지, 일시정지·서브 대기 제외, 기권 처리 등)은 **Back·AI 안을 오너가 확정**한다. 이 문서는 화면이 받을 필드 `survived_ms`만 요청한다. 추천안(오너 확인 대기): 일시정지를 뺀 실제 플레이 틱을 ms로 바꾼 값, 리더보드에는 그 사람의 최고 기록. 조건: **일부러 경기를 끄거나 포기하거나 멈춰 두는 플레이가 유리해지면 안 된다.**

### 오너 결정: 게임 ID (2026-12-23)

- 1단계 API와 데이터에 `game_id`를 넣는다. 등록 게임은 `volleyball` 하나다. 배구 MVP의 화면과 일정은 그대로다.
- 게임별로 나뉘는 자원(AI 상대, 경기 시작·결과 저장, 유저 Elo·전적, 리플레이, 리더보드)은 경로 `/games/{game_id}/...` 아래에 둔다. 계정·로그인·게스트처럼 게임과 무관한 것은 경로에 넣지 않는다.
- 화면은 지금 `game_id`를 `volleyball`로 고정해서 부른다(웹 상수 하나). 게임 선택 화면과 게임 목록 API는 두 번째 게임 때 만든다([별도 제안](#별도-제안)).
- 리플레이 공용 형식에 `game_id`와 규칙 버전이 들어간다. 형식 세부는 AI 몫이고, 아래 예시의 리플레이 필드는 그 확정을 따른다.
- 경로의 `game_id`가 형식은 맞지만 등록되지 않았으면 `404 NOT_FOUND`, 본문·쿼리의 잘못된 `game_id`는 `422 VALIDATION_ERROR`다([Q17](#q17-잘못된-game_id는-어떻게-돌려주나) 결정됨).

### PM 결정 반영 (2026-12-23, Back 검수 F-1~F-9·#16 검수)

- 경로 모양은 이 문서(#25)를 따른다. #16(`docs/api/back-model.md`)도 같은 경로로 맞춘다: 상대 목록 `opponents`, 경기 시작 `/games/{game_id}/matches`, 결과 저장 `/games/{game_id}/matches/{match_id}/result`, `/games/{game_id}/me/stats`, `/games/{game_id}/me/matches`, `/games/{game_id}/me/matches/{match_id}/replay`. 경기 시작과 결과 저장은 `match_id` 기준 멱등이다.
- 필드 이름은 snake_case다. Elo는 API에서 정수(서버가 반올림, 저장은 소수), 시간은 `_ms` 밀리초 정수다.
- AI 상대 ID는 `opponent_id` 하나다. 배포 ID(`deployment_id`)는 서버 안에서만 쓰고 API에 내보내지 않는다.
- 세션은 30일 고정 만료, 게스트는 서버가 발급하는 httpOnly 쿠키다.
- 경기를 시작한 계정과 다른 계정이 결과를 올리면 `409 MATCH_OWNER_MISMATCH`로 거부하고, 화면은 그 보관 결과를 지운다.
- 리더보드 동점은 Elo 내림차순 → 최고 버틴 시간 내림차순 → 먼저 기록한 순이다. 목록은 커서 + `limit`(기본 50, 최대 100)이다.
- 오류 코드 목록은 #16과 하나로 맞춘다([1절 오류 응답](#오류-응답)).

## 1. 공통 규칙

### 형식

| 항목 | 요청 |
|---|---|
| 경로 | `/api/v1` 아래. 아래 표에서는 접두어를 생략한다([Q2](#q2-경로-접두어)) |
| 본문 | JSON. 요청·응답 필드와 쿼리 이름은 모두 snake_case(PM 결정 2026-12-23). 코드 값(`easy`, `forfeit` 등)과 오류 코드(`VALIDATION_ERROR` 등)는 각자 표기 그대로. `OpponentRef`·`MatchRecord`는 문서 안 스키마 이름이라 필드가 아니다 |
| 일시 | ISO 8601, 시간대 포함(예: `2026-12-23T14:02:00+09:00`). 화면은 한국 시간으로 표시한다 |
| 시간 길이 | 밀리초 정수(`_ms`). 서버는 틱(60fps 프레임) 수를 `round(틱 × 1000 / 60)`으로 바꿔 준다(PM 결정, 밀리초로 나누어떨어지지 않음). 화면이 `분:초`로 표시한다(예: `183400` → "3:03") |
| ID | 회원·경기는 UUID 문자열. AI 상대는 `opponent_id` 문자열(예: `volley-hard`, 배포 ID는 API에 없음). 게임은 소문자 슬러그(`volleyball`). 게스트 ID는 화면이 다루지 않는다(httpOnly 쿠키) |
| 게임 | 경로의 `game_id`가 기준이다. 경기·리플레이·리더보드 응답에도 `game_id`를 넣는다. 이유: 화면이 응답을 브라우저에 보관하거나(4-2 보관 결과) 캐시할 때 경로 없이도 어느 게임 기록인지 알 수 있어야 한다. 계정·게스트 응답에는 넣지 않는다 |
| Elo | 정수. 서버가 저장한 소수를 반올림해 준다. 증감(`delta`, `elo_delta`)은 반올림한 값끼리의 차다(R-01 "1180 → 1196 (+16)"이 어긋나지 않게). `elo_gap`은 리더보드에서 바로 위 행(AI 행 포함)의 정수 Elo에서 내 정수 Elo를 뺀 값이고, 1위이거나 순위가 없으면 `null`이다(PM 결정). 값이 없으면 `null`(0 아님) |
| 비율 | 0~1 사이 소수(예: `0.583`). 표본이 없으면 `null`. 화면이 % 정수로 표시한다 |
| 진영 | 유저는 항상 왼쪽(P1), AI는 오른쪽(P2)이다(오너 확정 2026-12-23). 요청에는 진영 필드를 두지 않는다. 경기 시작·리플레이 응답에 `user_side`(지금은 늘 `left`)를 넣는다(PM 결정: 공개 이름 `user_side`). 화면은 값이 `left`가 아니면 그 경기를 열지 않는다 |

### 코드 값

| 이름 | 값 | 화면 표시 |
|---|---|---|
| `difficulty` | `easy` / `normal` / `hard` / `champion` | 쉬움 / 보통 / 어려움 / 최강 배지 |
| `algorithm` | `dqn` (나중에 `ppo` 등) | 알고리즘 배지 "DQN" |
| `result` | `win` / `loss` | 승 / 패. 포기는 `loss`다(유저 패로 센다) |
| `status` | `started` / `completed` / `forfeit` | 경기 상태(PM 결정). `started`: 시작했고 결과가 아직 없음(목록·응답에 나오지 않는다). `completed`: 15점 선승으로 끝남. `forfeit`: 유저가 포기했거나 제출 기한(24시간, 오너 확인 대기)을 넘김. 결과 저장 응답, 전적, 리플레이 응답에 쓴다. 화면 배지는 `result` + `status`로 정한다: `win` → 승, `loss` + `completed` → 패, `loss` + `forfeit` → 포기 |
| `end_reason` | `completed` / `forfeit` | 결과 저장 요청에만 쓴다. 화면이 보내는 끝난 이유이고, 서버가 검증해 `status`로 기록한다 |
| `kind` | `user` / `ai` | 리더보드 행 종류 |
| `result`(전적 쿼리) | `all` / `win` / `loss` | 전체 / 승 / 패([Q9](#q9-전적-패-필터에-포기를-넣나)). 쿼리 이름 `result`는 PM 결정(2026-12-23) |
| `filter`(리더보드) | `all` / `user` / `ai` | 전체 / 유저 / AI |

### 공통 객체

`OpponentRef`: 전적, 결과, 리플레이, 리더보드에 같은 모양을 쓴다. 경기 기록에는 그 경기를 둘 때의 상대 정보를 남겨 둔다(상대가 재배포돼도 지난 경기 표시가 바뀌지 않게).

```json
{ "opponent_id": "volley-hard", "name": "베테랑 고양이", "difficulty": "hard", "algorithm": "dqn" }
```

`MatchRecord`(경기 기록): 결과, 전적, 리플레이, 리더보드에 같은 모양을 쓴다. 오너 결정으로 더한 두 값이 여기 들어간다.

```json
{ "won": false, "survived_ms": 183400, "user_score": 12, "ai_score": 15 }
```

- `won`: 우승(15점 선승으로 이김) 여부. 포기는 `false`. `result`(`win`/`loss`)와 같은 정보지만, 리더보드처럼 `result`가 없는 곳에서도 같은 이름으로 쓰려고 둔다.
- `survived_ms`: 버틴 시간. 서버가 리플레이로 계산하고, 화면은 보내지 않는다. 정의는 **오너 확인 대기**다. 추천안: 일시정지를 뺀 실제 플레이 틱을 `round(틱 × 1000 / 60)`으로 바꾼 값.
- `user_score`·`ai_score`: 최종 점수. 포기는 포기한 시점 점수.

### 인증

| 항목 | 요청 |
|---|---|
| 회원 로그인 | 브라우저가 구글 로그인(Google Identity Services)으로 받은 ID 토큰을 `POST /auth/google`로 보낸다. API가 토큰을 검증하고 자체 로그인 상태를 발급한다([설계 5절](../design.md#5-서비스-기능-mvp)). 보관은 `HttpOnly`·`Secure`·`SameSite=Lax` 쿠키, 30일 고정 만료(PM 결정), 웹은 `/api/v1`을 같은 사이트로 프록시한다([Q1](#q1-로그인-상태를-어떻게-보관하나) 결정됨) |
| 게스트 | 서버가 httpOnly 게스트 쿠키를 발급한다. 쿠키가 없는 브라우저가 경기를 시작하면(`POST /games/{game_id}/matches`) 그 응답에 붙여 준다. 화면 스크립트는 게스트 ID·토큰을 읽거나 저장하지 않고, 따로 보내는 헤더도 없다([Q4](#q4-게스트-식별자를-누가-만드나) 결정됨) |
| 인증 구분 | 아래 표의 "인증" 열: **없음**(누구나), **게스트·회원**(둘 중 하나 필요, 둘 다 있으면 회원으로 처리), **회원**(로그인 필요), **선택**(없어도 되고, 회원이면 내 행 표시가 붙음) |
| 만료·거부 | 회원 API에서 로그인 상태가 없거나 만료되면 `401 UNAUTHORIZED`. 화면은 공통 상태 "로그인 만료"로 처리한다. 예외: 앱을 열 때 `GET /me`의 401은 만료 문구 없이 게스트로 보인다([Q13](#q13-앱을-열-때-401은-만료로-보나)) |
| 게스트 쿠키 없음·틀림 | 게스트 조회(`GET /guests/me`)는 쿠키가 없으면 `200`, `match_count: 0`. 경기 시작은 새 쿠키를 발급한다. 화면이 따로 처리할 것은 없다 |
| 결과 저장의 주인 판정 | 서버는 올리는 요청이 아니라 **경기 행의 주인 종류**로 판정한다. 회원 경기인데 유효한 세션이 없으면 `401 UNAUTHORIZED`(게스트 쿠키가 있어도 게스트로 보지 않는다), 세션이 다른 회원이면 `409 MATCH_OWNER_MISMATCH`. 게스트 경기는 게스트 쿠키로 비교한다(회원 세션이 함께 있어도 같다) |
| 다른 사람 데이터 | 남의 경기 ID로 조회하면 `404 NOT_FOUND`(있는지 여부도 알리지 않는다). 결과 저장은 위 주인 판정을 따른다. V-01 "본인 경기만"(오너 확정)도 이것으로 지킨다 |

### 오류 응답

모든 오류는 평평한 모양 `{ code, message, fields? }`으로 내려 준다(`error`로 감싸지 않는다, [Q3](#q3-오류-본문-모양) 결정됨). 화면은 `code`로 분기하고 `message`는 화면에 그대로 쓰지 않는다(문구는 화면 명세가 정한다). `fields`는 `VALIDATION_ERROR`와 `REPLAY_REJECTED`일 때만 있다.

```json
{
  "code": "VALIDATION_ERROR",
  "message": "nickname must be 2-12 characters",
  "fields": { "nickname": "INVALID_FORMAT" }
}
```

| HTTP | `code` | 쓰는 곳 | 화면 상태 |
|---|---|---|---|
| 422 | `VALIDATION_ERROR` | 입력 오류. `fields`에 필드별 사유 코드(아래). 경로 변수 형식 오류(UUID가 아닌 `match_id`, 슬러그 형식이 아닌 `game_id` 등)도 여기로, `fields.<경로 변수>: INVALID_FORMAT`. 본문·쿼리의 모르는 ID(`opponent_id`, `replay.game_id`)도 여기로, `UNKNOWN` | 해당 칸 아래 오류 문구, 또는 저장 실패·불러오기 실패. 경기 시작의 `fields.opponent_id: UNKNOWN`은 상대 목록을 다시 불러온다 |
| 401 | `UNAUTHORIZED` | 로그인 상태 없음·만료, 회원 경기를 세션 없이 올림, 로그아웃 Origin 확인 실패 | 로그인 만료 → L-01 |
| 404 | `NOT_FOUND` | 형식은 맞지만 없는 경로 자원: 없는 경기, 남의 경기 조회, 보관 기간이 지난 리플레이, 경로의 등록되지 않은 `game_id`([Q17](#q17-잘못된-game_id는-어떻게-돌려주나)), 경로의 게임과 다른 게임의 경기 | 불러오기 실패, V-01 "볼 수 없는 리플레이예요" |
| 429 | `RATE_LIMITED` | 로그인, 경기 시작, 결과 저장, 닉네임 변경이 너무 잦음(한도는 #16). `Retry-After` 헤더 | 처리 실패 문구([Q11](#q11-명세에-없는-상태-문구)) |
| 500 | `INTERNAL_ERROR` | 서버 오류 | 불러오기 실패 / 저장 실패 |
| 401 | `INVALID_CREDENTIALS` | 구글 ID 토큰 검증 실패 | L-01 "로그인하지 못했어요. 다시 시도해 주세요" |
| 409 | `NICKNAME_TAKEN` | 닉네임 중복 | L-02 "이미 쓰는 닉네임이에요" |
| 409 | `NICKNAME_ALREADY_SET` | 이미 닉네임을 정한 회원이 다시 정함(MVP에서 변경 불가) | 화면에서 들어올 길 없음. L-02를 닫는다 |
| 409 | `GUEST_ALREADY_LINKED` | 이 게스트 쿠키의 기록이 이미 다른 회원에게 옮겨짐. 서버가 게스트 쿠키를 지운다 | 이전 완료로 보고 다시 보내지 않는다. 사용자 문구 없음([4-1](#4-1-게스트-플레이와-로그인-뒤-기록-이전)) |
| 409 | `MATCH_OWNER_MISMATCH` | 경기를 시작한 회원과 다른 회원이 결과를 올림 | 그 보관 결과를 지운다. 사용자 문구 없음([Q8](#q8-다른-계정으로-다시-로그인하면-보관-결과는)) |
| 409 | `MATCH_ALREADY_RECORDED` | 같은 `match_id`에 다른 내용을 다시 보냄(PM 결정 2026-12-23): 이미 결과를 저장했거나 서버가 처리를 끝낸 경기에 다른 내용을 올림, 제출 기한이 지난 경기([Q6](#q6-끝내지-않은-경기탭-닫기-새로-고침)) | 보관 결과를 지운다. 사용자 문구 없음 |
| 422 | `REPLAY_REJECTED` | 리플레이 검증 실패. `fields.replay`에 사유(아래) | 사유별 처리(아래 표 다음 목록) |
| (응답 없음) | - | 네트워크 끊김, 시간 초과 | 불러오기 실패 / 저장 실패. 경기 결과는 브라우저에 보관([4절](#4-흐름)) |

공통 코드 5개(`VALIDATION_ERROR`, `UNAUTHORIZED`, `NOT_FOUND`, `RATE_LIMITED`, `INTERNAL_ERROR`)와 도메인 코드 7개(위 표 아래 7줄)다. 재전송 충돌 코드 이름은 `MATCH_ALREADY_RECORDED`로 확정됐다(PM 결정 2026-12-23, #16이 쓰던 `MATCH_ALREADY_SUBMITTED`를 바꿈). #16도 이 목록에 맞춘다. 규칙 버전 불일치는 따로 코드를 두지 않는다(아래 `UNSUPPORTED_VERSION`). `fields` 사유 코드(#16 목록 + `RESERVED`·`TOO_LARGE`):

| 사유 코드 | 필드 | 뜻 | 화면 문구·처리 |
|---|---|---|---|
| `REQUIRED` | 필수 칸 | 비어 있음 | L-02 "2~12자, 한글·영문·숫자만 쓸 수 있어요" / 그 밖은 저장 실패 |
| `INVALID_FORMAT` | `nickname`, `replay.inputs`, `opponent_id`, `cursor`, `end_reason`, `result`(전적 쿼리), `filter`(리더보드 쿼리), 본문의 `replay.game_id`, 경로 변수(`game_id`, `match_id`) | 형식·길이·허용 문자·코드 값이 틀림(코드 값 오류도 이 코드, 따로 `INVALID_VALUE`를 두지 않는다). 닉네임은 길이(2자 미만, 12자 초과)와 문자 오류를 모두 이 코드 하나로 준다(화면 문구가 하나) | L-02 같은 문구 / 저장 실패·불러오기 실패 |
| `RESERVED` | `nickname` | 예약어 닉네임(운영·시스템용으로 막아 둔 이름. 목록은 Back이 관리)(PM 결정 2026-12-23) | L-02 "쓸 수 없는 닉네임이에요"(안, 문구는 명세 #21) |
| `TOO_LONG` | `replay` | 리플레이 프레임 수 상한(#16: 108,000프레임, 30분) 초과 | 저장 실패(다시 시도 없이) |
| `TOO_LARGE` | `limit` | 수치 상한 초과: `limit` 101 이상이면 `422`, `fields.limit: TOO_LARGE`(PM 결정) | 불러오기 실패 |
| `UNKNOWN` | `opponent_id`(경기 시작 본문), 본문의 `replay.game_id` | 형식은 맞지만 모르는 값: 배포에 없거나 다른 게임의 상대, 등록되지 않은 게임 | 경기 시작: 상대 목록을 다시 불러오고 G-01 시작 실패 / 결과 저장: 저장 실패(다시 시도 없이) |
| `NOT_ALLOWED` | `end_reason` | 게스트 경기의 `forfeit`(게스트 포기는 기록하지 않음, [Q7](#q7-게스트가-중간에-그만둔-경기를-올리나)) | 화면은 보내지 않는다. 오면 보관 결과를 지운다 |
| `MISMATCH` | `replay`(`REPLAY_REJECTED`) | 리플레이의 게임·시드·규칙 버전이 경기 시작 때 서버가 기록한 값과 다름(본문 `replay.game_id`가 경로와 다른 경우 포함), 재시뮬레이션 점수·끝난 이유·AI 입력이 맞지 않음 | `REPLAY_REJECTED`와 같이 처리 |
| `UNSUPPORTED_VERSION` | `replay`(`REPLAY_REJECTED`) | 리플레이 규칙 버전·형식 버전을 서버가 받지 않음(배포 직후 열어 둔 탭) | 보관 결과를 지우고 "새 버전이 나왔어요. 새로 고침해 주세요" + "새로 고침"([Q11](#q11-명세에-없는-상태-문구)) |
| `TOO_FAST` | `replay`(`REPLAY_REJECTED`) | 경기 시작부터 업로드까지 걸린 시간이 리플레이 길이보다 짧음 | `REPLAY_REJECTED`와 같이 처리 |

`REPLAY_REJECTED` 처리: 다시 보내도 같은 결과이므로 사유와 관계없이 보관 결과를 지우고 다시 시도 버튼을 숨긴다. R-01은 "기록을 저장하지 못했어요"만 보인다. `fields.replay: UNSUPPORTED_VERSION`만 위의 새로 고침 안내를 더한다. 그 밖의 사유(`MISMATCH`, `TOO_FAST`)는 문구가 같다. 같은 처리를 `VALIDATION_ERROR`의 `fields.replay: TOO_LONG`, `fields.replay.game_id: UNKNOWN`, `fields.end_reason: NOT_ALLOWED`에도 쓴다(다시 보내도 같은 결과).

- 빈 본문: 변경 요청에 바꿀 필드가 하나도 없으면 `422 VALIDATION_ERROR`(빈 PATCH도 같다). 이 문서에는 PATCH가 없고, `PUT /me/nickname`의 빈 본문은 `fields.nickname: REQUIRED`다.

### 페이지네이션·정렬

| 목록 | 요청 |
|---|---|
| 내 경기(S-01) | 커서 + `limit`(기본 50, 최대 100, PM 결정). 화면은 `limit=20`을 보낸다. 응답 `next_cursor`(없으면 `null`)로 "더 보기". 경기 시작 시각(`started_at`) 내림차순 |
| 리더보드(LB-01) | 커서 + `limit`(기본 50, 최대 100). 화면은 `limit=20`을 보낸다. 정렬은 Elo(정수로 반올림하기 전 저장값) 내림차순 → 최고 버틴 시간 내림차순 → 먼저 기록한 순(PM 결정). 공동 순위 없이 이 순서대로 1, 2, 3 … 번호를 준다. `rank`는 필터와 관계없이 전체 순위(오너 확정). 같은 Elo일 때 AI 행은 유저 행 뒤, AI끼리는 배포 순이다(PM 확정) |
| 상대 목록(H-01) | 페이지네이션 없음. `{ "items": [...] }`로 감싼다. 난이도 순(쉬움 → 최강) |

## 2. 화면별 동작과 요청

동작 ID는 PM 대조용이다. 상태 열의 "공통"은 [README 공통 상태](../screens/README.md#공통-상태)(불러오는 중 스켈레톤, 불러오기 실패 + 다시 시도, 처리 중 aria-busy, 로그인 만료)다. "키보드 없는 기기"는 화면이 입력 장치로 판정하므로 API가 없다. "명세 #21"은 오너 결정으로 버틴 시간·우승 여부 칸이 더해지는 동작이다.

### 앱 공통(왼쪽 메뉴·상단바)

| 동작 ID | 동작 | 요청 | 인증 | 필요한 오류·상태 |
|---|---|---|---|---|
| APP-1 | 앱을 열 때 로그인 상태 확인(상단바 로그인 버튼/아바타, 인사말) | `GET /me` | 회원 | 200이면 회원, 401이면 게스트(만료 문구 없음, [Q13](#q13-앱을-열-때-401은-만료로-보나)). 닉네임이 `null`이면 L-02를 연다(L02-3) |
| APP-2 | 게스트 쿠키 발급(첫 경기 시작 때) | 없음. 쿠키가 없는 브라우저가 G01-1을 부르면 서버가 응답에 httpOnly 게스트 쿠키를 붙인다(PM 결정) | - | 화면이 할 일 없음. 실패는 G01-1 시작 실패와 같음 |
| APP-3 | 브라우저에 보관한 경기 결과 저장(앱을 열 때. 회원 경기는 회원으로 확인된 직후) | `POST /games/{game_id}/matches/{match_id}/result`(보관한 수만큼) | 게스트·회원(경기 주인 종류대로) | [4-2 흐름](#4-2-경기-중-로그인-만료). 응답 없음·500·401은 계속 보관, `MATCH_OWNER_MISMATCH`·`MATCH_ALREADY_RECORDED`·`REPLAY_REJECTED`는 지움 |
| APP-4 | 왼쪽 메뉴 이동(홈·전적·리더보드), 상단바 "구글로 로그인" → L-01 | 없음(화면 이동) | - | - |
| APP-5 | 키보드 없는 기기 판정, 대전 버튼 비활성 | 없음(화면 판정) | - | - |
| APP-6 | 상단바 아바타 메뉴 "로그아웃" → 게스트 상태의 H-01([Q10](#q10-로그아웃이-화면-명세에-없다) 결정됨, 메뉴 명세는 #21) | `POST /auth/logout` | 회원(로그인 상태가 없어도 204) | 응답을 기다리지 않고 화면을 지운다. 401(Origin 확인 실패)·응답 없음은 로그아웃 표시를 남기고 다음 실행 때 재시도([4-4](#4-4-로그아웃)) |

### H-01 홈

| 동작 ID | 동작 | 요청 | 인증 | 필요한 오류·상태 |
|---|---|---|---|---|
| H01-1 | 인사말 "안녕하세요, {닉네임}님" / "게스트님" | APP-1 응답을 쓴다 | - | - |
| H01-2 | 상대 카드 4개(이름, 난이도, 한 줄 소개, Elo 또는 "Elo 배포 때 측정", 알고리즘 배지) | `GET /games/{game_id}/opponents` | 없음 | 불러오는 중, 불러오기 실패, 빈 목록(배포된 상대 없음, [Q11](#q11-명세에-없는-상태-문구)) |
| H01-3 | "빠른 대전" → G-01(마지막 상대, 첫 판은 아기 고양이) | 없음. 마지막 상대는 브라우저 저장소에 둔다(안) | - | 저장된 상대가 목록에 없으면 아기 고양이(`easy`) |
| H01-4 | 상대 카드 "대전" → G-01(그 상대) | 없음(`opponent_id`를 넘김) | - | - |
| H01-5 | 회원 영역(내 Elo·전적·최근 경기, S-01 지표 카드 축소) | `GET /games/{game_id}/me/stats` | 회원 | 불러오는 중, 불러오기 실패, 로그인 만료, 경기 0판 |
| H01-6 | 게스트 데이터 안내, "자세히" → 개인정보 처리방침 "경기 리플레이" 항목 | 없음(정적 페이지) | - | - |
| H01-7 | "구글로 로그인" → L-01 | 없음(화면 이동) | - | - |

### G-01 게임 / G-02 일시정지

| 동작 ID | 동작 | 요청 | 인증 | 필요한 오류·상태 |
|---|---|---|---|---|
| G01-1 | 경기 시작: 경기 ID·시드 발급(게스트 쿠키가 없으면 함께 발급) | `POST /games/{game_id}/matches` | 게스트·회원(세션이 없으면 게스트) | 준비 중(Canvas 위 로딩), 시작 실패(불러오기 실패 + 다시 시도 + 홈), `VALIDATION_ERROR`(`fields.opponent_id: UNKNOWN`, 상대가 배포에서 빠짐 → 상대 목록을 다시 불러온다), 응답의 `rules_version`이 화면 게임 코어와 다르면 경기를 시작하지 않고 새로 고침 안내([Q11](#q11-명세에-없는-상태-문구)), `RATE_LIMITED` |
| G01-2 | AI 모델 가중치 받기 | `GET {model.url}`(`GET /games/{game_id}/opponents` 응답의 정적 파일 주소. API 아님) | 없음 | 받는 중, 실패는 G01-1 시작 실패와 같음 |
| G01-3 | 점수판, 상대 이름·난이도·알고리즘 배지, 키 안내 | G01-1 응답의 `opponent`와 화면 상태를 쓴다 | - | - |
| G01-4 | 일시정지(Esc, 탭 전환·포커스 잃음) / G-02 "계속하기" | 없음(화면) | - | 일시정지한 시간을 버틴 시간에 넣을지는 Back·AI 안을 오너가 확정 |
| G01-5 | 경기 끝(15점) → 결과 저장 → R-01 | `POST /games/{game_id}/matches/{match_id}/result` (`end_reason: completed`) | 게스트·회원 | R-01에서 저장 중·저장 실패·로그인 만료를 보여 준다(R01-2~R01-4) |
| G01-6 | G-02 "처음부터 다시"(회원): 확인 창 "지금 경기는 포기로 기록돼요" → 포기 저장 → 새 경기 | `POST /games/{game_id}/matches/{match_id}/result` (`end_reason: forfeit`) → `POST /games/{game_id}/matches` | 회원 | 확인 버튼 처리 중. 포기 저장 실패·만료는 결과를 보관하고 새 경기를 막지 않는다([4-3](#4-3-포기와-처음부터-다시)) |
| G01-7 | G-02 "처음부터 다시"(게스트): 기록 없이 새 경기 | `POST /games/{game_id}/matches` | 게스트·회원 | G01-1과 같음 |
| G01-8 | G-02 "경기 포기하고 홈으로"(회원): 포기 저장(패배·Elo 반영) → H-01 | `POST /games/{game_id}/matches/{match_id}/result` (`end_reason: forfeit`) | 회원 | 처리 중. 실패·만료는 G01-6과 같음 |
| G01-9 | G-02 "경기 포기하고 홈으로"(게스트) → H-01 | 없음([Q7](#q7-게스트가-중간에-그만둔-경기를-올리나)) | - | - |
| G01-10 | 키보드 없는 기기로 직접 들어옴: 안내 + H-01 버튼 | 없음(G01-1을 부르지 않는다) | - | - |

### R-01 경기 결과

| 동작 ID | 동작 | 요청 | 인증 | 필요한 오류·상태 |
|---|---|---|---|---|
| R01-1 | "승리!"/"패배", 최종 점수, 상대, 경기 시간 | 없음(경기 끝난 화면 상태를 바로 쓴다. 저장을 기다리지 않는다) | - | - |
| R01-2 | 회원 "내 Elo 1180 → 1196 (+16)" + 버틴 시간·우승 여부(명세 #21) | G01-5 응답의 `elo`, `record` | 회원 | 저장 중(Elo·버틴 시간 자리 로딩) |
| R01-3 | 저장 실패 "기록을 저장하지 못했어요" + "다시 시도" | `POST /games/{game_id}/matches/{match_id}/result` 재전송(같은 본문) | 게스트·회원 | 처리 중. `REPLAY_REJECTED`면 다시 시도 버튼 없이 문구만(`UNSUPPORTED_VERSION`이면 새로 고침 안내 추가, [1절](#오류-응답)) |
| R01-4 | 경기 중 로그인 만료: 결과 카드 위에 L-01, 다시 로그인하면 자동 저장, "취소"면 브라우저에 보관 | G01-5의 401 → L-01 → `POST /auth/google` → `POST /games/{game_id}/matches/{match_id}/result` 재전송 | 회원 | [4-2 흐름](#4-2-경기-중-로그인-만료) |
| R01-5 | 게스트 "게스트 경기는 전적과 Elo에 반영되지 않습니다", 가입 안내. 게스트에게도 버틴 시간을 보일지는 명세 #21 | G01-5 응답의 `record`(게스트도 채움) | - | - |
| R01-6 | "다시 하기" → G-01(같은 상대) | 없음(G-01이 G01-1을 부른다) | - | - |
| R01-7 | "다른 상대" → H-01 상대 목록, "홈" → H-01, 게스트 "구글로 로그인" → L-01 | 없음(화면 이동) | - | - |

### L-01 구글 로그인 / L-02 닉네임

| 동작 ID | 동작 | 요청 | 인증 | 필요한 오류·상태 |
|---|---|---|---|---|
| L01-1 | 게스트 기록 이전 안내 "이 브라우저의 게스트 경기 N판을 계정으로 옮깁니다"(N > 0일 때만) | `GET /guests/me` | 없음(게스트 쿠키가 있으면 그 수) | 게스트 쿠키가 없으면 서버가 `match_count: 0`을 준다. N = 0이면 안내를 숨긴다. 불러오기 실패도 안내만 숨긴다(로그인을 막지 않는다) |
| L01-2 | "구글로 계속하기" | 구글 로그인 창(브라우저) → `POST /auth/google` | 없음 | 처리 중, 구글 창 실패·취소와 `INVALID_CREDENTIALS`는 창을 두고 "로그인하지 못했어요. 다시 시도해 주세요", `RATE_LIMITED` |
| L01-3 | L01-2 로그인 성공 직후에만: 게스트 기록 옮기기(Elo는 서버 `started_at` 순서대로 다시 계산, 오너 확정. 버틴 시간·우승 여부는 그대로 옮김) | `POST /me/guest-claims` | 회원 + 게스트 쿠키(브라우저가 자동으로 붙임) | 처리 중(L-01 버튼). `GUEST_ALREADY_LINKED`는 이전 완료로 본다. 응답 없음·500이어도 로그인은 유지하고, 다음 로그인 때 다시 한다([4-1](#4-1-게스트-플레이와-로그인-뒤-기록-이전)) |
| L01-4 | 로그인 뒤 보관한 경기 결과 저장 | APP-3과 같음 | 회원 | - |
| L01-5 | 첫 로그인(닉네임 없음) → L-02, 아니면 원래 화면 | L01-2 응답의 `user.nickname`(`null`이면 L-02) | - | - |
| L01-6 | "취소" → 원래 화면(만료로 연 창이면 결과는 계속 보관) | 없음 | - | - |
| L01-7 | 약관·리플레이 안내 문구, 처리방침 링크 | 없음(정적) | - | - |
| L02-1 | "시작하기": 닉네임 정하기 | `PUT /me/nickname` | 회원 | 처리 중, `VALIDATION_ERROR`(fields `nickname`: `REQUIRED`·`INVALID_FORMAT`·`RESERVED`), `NICKNAME_TAKEN`, `NICKNAME_ALREADY_SET`, 로그인 만료, 저장 실패 |
| L02-2 | 입력 중 형식 확인(2~12자, 한글·영문·숫자) | 없음(화면에서 같은 규칙으로 먼저 확인, 최종 판정은 서버) | - | - |
| L02-3 | 닉네임 없이 창을 닫거나 새로 고침 → 다음 접속 때 L-02 다시 | APP-1 응답의 `nickname: null` | 회원 | - |

### S-01 전적 / S-02 게스트·빈 상태

| 동작 ID | 동작 | 요청 | 인증 | 필요한 오류·상태 |
|---|---|---|---|---|
| S01-1 | 지표 카드 4개: 내 Elo(지난 경기 증감), 전적(승·패, 포기 수), 승률(전체, 최근 10경기), 연승(최고 연승). 최고 버틴 시간은 응답에 넣되 카드에 보일지는 명세 #21 | `GET /games/{game_id}/me/stats` | 회원 | 불러오는 중, 불러오기 실패, 로그인 만료 |
| S01-2 | 경기 목록(날짜·시간, 상대, 결과 배지, 점수, Elo 변화, 버틴 시간(명세 #21), "리플레이"), 경기 시작 시각(`started_at`) 최근 순 20개 | `GET /games/{game_id}/me/matches?result=all&limit=20` | 회원 | 불러오는 중, 불러오기 실패, 빈 목록 → S-02 회원 빈 상태, 로그인 만료 |
| S01-3 | 필터 전체·승·패 | `GET /games/{game_id}/me/matches?result=win\|loss` | 회원 | 필터 결과 없음([Q11](#q11-명세에-없는-상태-문구)) |
| S01-4 | "더 보기" | `GET /games/{game_id}/me/matches?result=..&limit=20&cursor={next_cursor}` | 회원 | 처리 중(버튼), 실패하면 이미 보인 목록은 두고 버튼 옆에 다시 시도. `next_cursor: null`이면 버튼 숨김 |
| S01-5 | "리플레이" → V-01(그 경기) | 없음(`match_id`를 넘김). `replay_available: false`면 버튼 처리는 [Q11](#q11-명세에-없는-상태-문구) | - | - |
| S01-6 | "빠른 대전" → G-01 | 없음(H01-3과 같은 규칙) | - | 키보드 없는 기기면 비활성 |
| S02-1 | 게스트 "게스트로 한 경기 N판은 로그인할 때 계정으로 옮겨집니다" | `GET /guests/me` | 없음 | 쿠키가 없거나 N = 0이면 문장을 숨긴다(안) |
| S02-2 | 게스트 "구글로 로그인" → L-01 | 없음 | - | - |
| S02-3 | 회원인데 경기 없음 "아직 경기가 없어요. 첫 판을 해 보세요" + "빠른 대전" | S01-1의 `rated_match_count: 0` 또는 S01-2 빈 목록 | 회원 | - |

### V-01 리플레이 재생

| 동작 ID | 동작 | 요청 | 인증 | 필요한 오류·상태 |
|---|---|---|---|---|
| V01-1 | 리플레이 불러오기: 상단 "12월 23일 14:02 · 나 vs 베테랑", 최종 점수·결과, Canvas 재생 | `GET /games/{game_id}/me/matches/{match_id}/replay` | 회원 | 불러오는 중, 불러오기 실패, `NOT_FOUND`(남의 경기·없는 경기·보관 기간 지남) → "볼 수 없는 리플레이예요" + "← 전적", 로그인 만료 |
| V01-2 | 지금 점수, 타임라인(지금·전체 시간), "이전 득점"·"다음 득점" | 없음(화면이 리플레이를 시뮬레이션해서 계산. 응답의 `point_frames`를 쓸 수도 있다, 아래) | - | - |
| V01-3 | 재생/일시정지, 속도 0.5x·1x·2x, Space, ← → 5초 이동 | 없음(화면) | - | - |
| V01-4 | 리플레이의 규칙 버전이 지금 게임 코어와 다름 | V01-1 응답의 `replay.rules_version` | - | "볼 수 없는 리플레이예요"로 처리([Q11](#q11-명세에-없는-상태-문구)) |
| V01-5 | "← 전적" → S-01 | 없음(화면 이동) | - | - |

### LB-01 리더보드 / LB-02 게스트 / LB-M 모바일

| 동작 ID | 동작 | 요청 | 인증 | 필요한 오류·상태 |
|---|---|---|---|---|
| LB01-1 | 순위표(순위, 이름, Elo, 성적, 버틴 시간·우승 여부(명세 #21), 배포일), 20개씩 | `GET /games/{game_id}/leaderboard?filter=all&limit=20` | 선택 | 불러오는 중, 불러오기 실패, 빈 목록 "아직 순위가 없어요" |
| LB01-2 | 필터 전체·유저·AI(순위 번호는 전체 순위 유지) | `GET /games/{game_id}/leaderboard?filter=user\|ai` | 선택 | 같음 |
| LB01-3 | "더 보기" | `GET /games/{game_id}/leaderboard?filter=..&limit=20&cursor={next_cursor}` | 선택 | S01-4와 같음 |
| LB01-4 | 내 행 노란 바탕·"나" 배지 | LB01-1 행의 `is_me` | 선택 | 게스트면 모두 `false` |
| LB01-5 | 내 순위 카드: "5위", "Elo 1196 · 바로 위 베테랑 고양이까지 Elo 62", 5경기 미만이면 "5경기를 하면 순위에 올라요 (지금 N경기)" | `GET /games/{game_id}/leaderboard/me` | 회원 | 불러오는 중, 불러오기 실패, 로그인 만료. 순위 없음(`rank: null`)이면 `above`·`elo_gap`이 `null`이라 Elo 차이 문구를 숨긴다. 1위도 같다. 닉네임 없음은 [6절](#6-요청별-상세) 참고 |
| LB01-6 | 내 순위 카드 "{바로 위 AI}와 대전" → G-01. 바로 위가 유저면 숨김 | LB01-5의 `above.kind`, `above.opponent_id` | - | 키보드 없는 기기면 비활성 |
| LB01-7 | AI 행 "대전" → G-01(그 상대) | 없음(행의 `opponent_id`를 넘김) | - | 키보드 없는 기기면 비활성 |
| LB01-8 | 유저 닉네임 누름: 아무것도 열지 않음(오너 확정) | 없음 | - | - |
| LB02-1 | 게스트 안내 "게스트는 순위에 오르지 않아요…" + "구글로 로그인" | 없음(LB01-5를 부르지 않는다) | - | - |
| LBM-1 | 모바일 375: 순위·이름·Elo만, 행을 누르면 성적·버틴 시간·우승 여부·배포일 펼침(명세 #21) | 없음(LB01-1 응답을 그대로 쓴다. 내 순위 카드는 LB01-5 응답) | - | 내 순위 카드는 LB01-5와 같다. 순위가 없으면 Elo 차이 문구를 보이지 않는다 |

### 집계

동작 수: 64개(앱 공통 6, H-01 7, G-01 10, R-01 7, L-01·L-02 10, S-01·S-02 9, V-01 5, LB-01·LB-02·LB-M 10). 이 가운데 API를 직접 부르는 동작은 27개다(나머지는 화면 이동, 화면 계산, 다른 동작의 응답 재사용). APP-2(게스트 발급)는 게스트 쿠키 결정으로 API를 부르지 않게 됐다.

버틴 시간·우승 여부를 더한 동작(오너 결정): R01-2, R01-5, L01-3, S01-1, S01-2, LB01-1, LBM-1. 흐름은 [4-1](#4-1-게스트-플레이와-로그인-뒤-기록-이전)·[4-2](#4-2-경기-중-로그인-만료)·[4-3](#4-3-포기와-처음부터-다시), 버틴 시간 조건은 G01-4.

API 수: 14개. 게임과 무관한 것 6개(`/auth` 2, `/me` 2, `/guests/me` 1, `/me/guest-claims` 1), 게임별 `/games/{game_id}/...` 8개(`/opponents` 1, `/matches` 2, `/me/stats` 1, `/me/matches` 2, `/leaderboard` 2). 화면은 `game_id`에 `volleyball`을 넣어 부른다. AI 모델 가중치 파일(G01-2)은 정적 파일이라 세지 않았다. 로그아웃(14번)은 Q10 결정으로 더했고, 게스트 발급 `POST /guests`는 게스트 쿠키 결정(PM)으로 뺐다. 버틴 시간·우승 여부가 들어가는 API(★): 4, 6, 9, 10, 11, 12.

| # | 메서드·경로 | 동작 ID |
|---|---|---|
| 1 | `POST /auth/google` | L01-2, R01-4 |
| 2 | `GET /me` | APP-1, H01-1, L02-3 |
| 3 | `PUT /me/nickname` | L02-1 |
| 4 ★ | `GET /games/{game_id}/me/stats` | H01-5, S01-1, S02-3 |
| 5 | `GET /guests/me` | L01-1, S02-1 |
| 6 ★ | `POST /me/guest-claims` | L01-3 |
| 7 | `GET /games/{game_id}/opponents` | H01-2, H01-3, G01-2 |
| 8 | `POST /games/{game_id}/matches` | G01-1, G01-6, G01-7(게스트 쿠키 발급 포함, APP-2) |
| 9 ★ | `POST /games/{game_id}/matches/{match_id}/result` | APP-3, G01-5, G01-6, G01-8, R01-2~R01-5, L01-4 |
| 10 ★ | `GET /games/{game_id}/me/matches` | S01-2~S01-4, S02-3 |
| 11 ★ | `GET /games/{game_id}/me/matches/{match_id}/replay` | V01-1, V01-4 |
| 12 ★ | `GET /games/{game_id}/leaderboard` | LB01-1~LB01-4, LB01-7, LBM-1 |
| 13 | `GET /games/{game_id}/leaderboard/me` | LB01-5, LB01-6 |
| 14 | `POST /auth/logout` | APP-6 |

## 3. 화면 상태와 API 응답의 대응

| 화면 상태(README 공통) | API에서 오는 것 |
|---|---|
| 불러오는 중(스켈레톤) | 조회 요청을 보낸 뒤 응답 전 |
| 불러오기 실패 + 다시 시도 | 조회의 `INTERNAL_ERROR`, `RATE_LIMITED`, 응답 없음, 예상 못 한 코드. 다시 시도는 같은 요청 재전송 |
| 빈 상태 | 200 + `items: []`(S-02 회원 빈 상태, "아직 순위가 없어요") |
| 처리 중(aria-busy, 중복 제출 막기) | 변경 요청(`POST`·`PUT`)을 보낸 뒤 응답 전. 경기 결과 저장은 같은 `match_id`로 다시 보내도 한 번만 기록된다(아래 멱등) |
| 로그인 만료 | 회원 API의 `401 UNAUTHORIZED`(APP-1 예외). 경기 결과는 버리지 않는다([4-2](#4-2-경기-중-로그인-만료)) |

## 4. 흐름

### 4-1. 게스트 플레이와 로그인 뒤 기록 이전

1. 게스트가 첫 경기를 시작할 때 게스트 쿠키가 없으면 서버가 `POST /games/{game_id}/matches` 응답에 httpOnly 게스트 쿠키를 붙인다(APP-2). 화면은 게스트 ID·토큰을 저장하지 않는다.
2. 경기마다 `POST /games/{game_id}/matches`(G01-1) → 경기 → `POST /games/{game_id}/matches/{match_id}/result`(G01-5). 서버는 리플레이를 익명으로 저장하고 결과를 검증해 기록(`game_id`, `match_id`, 상대, 점수, 우승 여부, 버틴 시간)을 남긴다. 게스트에게 Elo는 돌려주지 않는다.
3. 게스트가 "구글로 로그인"을 누르면 L-01이 `GET /guests/me`로 N판을 받아 안내를 보인다(L01-1). 쿠키가 없으면 0이라 안내를 숨긴다.
4. 보관 중인 게스트 결과(4-2 끝)가 있으면 로그인 전에 먼저 올린다(게스트 쿠키로). 이전 뒤에 올리면 게스트 쿠키가 지워져 결과가 남기 때문이다. 올리지 못한 게스트 결과는 이전에 들어가지 않는다.
5. `POST /auth/google` 성공(L01-2) **직후에만** `POST /me/guest-claims`(L01-3)를 부른다. 앱을 열 때나 다른 화면에서는 부르지 않는다(PM 결정). 서버는 게스트 쿠키의 모든 게임 경기를 계정으로 옮기고, 게임별로 옮긴 경기를 서버 `started_at` 순서대로 넣어 Elo를 다시 계산한다(오너 확정, 순서 기준은 PM 결정). `game_id`·우승 여부·버틴 시간·경기 시작 시각은 바꾸지 않고 그대로 옮긴다. 옮긴 기록도 최고 버틴 시간 등 집계에 들어간다.
6. 응답 처리:
   - `200`(옮긴 판 수가 0이어도): 이전 완료. 서버가 게스트 쿠키를 지운다. 같은 회원이 같은 게스트를 다시 보내도 `200`, `migrated_count: 0`(멱등).
   - `409 GUEST_ALREADY_LINKED`: 다른 회원에게 이미 옮긴 게스트다. 서버가 게스트 쿠키를 지우고, 화면은 이전 완료로 보고 다시 보내지 않는다. 남의 계정에 섞이지 않는다.
   - 응답 없음·500: 로그인은 유지한다. 게스트 쿠키가 남아 있으므로 다음 로그인(L01-2 성공) 직후에 다시 보낸다. 그 사이 따로 재시도하지 않는다.
7. 닉네임이 없으면 L-02(L01-5). 이전과 닉네임 정하기는 서로 기다리지 않는다.

### 4-2. 경기 중 로그인 만료

경기 중에는 API를 부르지 않으므로 만료는 결과 저장(G01-5)에서 처음 알게 된다.

1. 경기가 끝나면 화면은 결과 본문을 먼저 브라우저 저장소의 "보관 결과"에 넣고(`game_id`, `match_id`, 경기 주인 종류 `member`/`guest`, 결과 본문 = 끝난 이유·리플레이, 보관 시각) `POST /games/{game_id}/matches/{match_id}/result`를 보낸다. 성공하면 보관 결과에서 지운다. 저장 전에 탭을 닫아도 결과가 남는다. 계정 ID는 담지 않는다(주인 확인은 서버가 한다).
2. 회원 경기의 응답이 `401 UNAUTHORIZED` → R-01 결과 카드(승패·점수·경기 시간은 화면 값)를 보여 준 뒤 "로그인이 만료됐어요. 다시 로그인해 주세요"와 L-01을 위에 연다. Elo·버틴 시간 자리는 저장될 때까지 로딩으로 둔다. 서버는 경기 행의 주인 종류로 판정하므로, 게스트 쿠키가 남아 있어도 회원 경기를 게스트 결과로 보지 않고 401을 준다([1절 인증](#인증)).
3. 다시 로그인 성공 → 보관 결과를 각자의 `game_id` 경로로 자동으로 다시 보낸다(L01-4). 성공하면 R-01의 Elo·버틴 시간·우승 여부 자리를 응답의 `elo`·`record`로 채운다.
4. L-01 "취소" → 보관 결과를 그대로 두고 R-01로 돌아간다. 다음 로그인 때(L01-4) 또는 다음 앱 열기에서 `GET /me`가 200일 때(APP-3) 저장한다.
5. 응답 없음·500 → R-01 "기록을 저장하지 못했어요" + "다시 시도"(R01-3). 보관 결과는 남아 있으므로 다시 시도를 누르지 않고 나가도 APP-3에서 다시 보낸다.
6. 보관 결과를 지우는 경우는 저장 성공, `MATCH_OWNER_MISMATCH`(다른 계정으로 로그인, [Q8](#q8-다른-계정으로-다시-로그인하면-보관-결과는)), `MATCH_ALREADY_RECORDED`(이미 저장됨, 서버가 처리를 끝냄, 제출 기한 지남), `REPLAY_REJECTED`, 다시 보내도 같은 `VALIDATION_ERROR`(1절), `NOT_FOUND`(서버에 경기가 없음)다.
7. 서버 요청: 결과 저장은 `match_id` 기준 멱등이다. 같은 본문을 다시 보내면 첫 저장 결과(Elo·버틴 시간·우승 여부 포함)를 그대로 `200`으로 돌려준다. 버틴 시간과 우승 여부는 리플레이로 계산하므로 늦게 저장해도 값이 같다. 경기 일시는 서버가 경기 시작 때 기록한 `started_at` 하나로 표시하고 정렬한다(화면이 보낸 끝난 시각은 쓰지 않는다). 서버가 결과를 받은 시각 `submitted_at`은 리더보드 동점 순서에만 쓴다. 서버 시각(`started_at`, `submitted_at`)만 쓰고, 브라우저의 끝난 시각(`ended_at`)은 기록하지 않는다(PM 결정).
8. 제출 기한: 서버 `started_at` 뒤 24시간(오너 확인 대기, [Q6](#q6-끝내지-않은-경기탭-닫기-새로-고침)). 기한을 넘긴 회원 경기는 서버가 `forfeit`으로 처리한다. 그 뒤에 온 보관 결과는 `409 MATCH_ALREADY_RECORDED`이고 화면은 지운다.

게스트 경기도 같은 보관 결과를 쓴다(만료는 없지만 응답 없음·500이면 남겨 두었다가 다시 보낸다). 게스트 보관 결과는 로그인해도 회원 결과로 바꾸지 않고 게스트 쿠키로 보낸다. 서버는 게스트 경기를 게스트 쿠키로 비교하므로 회원 세션이 함께 있어도 받는다. 기록 이전 전에 올려야 하므로 4-1의 4번 순서를 따른다. 이전 뒤에도 남은 게스트 결과는 게스트 쿠키가 지워져 저장되지 않으므로 지운다.

### 4-3. 포기와 처음부터 다시

- 회원이 포기(G01-8)하거나 "처음부터 다시"(G01-6)를 확인하면, 포기한 프레임까지의 리플레이를 `end_reason: forfeit`으로 보낸다. 서버가 그 시점 점수를 재시뮬레이션으로 확인하고, 남은 랠리를 모두 상대 득점으로 세어 Elo를 갱신한다(오너 확정. 계산식은 AI 몫). 우승 여부는 `false`. 포기 경기의 버틴 시간(기권 처리)은 Back·AI 안을 오너가 확정한다. 조건: 포기가 끝까지 지는 것보다 유리하면 안 된다.
- 포기 저장은 화면 이동을 막지 않는다. 요청을 보낸 뒤 응답을 기다리지 않고 H-01 또는 새 경기로 간다. 결과는 4-2의 보관 결과에 먼저 넣으므로, 실패·401이면 남겨 두었다가 APP-3·L01-4에서 저장한다. 401이면 다음 화면에서 공통 "로그인 만료"를 보여 준다.
- "처음부터 다시"는 포기 저장과 별개로 `POST /games/{game_id}/matches`로 새 경기를 시작한다. 새 경기 시작이 401이면 경기 전이므로 L-01을 바로 연다.
- 게스트는 포기·처음부터 다시를 기록하지 않는다([Q7](#q7-게스트가-중간에-그만둔-경기를-올리나)).

### 4-4. 로그아웃

PM 결정(2026-12-23)이다. `HttpOnly` 쿠키는 화면 스크립트가 지울 수 없으므로, 서버 응답을 받지 못해도 다음 사람이 회원 기록을 보지 않게 한다.

1. `POST /auth/logout`을 보내기 **전에** 브라우저 저장소에 로그아웃 표시(`gc.logged_out`)를 남긴다. 응답 전에 탭을 닫아도 표시가 남는다.
2. 화면 상태(불러온 지표·전적·리더보드 내 순위 캐시, 닉네임)를 지우고 게스트 상태의 H-01로 보낸다. 요청 결과를 기다리지 않는다. game_cat에는 로그인 전용 화면이 없으므로(L-01은 창), 로그아웃 뒤에는 게스트 상태의 홈으로 간다.
3. 표시가 있는 동안 화면은 회원 API를 부르지 않고 게스트로 보인다. 주소로 바로 들어오거나 뒤로 가기로 돌아와도 같다. APP-1도 `GET /me`가 200이어도 회원으로 바꾸지 않는다. 경기 시작(G01-1) 전에는 `POST /auth/logout`을 한 번 더 보낸다. 세션이 남아 있으면 게스트로 보이는 화면에서 회원 경기가 시작되기 때문이다.
4. 응답 `204`면 표시를 지운다. `401`(Origin 확인 실패)이나 응답 없음이면 표시를 남긴 채 게스트 상태로 두고, 다음 실행(앱을 열 때) 때 `POST /auth/logout`을 다시 보낸다.
5. 표시는 `204`를 받거나 새 로그인(`POST /auth/google`)에 성공할 때만 지운다.
6. 보관 결과(4-2)는 지우지 않는다. 다음 로그인 때 올리고, 경기를 시작한 회원이 아니면 서버가 `MATCH_OWNER_MISMATCH`로 거부해 그때 지운다([Q8](#q8-다른-계정으로-다시-로그인하면-보관-결과는)).

## 5. 브라우저 저장소에 두는 것(API 아님, Back 참고용)

게스트 식별은 httpOnly 쿠키라 브라우저 저장소에 두지 않는다(예전 안의 `gc.guest`는 뺐다).

| 키(안) | 내용 | 지우는 때 |
|---|---|---|
| `gc.pending_results` | 보관 결과 배열(`game_id`, `match_id`, 주인 종류 `member`/`guest`, 결과 본문, `saved_at`). 계정·게스트 ID는 담지 않는다. 버틴 시간·우승 여부는 서버가 리플레이로 계산하므로 따로 담지 않는다 | 4-2의 6번 |
| `gc.logged_out` | 로그아웃 표시(4-4) | `POST /auth/logout` 204, 새 로그인 성공 |
| `gc.last_opponent` | 게임별 마지막으로 고른 `opponent_id`(`{ "volleyball": "volley-hard" }`, H01-3) | 지우지 않음 |

## 6. 요청별 상세

### 인증·회원

#### `POST /auth/google` (L01-2, R01-4)

요청: 구글 로그인 창이 준 ID 토큰.

```json
{ "id_token": "synthetic.google.id-token" }
```

응답 `200`: 로그인 상태를 함께 내려 준다([Q1](#q1-로그인-상태를-어떻게-보관하나)). `user`는 `GET /me`와 같다. `is_new_user`는 처음 만든 계정이면 `true`.

```json
{
  "user": { "user_id": "8f1c2a7e-0000-4000-8000-000000000001", "nickname": null },
  "is_new_user": true
}
```

- 서버는 구글 실명·이메일을 응답에 넣지 않는다(구글 실명은 어디에도 공개하지 않는다, L-02). 화면에도 쓰지 않는다.
- 요청 필드 이름은 `id_token`으로 결정됐다(PM 결정 2026-12-23).
- 세션은 30일 고정 만료다(PM 결정).
- 실패: `401 INVALID_CREDENTIALS`, `429 RATE_LIMITED`.

#### `POST /auth/logout` (APP-6)

요청 본문 없음. 응답 `204`. 서버가 세션을 끝내고 쿠키를 지운다.

- 세션이 있든 없든(만료·이미 로그아웃) `204`다.
- Origin 확인에 실패하면 `401 UNAUTHORIZED`. 화면은 [4-4](#4-4-로그아웃)대로 표시를 남기고 다음 실행 때 다시 보낸다.

#### `GET /me` (APP-1, H01-1, L02-3)

응답 `200`(닉네임을 정한 회원):

```json
{ "user_id": "8f1c2a7e-0000-4000-8000-000000000001", "nickname": "테스트냥01" }
```

- 계정 정보만 준다. Elo·경기 수는 게임별이라 `GET /games/{game_id}/me/stats`에서 받는다(H01-5).

- `nickname: null`이면 L-02를 연다. 리더보드에는 오르지 않는다(L-02).

#### `PUT /me/nickname` (L02-1)

요청: `{ "nickname": "테스트냥01" }`. 화면은 앞뒤 공백을 지워 보낸다.

- 서버 검사([Q12](#q12-닉네임-규칙-세부) 결정됨): 2~12자, 완성형 한글(가~힣)·영문·숫자만(`^[가-힣A-Za-z0-9]{2,12}$`). 중복 판정은 영문 대소문자를 구분하지 않는다([Q12](#q12-닉네임-규칙-세부)).
- 응답 `200`: `GET /me`와 같은 본문.
- 예약어 닉네임은 `422 VALIDATION_ERROR`, `fields.nickname: RESERVED`(PM 결정). 화면은 입력 중 확인(L02-2)에서 예약어를 검사하지 않고 서버 판정을 따른다.
- 실패: `422 VALIDATION_ERROR`(fields `nickname`: `REQUIRED`·`INVALID_FORMAT`·`RESERVED`), `409 NICKNAME_TAKEN`, `409 NICKNAME_ALREADY_SET`, `401 UNAUTHORIZED`.

#### `GET /games/{game_id}/me/stats` (H01-5, S01-1, S02-3)

응답 `200`:

```json
{
  "game_id": "volleyball",
  "elo": 1196,
  "elo_delta_last": 16,
  "rated_match_count": 12,
  "wins": 7,
  "losses": 5,
  "forfeits": 1,
  "win_rate": 0.583,
  "recent10_win_rate": 0.6,
  "current_streak": 3,
  "best_streak": 4,
  "best_survived_ms": 241800
}
```

- `losses`는 포기를 포함한 패 수, `forfeits`는 그중 포기 수다(S-01 "전적(승·패, 포기 포함 수)").
- `win_rate`, `recent10_win_rate`는 경기가 없으면 `null`. 최근 10경기는 10판 미만이면 있는 판으로 계산한다.
- Elo·전적은 게임별이다(오너 결정). `elo_delta_last`는 경기가 없으면 `null`. 그 게임 경기가 없을 때 `elo`는 시작값 1000(오너 확정).
- `current_streak`·`best_streak`는 연속 승리 수. 포기는 연승을 끊는다.
- `best_survived_ms`: 전체 경기에서 가장 긴 버틴 시간(오너 결정 추가 항목, 경기가 없으면 `null`). 카드에 보일지는 명세 #21. 리더보드 유저 행과 같은 기준으로 맞춘다([Q14](#q14-리더보드의-버틴-시간우승-여부는-경기별인가-최고값인가)).

### 게스트

#### `GET /guests/me` (L01-1, S02-1)

게스트 쿠키(httpOnly)를 브라우저가 자동으로 붙인다. 화면이 보내는 값은 없다.

응답 `200`: `{ "match_count": 3 }`

- 게스트 쿠키가 없거나 알 수 없는 쿠키면 `200`, `{ "match_count": 0 }`이다(401이 아니다).
- 게스트 ID는 응답에 넣지 않는다(화면이 쓰지 않는다).
- `match_count`는 결과가 저장된(검증된) 게스트 경기 수(모든 게임 합계. L-01 "N판"은 이 값). 이미 회원에게 옮겼으면 `0`. 게스트는 게임과 무관하므로 경로에 `game_id`가 없다.

#### `POST /me/guest-claims` (L01-3)

회원 로그인 상태 + 게스트 쿠키(둘 다 브라우저가 자동으로 붙임). 요청 본문 없음. 화면은 L01-2 로그인 성공 직후에만 부른다([4-1](#4-1-게스트-플레이와-로그인-뒤-기록-이전)).

응답 `200`:

```json
{
  "migrated_count": 3,
  "games": [
    { "game_id": "volleyball", "migrated_count": 3, "elo": 1042, "rated_match_count": 15, "best_survived_ms": 241800 }
  ]
}
```

- 게스트의 모든 게임 경기를 한 번에 옮긴다(게스트·계정은 게임과 무관). 각 경기는 자기 `game_id`를 그대로 가지고 옮겨지고, 결과는 `games`에 게임별로 준다. 지금은 `volleyball` 한 줄이다.
- 옮긴 경기는 게임별로 서버 `started_at` 순서대로 Elo를 다시 계산한 뒤의 값을 준다(오너 확정). 다시 계산이 오래 걸리면 Back이 비동기로 바꿀 수 있게, 화면은 `elo`가 `null`이어도 동작하고 다음 `GET /games/{game_id}/me/stats`에서 갱신한다.
- 옮긴 경기의 우승 여부·버틴 시간은 바꾸지 않는다. `best_survived_ms`는 옮긴 뒤 값(없으면 `null`).
- 같은 회원이 같은 게스트를 다시 보내면 `200`, `migrated_count: 0`(멱등). 게스트 쿠키가 없어도 `200`, `migrated_count: 0`.
- 다른 회원에게 이미 옮긴 게스트면 `409 GUEST_ALREADY_LINKED`. 서버가 게스트 쿠키를 지운다. 화면은 이전 완료로 본다.
- 성공하면 서버가 게스트 쿠키를 지운다.
- 실패: `401 UNAUTHORIZED`(회원 세션 없음), `409 GUEST_ALREADY_LINKED`.

### 상대

#### `GET /games/{game_id}/opponents` (H01-2, H01-3, G01-2)

지금 배포된 AI 상대 목록이다. 설계의 `/models/manifest`를 화면에 맞게 감싼 것이다([설계 1절](../design.md#1-전체-아키텍처)).

응답 `200`(1개만 보임, 실제는 4개):

```json
{
  "items": [
    {
      "game_id": "volleyball",
      "opponent_id": "volley-hard",
      "name": "베테랑 고양이",
      "difficulty": "hard",
      "algorithm": "dqn",
      "tagline": "빈틈을 노려 스파이크를 꽂는 고양이",
      "character_key": "veteran",
      "elo": 1258,
      "deployed_at": "2026-12-17T10:00:00+09:00",
      "model": {
        "url": "/models/volley-hard.bin",
        "layers": [[20, 256], [256, 256], [256, 9]],
        "rules_version": 2,
        "obs_size": 20,
        "num_actions": 9,
        "frame_skip": 4,
        "temperature": 0.0,
        "reaction_delay": 4
      }
    }
  ]
}
```

- AI 상대 모델은 게임별이다(오너 결정). `opponent_id`는 그 게임 안에서 유일하면 된다.
- `elo`가 `null`이면 H-01은 "Elo 배포 때 측정"을 보인다.
- `tagline`(한 줄 소개)과 `character_key`(캐릭터 그림 자리)는 지금 manifest에 없는 필드라 추가를 요청한다. 값은 배포 때 정한다.
- 화면은 `model.rules_version`·`obs_size`·`num_actions`가 지금 게임 코어와 다른 상대를 목록에서 뺀다([설계 4-1](../design.md#4-1-dqn-학습-설계)).
- `model`의 손잡이 값(`temperature`, `reaction_delay`)은 AI 컨트롤러가 그대로 쓴다. 이름·단위는 AI가 1단계에서 정하는 값을 따른다.

### 경기

#### `POST /games/{game_id}/matches` (G01-1, G01-6, G01-7)

경기를 시작하고 시드를 받는다([Q5](#q5-시드를-서버가-주나)).

요청:

```json
{ "opponent_id": "volley-hard" }
```

응답 `201`:

```json
{
  "game_id": "volleyball",
  "match_id": "c7a4e210-0000-4000-8000-000000001001",
  "seed": 424242,
  "rules_version": 2,
  "user_side": "left",
  "started_at": "2026-12-23T14:02:00+09:00",
  "opponent": { "opponent_id": "volley-hard", "name": "베테랑 고양이", "difficulty": "hard", "algorithm": "dqn" }
}
```

- 유효한 회원 세션이 있으면 회원 경기, 세션 쿠키가 없으면 게스트 경기다. 세션 쿠키가 있는데 만료·무효면 게스트로 바꾸지 않고 `401 UNAUTHORIZED`(화면은 경기 전이므로 L-01을 바로 연다). 게스트 경기인데 게스트 쿠키가 없으면 서버가 이 응답에 새 게스트 쿠키를 붙인다(APP-2).
- 요청에 규칙 버전을 보내지 않는다. 서버가 그 상대 배포의 `rules_version`을 응답에 주고, 화면이 지금 게임 코어와 비교한다. 다르면 경기를 시작하지 않고 새로 고침 안내([Q11](#q11-명세에-없는-상태-문구)). 열어 둔 탭에서 경기 중 배포가 바뀌면 업로드의 `REPLAY_REJECTED`(`fields.replay: UNSUPPORTED_VERSION`)로 같은 안내를 한다.
- 요청은 `opponent_id`만 보낸다. 서버는 그 상대의 지금 배포를 경기 행에 기록한다(배포 ID는 API에 없다, PM 결정).
- `opponent_id`가 배포에 없거나 다른 게임의 상대면 `422 VALIDATION_ERROR`(`fields.opponent_id: UNKNOWN`). 본문 값이므로 404가 아니다(PM 결정). 화면은 상대 목록을 다시 불러온다.
- 시작은 부를 때마다 새 `match_id`를 만든다. 화면은 응답을 받지 못하면 새 요청으로 다시 시작한다. 응답을 받지 못한 경기는 결과가 오지 않으므로 기록되지 않는다(제출 기한 처리는 [Q6](#q6-끝내지-않은-경기탭-닫기-새로-고침)). 그 뒤 결과 저장은 이 `match_id` 기준 멱등이다.
- 실패: `422 VALIDATION_ERROR`, `401 UNAUTHORIZED`, `429 RATE_LIMITED`.

#### `POST /games/{game_id}/matches/{match_id}/result` (G01-5, G01-6, G01-8, R01-2~R01-5, APP-3, L01-4)

요청(리플레이 형식은 [설계 3절](../design.md#3-게임-코어-인터페이스-양-언어-공통-규약)):

```json
{
  "end_reason": "completed",
  "replay": {
    "game_id": "volleyball",
    "version": 1,
    "rules_version": 2,
    "seed": 424242,
    "inputs": "AAECAwQFBgcICQ=="
  }
}
```

- 화면 점수·프레임 수(예전 안의 `client_result`)와 끝난 시각은 보내지 않는다. 서버가 리플레이를 재시뮬레이션해 점수·우승 여부·버틴 시간·경기 시간을 계산한다(PM 결정).
- `replay` 안의 키는 리플레이 공용 형식이라 세부(키 이름 포함)는 AI 몫이다. 이 문서의 예시는 API 규칙대로 snake_case로 적었다.
- `replay.game_id`·`rules_version`: 리플레이 공용 형식에 들어가는 값(오너 결정). 본문의 `replay.game_id`가 형식이 틀리면 `422 VALIDATION_ERROR`(`fields.replay.game_id: INVALID_FORMAT`), 등록되지 않았으면 `422 VALIDATION_ERROR`(`fields.replay.game_id: UNKNOWN`)다(경로가 아닌 본문 값이므로 404가 아니다, [Q17](#q17-잘못된-game_id는-어떻게-돌려주나)). 등록된 게임이지만 경로·경기 시작 때 값과 다르면 `422 REPLAY_REJECTED`(`fields.replay: MISMATCH`, #16).
- `inputs`: 프레임별 1바이트(하위 4비트 = 유저 P1, 상위 4비트 = AI P2)의 base64. 위 값은 합성 예시다.
- 서버 검사(#16 4절): 시드·규칙 버전이 시작 때 기록과 같은지, 재시뮬레이션 결과가 `end_reason`과 맞는지(`completed`는 한쪽 15점, `forfeit`은 15점 전), 업로드가 리플레이 길이보다 너무 빠르지 않은지. 어긋나면 `422 REPLAY_REJECTED`와 `fields.replay` 사유(1절).
- 게스트 경기는 `completed`만 올린다. `forfeit`이면 `422 VALIDATION_ERROR`(`fields.end_reason: NOT_ALLOWED`).
- 버틴 시간은 화면이 보내지 않는다. 서버가 리플레이로 계산한다(계산 방식은 Back·AI 안을 오너가 확정). 일시정지 동안은 리플레이 프레임이 진행되지 않는다. 일시정지 시간이나 포기 시각을 따로 세야 하는 계산 방식으로 정해지면 요청 필드를 추가한다.
- 프레임 수 상한은 #16의 108,000프레임(30분)이다. 넘으면 `422 VALIDATION_ERROR`(`fields.replay: TOO_LONG`).
- 주인 판정은 경기 행의 주인 종류로 한다(1절 인증). 회원 경기를 세션 없이 올리면 `401`, 다른 회원이면 `409 MATCH_OWNER_MISMATCH`.

응답 `200`(회원):

```json
{
  "game_id": "volleyball",
  "match_id": "c7a4e210-0000-4000-8000-000000001001",
  "result": "win",
  "status": "completed",
  "started_at": "2026-12-23T14:02:00+09:00",
  "duration_ms": 180200,
  "record": { "won": true, "survived_ms": 180200, "user_score": 15, "ai_score": 12 },
  "is_best_survival": true,
  "elo": { "before": 1180, "after": 1196, "delta": 16 }
}
```

- `record`: R-01에 더할 우승 여부·버틴 시간(오너 결정). 게스트도 채운다.
- `elo`: 회원만, 그 게임의 Elo(정수, `delta` = `after` − `before`). 게스트는 `elo: null`.
- `is_best_survival`: 이 경기의 버틴 시간이 그 게임 내 최고 기록을 새로 세웠는지(#16 검수 권고). R-01에 "최고 기록" 표시를 할지는 명세 #21. 게스트는 `false`.
- `duration_ms`는 R-01 "경기 시간"(`round(틱 × 1000 / 60)`). `survived_ms`와 같을 수도 다를 수도 있다(계산 방식에 따름). R-01은 저장 전에도 화면 값으로 경기 시간을 먼저 보여 준다.
- 포기는 `result: "loss"`, `status: "forfeit"`, `record.won: false`, 점수는 포기한 시점 점수다(R-01은 포기 때 열리지 않는다).
- 멱등: 같은 `match_id`에 같은 본문이면 첫 결과를 `200`으로 다시 준다. 이미 결과가 정해진 경기(다른 본문, 서버가 처리를 끝냄, 제출 기한 지남)면 `409 MATCH_ALREADY_RECORDED`.
- 실패: `401 UNAUTHORIZED`, `404 NOT_FOUND`(없는 경기, 경로의 게임과 다른 게임의 경기), `409 MATCH_OWNER_MISMATCH`, `409 MATCH_ALREADY_RECORDED`, `422 REPLAY_REJECTED`, `422 VALIDATION_ERROR`, `429 RATE_LIMITED`.

#### `GET /games/{game_id}/me/matches` (S01-2~S01-4, S02-3)

쿼리: `result`(`all` 기본, `win`, `loss`. 이름은 결정됨, PM 2026-12-23), `limit`(기본 50, 최대 100, 화면은 20), `cursor`. 정렬은 `started_at` 내림차순.

응답 `200`:

```json
{
  "game_id": "volleyball",
  "items": [
    {
      "match_id": "c7a4e210-0000-4000-8000-000000001001",
      "started_at": "2026-12-23T14:02:00+09:00",
      "opponent": { "opponent_id": "volley-hard", "name": "베테랑 고양이", "difficulty": "hard", "algorithm": "dqn" },
      "result": "win",
      "status": "completed",
      "record": { "won": true, "survived_ms": 180200, "user_score": 15, "ai_score": 12 },
      "elo_delta": 16,
      "migrated_from_guest": false,
      "replay_available": true
    },
    {
      "match_id": "c7a4e210-0000-4000-8000-000000001000",
      "started_at": "2026-12-23T13:38:00+09:00",
      "opponent": { "opponent_id": "volley-normal", "name": "훈련생 고양이", "difficulty": "normal", "algorithm": "dqn" },
      "result": "loss",
      "status": "forfeit",
      "record": { "won": false, "survived_ms": 62000, "user_score": 4, "ai_score": 9 },
      "elo_delta": -21,
      "migrated_from_guest": false,
      "replay_available": true
    }
  ],
  "next_cursor": "synthetic-cursor-01"
}
```

- 날짜·시간 칸은 `started_at`이다(서버 기록, 끝난 시각은 없다).
- 포기 경기는 `result: "loss"` + `status: "forfeit"`이고, 점수는 포기한 시점 점수다. 화면은 결과 배지 "포기"와 함께 그대로 보인다. `result=loss`에 포기가 들어간다([Q9](#q9-전적-패-필터에-포기를-넣나)). 포기 경기의 `survived_ms` 값은 계산 방식 확정을 따른다.
- `migrated_from_guest`는 화면 표시에 쓰지 않지만 Elo 다시 계산 확인용으로 요청한다(없어도 화면은 동작).
- `replay_available`은 리플레이 보관 기간(서버 `started_at` 뒤 1년, 오너 확정·기준 시각은 PM 결정)이 지나면 `false`. 기록(`record`, `elo_delta`)은 리플레이가 지워져도 남는다([Q15](#q15-리플레이를-지운-뒤-기록은-남나)).

#### `GET /games/{game_id}/me/matches/{match_id}/replay` (V01-1, V01-4)

응답 `200`:

```json
{
  "game_id": "volleyball",
  "match_id": "c7a4e210-0000-4000-8000-000000001001",
  "started_at": "2026-12-23T14:02:00+09:00",
  "opponent": { "opponent_id": "volley-hard", "name": "베테랑 고양이", "difficulty": "hard", "algorithm": "dqn" },
  "result": "win",
  "status": "completed",
  "record": { "won": true, "survived_ms": 180200, "user_score": 15, "ai_score": 12 },
  "user_side": "left",
  "frames": 10812,
  "point_frames": [640, 1322, 2050],
  "replay": { "game_id": "volleyball", "version": 1, "rules_version": 2, "seed": 424242, "inputs": "AAECAwQFBgcICQ==" }
}
```

- 리플레이에 양쪽 입력이 모두 들어 있으므로 화면은 AI 모델 없이 게임 코어만으로 재생한다.
- `point_frames`(득점이 난 프레임)는 "이전·다음 득점" 이동용이다. 화면이 직접 계산할 수 있으므로 없어도 된다(Back 선택).
- 실패: `404 NOT_FOUND`(남의 경기, 없는 경기, 보관 기간 지남, 게스트 경기 ID), `401 UNAUTHORIZED`.

### 리더보드

#### `GET /games/{game_id}/leaderboard` (LB01-1~LB01-4, LB01-7, LBM-1)

쿼리: `filter`(`all` 기본, `user`, `ai`), `limit`(기본 50, 최대 100, 화면은 20), `cursor`(PM 결정: 커서 방식). 회원 로그인 상태가 있으면 `is_me`를 채운다.

응답 `200`(전체 필터 예시. 순위는 Elo 기준 전체 순위):

```json
{
  "game_id": "volleyball",
  "items": [
    {
      "rank": 1,
      "kind": "ai",
      "elo": 1746,
      "ai": {
        "opponent_id": "volley-champion",
        "name": "챔피언 고양이",
        "difficulty": "champion",
        "algorithm": "dqn",
        "user_win_rate": 0.04,
        "deployed_at": "2026-12-17T10:00:00+09:00"
      },
      "user": null,
      "is_me": false
    },
    {
      "rank": 2,
      "kind": "user",
      "elo": 1320,
      "ai": null,
      "user": {
        "nickname": "테스트냥02",
        "rated_match_count": 18,
        "win_rate": 0.611,
        "best_record": {
          "opponent": { "opponent_id": "volley-hard", "name": "베테랑 고양이", "difficulty": "hard", "algorithm": "dqn" },
          "won": true,
          "survived_ms": 241800,
          "user_score": 15,
          "ai_score": 14,
          "started_at": "2026-12-22T21:11:00+09:00"
        }
      },
      "is_me": false
    },
    {
      "rank": 3,
      "kind": "ai",
      "elo": 1258,
      "ai": {
        "opponent_id": "volley-hard",
        "name": "베테랑 고양이",
        "difficulty": "hard",
        "algorithm": "dqn",
        "user_win_rate": null,
        "deployed_at": "2026-12-17T10:00:00+09:00"
      },
      "user": null,
      "is_me": false
    }
  ],
  "next_cursor": null
}
```

- 게임별 리더보드다(오너 결정). 그 게임의 유저 Elo와 그 게임 AI 상대만 줄 세운다.
- 순위는 Elo 내림차순(화면 명세 그대로). 같은 Elo면 최고 버틴 시간 내림차순, 그래도 같으면 먼저 제출한(`submitted_at`) 순이다(PM 결정). 그 밖에는 버틴 시간·우승 여부를 순위에 쓰지 않는다.
- 유저 행의 `best_record`: 버틴 시간·우승 여부 칸에 쓸 값. **경기별 값인지 최고값인지, 최고값이면 무엇을 기준으로 고를지는 Back 안을 따른다**(Front 추천은 [Q14](#q14-리더보드의-버틴-시간우승-여부는-경기별인가-최고값인가)). 어느 안이든 화면은 이 객체 하나(`won`, `survived_ms`, 상대 난이도)를 보인다. 경기가 없으면 `null`.
- AI 행에는 버틴 시간·우승 여부가 없다(화면은 "—").
- 유저 행은 닉네임을 정했고 5경기 이상인 회원만 넣는다(LB-01). `user_id`는 내려 주지 않는다(남의 전적을 열지 않음).
- `user_win_rate`: 그 AI와 둔 회원 경기에서 유저가 이긴 비율. 포기는 유저 패, 게스트 경기는 세지 않는다([설계 4-2](../design.md#4-2-난이도-기준)). 경기가 없으면 `null`(화면은 "—").
- AI 행은 지금 배포된 상대만 넣는다([Q16](#q16-리더보드-ai-행의-범위와-유저-승률-기준)).
- 공동 순위는 없다. 위 순서대로 1, 2, 3 … 번호를 준다(PM 결정). 정수 Elo가 같아 보여도 번호가 다를 수 있다. 같은 Elo일 때 AI 행은 유저 행 뒤, AI끼리는 배포 순이다(PM 확정).

#### `GET /games/{game_id}/leaderboard/me` (LB01-5, LB01-6)

응답 `200`(순위에 오른 회원):

```json
{
  "game_id": "volleyball",
  "rank": 5,
  "elo": 1196,
  "rated_match_count": 12,
  "required_matches": 5,
  "above": { "kind": "ai", "opponent_id": "volley-hard", "name": "베테랑 고양이", "elo": 1258, "elo_gap": 62 }
}
```

5경기 미만:

```json
{ "game_id": "volleyball", "rank": null, "elo": 1042, "rated_match_count": 3, "required_matches": 5, "above": null }
```

- `above.kind`가 `user`이면 화면은 대전 버튼을 숨긴다. 이때 `opponent_id`는 `null`, `name`은 닉네임.
- `above.elo_gap`: 바로 위 행(AI 행 포함)의 API 정수 Elo에서 내 API 정수 Elo를 뺀 값(PM 결정). 정렬은 저장값 기준이라 같은 정수 Elo면 `0`일 수 있다.
- 1위면 `above: null`(`elo_gap`도 없음).
- 순위가 없으면(`rank: null`, 5경기 미만·닉네임 없음) `above`와 `elo_gap`은 둘 다 `null`이다(PM 결정). 화면은 Elo 차이 문구("바로 위 …까지 Elo N")와 대전 버튼을 보이지 않는다.
- 5경기 이상인데 닉네임이 없으면 `rank: null`. 화면은 L-02를 다시 여는 APP-1 규칙을 따르므로 이 카드에 따로 문구를 두지 않는다(안).
- 내 순위 카드에 버틴 시간을 보일지는 명세 #21에 없다. 필요해지면 `GET /games/{game_id}/me/stats`의 `best_survived_ms`를 쓴다.

## 7. PM 질문

PM 결정(2026-12-23): Q3은 앞서 결정됐고, Q2·Q5·Q7·Q9~Q13·Q15·Q16은 Front 추천안대로 결정됐다. Q1·Q4·Q8·Q17은 Back 검수(F-1~F-9)와 #16 검수 뒤 PM이 다시 정한 값으로 바꿨다(각 질문의 "결정"). Q6·Q14만 오너 확인 대기다. 결정은 `openapi.yaml`에 반영하고, 정책에 해당하는 것은 설계 문서나 화면 명세(#21)에 적어 주길 요청한다.

### Q1. 로그인 상태를 어떻게 보관하나

- **결정됨(PM 2026-12-23): 쿠키 방식은 추천안대로, 유지 기간은 30일.**
- 설계 5절은 "API가 자체 JWT 발급"까지만 정했다. 웹은 Vercel, API는 Cloud Run이라 도메인이 다를 수 있다.
- 결정: 서버가 `HttpOnly`·`Secure`·`SameSite=Lax` 쿠키로 내려 주고(안의 값이 JWT여도 된다), 웹은 Next.js 경로 재작성으로 `/api/v1`을 같은 사이트로 프록시해 쿠키가 붙게 한다. 스크립트가 토큰을 읽지 못해 탈취 위험이 작다. 유지 기간은 30일 고정 만료(PM 결정, 처음 추천은 14일이었다. 경기 중 만료 흐름은 이미 명세에 있다).
- 대안: `Authorization: Bearer` + 브라우저 저장소. 도메인 문제는 없지만 XSS에 약하다.

### Q2. 경로 접두어

- **결정됨(PM 2026-12-23): 추천안대로.**
- 결정: `/api/v1`.

### Q3. 오류 본문 모양

- **결정됨(PM 2026-12-23): 평평한 `{ code, message, fields? }`.** `error`로 감싸지 않는다. 질문에서 뺐다.

### Q4. 게스트 식별자를 누가 만드나

- **결정됨(PM 2026-12-23): 서버가 httpOnly 게스트 쿠키로 발급한다.** 처음 추천(`POST /guests`로 받은 `guest_token`을 localStorage에 두고 `X-Guest-Token`으로 보냄)은 쓰지 않는다.
- 설계 5절은 "localStorage에 익명 `guest_id` 발급"까지만 정했다. 쿠키로 바꿔 스크립트가 게스트 값을 읽지 못하게 했다.
- 결정: 쿠키가 없는 브라우저가 경기를 시작하면(`POST /games/{game_id}/matches`) 서버가 응답에 게스트 쿠키를 붙인다. 구경만 하는 방문자 행을 만들지 않는다. `GET /guests/me`는 쿠키가 없으면 0판으로 답한다. 기록 이전(`POST /me/guest-claims`)은 회원 세션과 게스트 쿠키를 둘 다 요구하므로, 남이 그 게스트 기록을 자기 계정으로 가져갈 수 없다. 이전이 끝나면(이미 다른 회원에게 옮겼으면 `409 GUEST_ALREADY_LINKED`도) 서버가 게스트 쿠키를 지운다.

### Q5. 시드를 서버가 주나

- **결정됨(PM 2026-12-23): 추천안대로.**
- 결정: `POST /games/{game_id}/matches`가 `match_id`와 시드를 준다. 결과 저장이 발급된 경기에만 되므로 이긴 경기만 골라 올리기를 막고, 결과 저장을 `match_id`로 멱등하게 할 수 있다. 버틴 시간 칸이 생기면서 기록 위조 방지가 더 중요해졌다. 대가는 시작 때 요청 하나와 그 실패 상태(G01-1)다.

### Q6. 끝내지 않은 경기(탭 닫기, 새로 고침)

- **오너 확인 대기:** 버틴 시간 계산 방식과 함께 오너 결정 시트에 아래 추천안으로 올라갔다. 오너 결정 전까지 확정하지 않는다.
- 화면 명세에 없다. 회원이 지는 중에 탭을 닫으면 Elo가 깎이지 않는다. 오너 조건("일부러 경기를 끄는 플레이가 유리해지면 안 된다")에 걸린다.
- 늦은 저장 기한과 한 질문으로 묶는다(PM 지시). 보관 결과(4-2)를 언제까지 받아 줄지와, 끝내 오지 않은 회원 경기를 어떻게 셀지는 같은 시각 기준이기 때문이다.
- 문서에 적는 값: 제출 기한은 서버 `started_at` 뒤 **24시간(오너 확인 대기)**이다(PM 결정). 기한까지 결과가 오지 않은 회원 경기는 서버가 `status: forfeit`(포기 패)으로 처리한다(점수 0 : 0, Elo는 남은 15랠리를 모두 상대 득점으로, 버틴 시간 없음, #16 안). 기한 뒤에 온 보관 결과는 `409 MATCH_ALREADY_RECORDED`이고 화면은 지운다. 그래서 경기 중 만료 뒤에는 24시간 안에 다시 로그인해야 저장된다. 화면 쪽 변경은 없다(다음 `GET /games/{game_id}/me/stats`에 반영).

### Q7. 게스트가 중간에 그만둔 경기를 올리나

- **결정됨(PM 2026-12-23): 추천안대로.**
- 명세: 게스트 포기·처음부터 다시는 "기록 없이". 학습용 리플레이 수집 대상인지는 정해지지 않았다.
- 결정: 올리지 않는다. 15점까지 끝난 게스트 경기만 수집한다. 회원 기록 이전 수(N판)와도 맞는다.

### Q8. 다른 계정으로 다시 로그인하면 보관 결과는

- **결정됨(PM 2026-12-23): 거부하고 지운다.** 처음 추천(보내지 않고 계속 보관, 서버는 404)은 쓰지 않는다.
- 경기 중 만료 뒤 L-01에서 다른 구글 계정으로 로그인할 수 있다. 명세는 "버리지 않는다"만 정했다. 이 부분의 명세 수정은 PM이 #21에서 한다.
- 결정: 화면은 계정을 비교하지 않고 보관 결과를 올린다(보관 결과에 계정 ID를 담지 않는다). 서버는 경기 행의 주인 종류로 판정해, 회원 경기인데 세션이 없으면 `401 UNAUTHORIZED`(계속 보관), 다른 회원이면 `409 MATCH_OWNER_MISMATCH`를 준다. 화면은 409를 받으면 그 보관 결과를 지운다. 게스트 경기는 게스트 쿠키로 비교한다.

### Q9. 전적 "패" 필터에 포기를 넣나

- **결정됨(PM 2026-12-23): 추천안대로.**
- 결정: 넣는다. 포기는 유저 패로 센다는 리더보드·유저 승률 규칙과 맞추고, 배지로 "포기"를 구분한다.

### Q10. 로그아웃이 화면 명세에 없다

- **결정됨(PM 2026-12-23): 추천안대로.**
- 상단바 아바타는 있지만 로그아웃 동작이 없다. 공용 PC에서 쓰면 다음 사람이 기록을 본다.
- 결정: 아바타 메뉴에 "로그아웃"을 두고 `POST /auth/logout`(세션이 있든 없든 `204`, Origin 확인 실패 때만 `401`, 쿠키 삭제)을 추가한다. 화면 명세의 아바타 메뉴는 PM #21에서 정리한다. 동작은 APP-6, 흐름은 [4-4](#4-4-로그아웃), 요청 상세는 `POST /auth/logout`이다.

### Q11. 명세에 없는 상태 문구

- **결정됨(PM 2026-12-23): 추천안대로.**

화면 명세에 문구가 없던 상태다. 아래 문구로 정했다.

| 상태 | 문구 |
|---|---|
| G-01 시작 실패(`POST /games/{game_id}/matches`·모델 파일) | 공통 "불러오지 못했어요" + "다시 시도" + "홈으로" |
| 규칙 버전이 다름(시작 응답의 `rules_version`, 업로드의 `fields.replay: UNSUPPORTED_VERSION`) | "새 버전이 나왔어요. 새로 고침해 주세요" + "새로 고침" |
| `RATE_LIMITED` | "잠시 후 다시 시도해 주세요" |
| H-01 배포된 상대 없음 | "지금은 대전할 수 있는 상대가 없어요" |
| S-01 필터 결과 없음 | "이 조건의 경기가 없어요" |
| 리플레이 보관 기간 지남(`replay_available: false`) | 버튼을 비활성(투명도 50%)으로 두고 툴팁 "보관 기간(1년)이 지났어요" |
| V-01 규칙 버전이 다른 옛 리플레이 | "볼 수 없는 리플레이예요"(V-01 명세 문구 재사용) |
| R-01 만료 뒤 "취소"(Elo·버틴 시간 자리) | "다음 로그인 때 기록이 저장돼요" |

### Q12. 닉네임 규칙 세부

- **결정됨(PM 2026-12-23): 추천안대로.**
- 결정: 완성형 한글(가~힣)만 허용하고 자모(ㄱ, ㅏ)는 막는다. 중복은 영문 대소문자를 구분하지 않는다(`Cat`과 `cat`은 같은 닉네임). 금칙어(욕설 등)는 MVP 밖. 예약어는 `RESERVED`로 막는다(PM 결정 2026-12-23).

### Q13. 앱을 열 때 401은 만료로 보나

- **결정됨(PM 2026-12-23): 추천안대로.**
- 결정: 앱을 열 때 `GET /me`의 401은 만료 문구 없이 게스트로 보인다(첫 방문과 구분하지 않는다). 공통 "로그인 만료"는 회원으로 쓰던 중 회원 API가 401을 줄 때만 쓴다. 보관 결과는 다음 로그인 때 저장되므로 잃지 않는다.

### Q14. 리더보드의 버틴 시간·우승 여부는 경기별인가 최고값인가

- **오너 확인 대기:** #16 Q1(리더보드 버틴 시간·우승 여부 칸)과 한 질문으로 버틴 시간 계산 방식과 함께 오너 결정 시트에 올라갔다(PM 지시). 오너 결정 전까지 확정하지 않는다.
- 리더보드 유저 행은 경기가 아니라 회원 한 줄이라, 어느 경기의 값을 보일지 정해야 한다. 오너 지시대로 Back 안을 따르고, Front 추천을 붙인다.
- 추천안(오너 확인 대기, PM 정리): 리더보드에는 그 사람의 최고 기록을 보인다. 버틴 시간은 일시정지를 뺀 실제 플레이 틱을 ms로 바꾼 값이다.
- Front가 덧붙이는 고르는 기준: 회원의 "최고 기록" 한 경기를 고른다. 기준은 1) 더 높은 난이도, 2) 우승 먼저, 3) 버틴 시간 긴 순. 그 경기의 난이도 배지와 함께 "어려움 · 우승 · 4:01"처럼 보인다. 버틴 시간만 따로 최고값을 고르면 쉬움 상대로 오래 버틴 값이 보여 실력과 어긋난다.
- 함께 확인할 것: 이긴 기록끼리도 "긴 순"이면 15 : 14 접전이 15 : 3 완승보다 위가 된다. 이긴 기록끼리는 짧은 순으로 할지 Back·AI 안과 함께 정해 주길 요청한다. `GET /games/{game_id}/me/stats`의 `best_survived_ms`와 리더보드 동점 기준(최고 버틴 시간)도 같은 기준으로 맞춘다.
- 대안: 최근 경기 값. 구현은 쉽지만 순위표에서 의미가 약하다.

### Q15. 리플레이를 지운 뒤 기록은 남나

- **결정됨(PM 2026-12-23): 추천안대로.**
- 리플레이는 1년 보관(오너 확정)이다. 기록(Elo 변화, 버틴 시간, 우승 여부)의 근거가 리플레이인데, 1년이 지나 지우면 다시 검증할 수 없다.
- 결정: 기록과 전적은 남기고 리플레이만 지운다. 저장할 때 이미 검증했기 때문이다. 처리방침에는 "리플레이는 1년 보관, 경기 기록은 계속 보관"으로 적는다(처리방침 문구는 PM 몫).

### Q16. 리더보드 AI 행의 범위와 유저 승률 기준

- **결정됨(PM 2026-12-23): 추천안대로.**
- 결정: 지금 배포된 4개만 보인다. 유저 승률은 지금 배포된 모델 버전과 둔 경기로 센다(지연·온도만 바꿔 재배포해도 새 버전으로 본다). 출시 후 보정([설계 4-2](../design.md#4-2-난이도-기준) 5번)이 설정별 승률을 쓰기 때문이다. AI 담당 확인이 필요하다.

### Q17. 잘못된 game_id는 어떻게 돌려주나

- **결정됨(PM 2026-12-23): 추천안대로.**
- 결정: 경로의 등록되지 않은 `game_id`(예: `/games/tennis/...`)는 `404 NOT_FOUND`로 돌려준다. 경로의 자원이 없는 것과 같은 뜻이고 새 오류 코드가 필요 없다. 형식이 틀린 값(대문자, 공백 등)은 공통 규칙대로 `422 VALIDATION_ERROR`, `fields.game_id: INVALID_FORMAT`이다. 경로의 게임과 다른 게임의 `match_id`도 404.
- 본문과 쿼리의 잘못된 값은 경로가 아니므로 `422`다(PM 기준 2026-12-23). 결과 저장의 `replay.game_id`는 형식 오류면 `INVALID_FORMAT`, 등록 안 됨이면 `UNKNOWN`(`VALIDATION_ERROR`), 경로와 다르면 `REPLAY_REJECTED`의 `MISMATCH`다. 경기 시작 본문의 `opponent_id`가 배포에 없거나 다른 게임의 상대면 `VALIDATION_ERROR`, `fields.opponent_id: UNKNOWN`이다(PM 결정, 처음 안의 404에서 바꿈). 쿼리에는 `game_id`가 없다.
- 화면은 `volleyball` 고정이라 이 오류가 나면 배포 설정 문제다. 공통 "불러오지 못했어요"로 처리하고 따로 문구를 두지 않는다.

## 8. 이 문서에 없는 것

- MVP 제외 화면(README "MVP 제외")의 API: 설정, AI 모델 상세, 유저 검색, 행동 복제 데이터 루프, 운영, 진영 선택, 남의 전적·리플레이.
- 개인정보 처리방침·이용약관 본문(정적 페이지), 리플레이 삭제 요청(문의 메일, 오너 확정), 계정 삭제(MVP 밖).
- 유저 Elo 계산식(AI 몫), 버틴 시간 계산 방식(Back·AI 안을 오너가 확정), 리플레이 검증 세부(Back 몫), 모델 가중치 파일 서빙 방식(정적 파일, 배포 잡 몫).
- 게임 선택 화면과 게임 목록 API: 두 번째 게임 때 만든다(오너 결정). 지금 화면은 `volleyball` 고정.

## 별도 제안

범위 밖 생각이다. 1-1단계 취합 대상이 아니다.

- 난이도별 "최장 버틴 시간" 순위표: 버틴 시간 칸이 생겼으므로, 나중에 Elo 표와 별도로 난이도별 기록 표를 둘 수 있다. 기록에 상대 난이도·모델 버전을 남겨 두면 API를 크게 바꾸지 않고 붙일 수 있다.
- 두 번째 게임이 생길 때 게임 목록 `GET /games`(게임 ID, 이름, 규칙 버전)와 게임 선택 화면을 추가한다.
- L-02 닉네임 중복을 입력 중에 미리 확인하는 `GET /nicknames/{nickname}/availability`. MVP는 "시작하기" 때 한 번 확인으로 충분하다.
- 상대 목록(`GET /games/{game_id}/opponents`)과 리더보드는 자주 바뀌지 않으므로 짧은 CDN 캐시(`Cache-Control`)를 두면 첫 화면이 빨라진다.
