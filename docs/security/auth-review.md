# 인증·익명 수집·리플레이 보관 검토

- 상태: 검토 의견(Security) / 2026-12-23. Back 검수 필수 수정(M-1~M-10), Back 재검수(R-1~R-7)와 PM 결정을 반영했다. Back 재검수 확인 전이다.
- 이슈: #18 · 단계: 1(API 정리·`openapi.yaml` 확정)
- 전제(오너 확정, 다시 논의하지 않음): 게스트 + 선택 가입, 로그인은 구글 하나, 리더보드에는 구글 실명 대신 닉네임(2~12자, MVP에서 변경 불가), 가입 때 게스트 기록 이전 후 경기 순서대로 Elo 재계산, 원본 리플레이는 60일 보관하고 학습 사본은 지금 만들지 않음(오너 2026-12-24), 삭제 요청은 처리방침의 문의 메일과 계정 화면의 계정·기록 삭제(오너 2026-12-24, #50), 리플레이는 본인 경기만 본다. 게임 등록표 `games`를 두고 경기·리플레이·유저 Elo·리더보드·AI 상대를 `game_id`로 나눈다(등록 게임은 `volleyball` 하나). 리더보드 유저 행에 버틴 시간과 우승 여부를 더한다.
- 기준 문서: [설계 1·4·5절](../design.md), [화면 명세 공통 상태](../screens/README.md#공통-상태), [L-01](../screens/L-01.md), [H-01](../screens/H-01.md), [R-01](../screens/R-01.md), [S-01](../screens/S-01.md), [V-01](../screens/V-01.md), [LB-01](../screens/LB-01.md), Back 데이터 모델(#16, PR #27), Front API 요청 목록(#15, PR #25)

이 문서의 `openapi.yaml` 관련 내용은 모두 **제안**이다. API 기준은 `openapi.yaml` 하나이고 PM이 1-1단계(#21)에서 확정한다. 경로 모양은 #25, 테이블·칸·공개 API 이름은 #16(PR #27)을 따르고 API 필드는 snake_case다. 아직 #16과 다른 곳은 12절에 모았다.

## 1. 권장안 요약

| 항목 | 권장안 | 상태 |
|---|---|---|
| 구글 로그인 | Google Identity Services(GIS)의 ID 토큰을 API가 검증. 요청 권한은 `openid`뿐. 구글 접근·갱신 토큰을 받지도 저장하지도 않음 | 제안 |
| 비밀번호 | **저장하지 않는다.** 자체 아이디·비밀번호 로그인이 없다 | 전제에서 도출 |
| 구글 정보 저장 | `google_sub`만 저장. 이메일 원문·이름·사진은 저장하지 않음. 삭제 요청 확인용 이메일 HMAC만 저장 | 결정(PM 2026-12-23, Q-4) |
| 로그인 상태 보관 | httpOnly 쿠키 + 서버 세션(`sessions`, 토큰은 SHA-256 해시만). 설계 1절의 "자체 JWT"를 대신함 | 결정(PM 2026-12-23, Q-1) |
| 만료 | 로그인 시각부터 30일 고정. 로그아웃하면 서버에서 행 삭제 | 결정(PM 2026-12-23, Q-1) |
| 게스트 식별 | 서버가 발급한 무작위 게스트 토큰을 httpOnly 쿠키로. DB에는 해시만. 설계 5절의 localStorage `guest_id`를 대신함 | 결정(PM 2026-12-23, Q-2) |
| 출처 | 웹과 API를 같은 출처로(Next.js rewrites) | 결정(PM 2026-12-23, Q-3) |
| 기록 이전 | 로그인 직후에만, 로그인 때 붙어 있던 게스트(`claim_guest_id`)만, 세션 생성 10분 안, 미연결 게스트만, 한 번만 | 제안 |
| 경기 위변조 | 경기 시작 때 서버가 경기 행·시드를 만들고, 저장 때 재시뮬레이션·AI 입력 재계산·시간 하한 검사. 제출 기한을 넘기면 포기 | 제안(필수 확인 C-07·C-08) |
| 시각 | 서버 시각(`started_at`, `submitted_at`)만 쓴다. 브라우저 시각은 기록하지 않음 | 결정(PM 2026-12-23) |
| 리플레이 비식별 | 저장 키·내용·학습용 내보내기에 사람 연결 정보를 넣지 않음 | 제안 |
| 60일 보관 | 원본 리플레이 파일은 `started_at` + 60일. 회원 경기 행은 계정이 있는 동안 유지. 옮기지 않은 게스트의 정보와 경기 행은 마지막 경기 뒤 60일. 매일 삭제 작업 + 저장소 수명 주기 규칙 | 결정(오너 2026-12-24), 방식은 #46 |
| 삭제 요청 | 메일로 받아 이메일 HMAC으로 본인 확인 후 10일 안에 처리, 모든 게임의 기록에 적용 | 제안 |
| 공개 전 검사 | gitleaks 전체 이력 검사 + 개인정보 패턴·금지 파일 검사. 이전 이력은 가져오지 않음 | 제안 |

## 2. 인증 흐름

### 구글 로그인(L-01)

1. 화면은 GIS 버튼으로 구글 ID 토큰을 받아 `POST /auth/google`에 JSON 본문 `{ id_token }`으로 보낸다. 리디렉션 방식은 쓰지 않는다.
2. API는 `google-auth`의 `id_token.verify_oauth2_token(token, request, audience=GOOGLE_CLIENT_ID)`로 검증한다. 서명(구글 공개키), `aud`가 우리 클라이언트 ID인지, `iss`가 `accounts.google.com`인지, `exp`가 지났는지를 모두 확인한다. 직접 디코딩만 하고 서명을 건너뛰지 않는다.
3. 검증 실패(만료·서명 불일치·다른 `aud`)는 401 `INVALID_CREDENTIALS` 하나로 응답한다(결정 PM 2026-12-23, #16과 같음). 사유는 로그에 코드로만 남긴다. 세션 없음·만료의 401 `UNAUTHORIZED`와 구분된다.
4. `sub`로 `users`를 찾고 없으면 만든다(닉네임은 null). `email_verified=true`면 이메일 HMAC을 계산해 저장·갱신한다(5절). 이메일 원문·`name`·`picture`는 버린다.
5. **새** 세션 토큰을 발급해 쿠키로 준다(이전 쿠키 값 재사용 안 함). 요청에 게스트 쿠키가 붙어 있었으면 그 게스트를 세션의 `claim_guest_id`에 적는다(3절). 응답 본문은 #16대로 `{ user: { user_id, nickname }, is_new_user }`이고 토큰은 본문에 넣지 않는다.
6. 로그인 CSRF 대비: `Origin`이 허용 출처인지 확인하고 본문은 `application/json`만 받는다. 기록 이전은 로그인과 별도 요청이고 로그인 직후에만 실행한다(3절, R-05).

GIS ID 토큰 방식은 **클라이언트 ID만** 쓴다. 클라이언트 ID는 공개 값이고 클라이언트 시크릿이 필요 없다. 설계 1절 표의 "비밀값(OAuth 클라이언트)"은 이 방식이면 생기지 않는다. 남는 서버 비밀값은 DB 접속 정보와 이메일 HMAC 키다.

### 닉네임 정하기(L-02)

- `PUT /me/nickname`. 서버가 다시 검사한다: 앞뒤 공백 제거, NFC 정규화 후 `^[가-힣A-Za-z0-9]{2,12}$`. 형식 오류는 422 `VALIDATION_ERROR`(`fields.nickname` 사유 코드는 #16).
- 예약어(AI 상대 이름, "AI", "운영자" 등)는 422 `VALIDATION_ERROR`, `fields.nickname` = `RESERVED`(결정 PM 2026-12-23). 비교는 `users.nickname_key`와 같은 정규화 값으로 한다. 예약어 목록은 서버 설정에 두고 응답에 싣지 않는다.
- 중복만 409 `NICKNAME_TAKEN`(`nickname_key` 유일 제약). 이미 정했으면 409 `NICKNAME_ALREADY_SET`(MVP 변경 불가).
- 닉네임이 없는 동안 세션은 유효하지만 리더보드에 오르지 않는다. `GET /me`의 `nickname`이 null이면 화면이 L-02를 다시 연다.

### 로그인 유지·만료·로그아웃

- `sessions(token_hash 유일, user_id, created_at, expires_at, claim_guest_id)`. 토큰은 `secrets.token_urlsafe(32)`, DB에는 SHA-256 해시만 둔다. DB가 유출돼도 쿠키 값을 만들 수 없다.
- 쿠키 `Max-Age`와 `expires_at`을 로그인 + 30일로 둔다. 서버는 `expires_at`을 직접 확인한다. 쓸 때마다 늘리는 방식은 쓰지 않는다.
- 만료·무효 세션은 401 `UNAUTHORIZED`. 화면은 공통 상태 "로그인이 만료됐어요"를 보여 준다.
- 로그아웃은 `POST /auth/logout`으로 세션 행을 지우고 쿠키 삭제 `Set-Cookie`(Max-Age=0)를 준다. 만료 세션으로 불러도 204.
- 만료된 세션 행은 매일 도는 삭제 작업(5절)에서 함께 지운다.
- 로그인·로그아웃 때 화면은 캐시한 API 응답을 모두 지운다(같은 브라우저 다른 계정, R-08).

### 쿠키 속성

```
Set-Cookie: __Host-gc_session=<토큰>; Path=/; Max-Age=2592000; HttpOnly; Secure; SameSite=Lax
Set-Cookie: __Host-gc_guest=<토큰>; Path=/; Max-Age=31536000; HttpOnly; Secure; SameSite=Lax
```

- 웹(Vercel)과 API를 **같은 출처**로 둔다(Next.js rewrites로 `/api/*`를 API로 전달, 결정 Q-3). 쿠키가 1st-party가 되고 SameSite가 그대로 동작하며 CORS가 필요 없다. rewrites에서 `Cookie`·`Set-Cookie`가 통과하는지는 DevOps(#19)와 실제로 확인한다.
- `Origin` 확인은 로그인뿐 아니라 상태를 바꾸는 모든 요청(POST·PUT)에 미들웨어로 건다.
- `http://localhost`는 브라우저가 안전한 출처로 취급해 `Secure` 쿠키가 동작한다. 그 밖의 http 개발 접속에서만 환경 변수로 `Secure`를 끄고, 이때는 `__Host-` 접두사도 뺀 쿠키 이름을 쓴다(브라우저가 `Secure` 없는 `__Host-` 쿠키를 거부함). 운영 설정에서는 끌 수 없게 한다.

## 3. 게스트 익명 수집과 기록 이전

### 게스트 식별

- `guests(guest_id, token_hash 유일, created_at, linked_user_id, linked_at)`. `guest_id`는 내부 UUID로, `matches.guest_id`와 로그가 가리키는 값이다. 화면·응답에는 주지 않는다.
- 발급: 게스트 쿠키가 없는 브라우저가 경기를 시작하면(`POST /games/{game_id}/matches`) 서버가 `secrets.token_urlsafe(32)`로 게스트 토큰을 만들어 `__Host-gc_guest` 쿠키로 준다. 따로 발급하는 경로는 두지 않는다(#25·#16). DB에는 토큰의 SHA-256 해시만 둔다. 응답 본문에는 토큰도 `guest_id`도 넣지 않는다.
- 게스트 토큰은 "이 브라우저의 게스트 경기를 내 계정으로 옮길 권리"이므로 비밀값처럼 다룬다. httpOnly로 두고 로그·응답·URL에 싣지 않는다.
- 게스트 요청의 식별은 쿠키로만 한다. 헤더·본문으로 게스트 값을 받지 않는다.
- 게스트 경기 수(L-01 "N판", S-02)는 `GET /guests/me`의 `{ match_count }`로 준다. 쿠키가 없거나 모르는 값이면 `match_count: 0`(#25)이라 존재 여부가 드러나지 않는다. 경기 목록·리플레이는 게스트에게 주지 않는다.

### 수집 범위

- 게스트 경기는 리플레이(시드·프레임별 입력), `game_id`, 규칙 버전, 상대, 결과, 서버 시각만 저장한다. IP·브라우저 정보·지문은 저장하지 않는다(시도 제한용 IP는 제한 기간만).
- 첫 화면 안내(H-01 "경기 기록은 순위와 검증에 씁니다. AI 학습용 사본은 지금 만들지 않습니다.")의 "개인정보 처리방침" 링크는 처리방침(P-01)으로 이어진다. 처리방침 1~3항에 원본 리플레이의 목적(경기 검증과 다시 보기. 지금은 학습 사본을 만들지 않음), 수집 항목, 보관 60일을 적는다.

### 로그인 뒤 기록 이전(L-01)

1. 화면은 사용자가 L-01에서 **방금 직접 마친** 로그인(`POST /auth/google` 성공) 직후에만 `POST /me/guest-claims`를 부른다. 앱을 열 때나 다른 화면에서 "로그인 상태 + 게스트 쿠키 있음"만 보고 부르지 않는다(#25).
2. 서버는 세션 쿠키와 게스트 쿠키를 둘 다 요구한다. 옮기는 게스트는 세션의 `claim_guest_id`(로그인 때 붙어 있던 게스트)뿐이고 지금 게스트 쿠키도 그 게스트여야 한다(#16). 추가로 세션이 만들어진 지 **10분 안**(`sessions.created_at`)일 때만 받고, 지났으면 409 `GUEST_MIGRATION_EXPIRED`로 거부한다. 로그인 CSRF가 성공해도 피해자가 나중에 접속했을 때 이전되지 않는다(R-05).
3. 게스트 행을 잠그고(`SELECT … FOR UPDATE`) 기록을 옮긴 뒤 같은 트랜잭션에서 게스트 정보(게스트 행, 세션들의 `claim_guest_id`, 게스트 ID가 든 호출 제한 행)를 지운다(결정 오너 2026-12-24, #46). 이미 옮긴 게스트의 쿠키로 다시 부르면 어느 사용자든 `migrated_count: 0` 성공(멱등)이고, 409 `GUEST_ALREADY_LINKED`는 더 나오지 않는다. 끝나지 않은 게스트 경기는 옮기지 않고 지운다.
4. 같은 트랜잭션에서 그 게스트 경기의 `matches.user_id`를 채우고(`guest_id`는 비우고 `migrated_from_guest` 표시만 남김), 옮긴 경기가 있는 게임마다 Elo를 서버 `started_at` 순서로 다시 계산한다(오너 확정, #16 5절). 서버가 끝낸 게스트 `forfeit` 경기(30분 상한, 24시간 기한)는 지우지 않고 남아 있다가 이때 함께 옮겨지고, Elo와 `rated_match_count`에 패로 들어간다(#16 기록 이전 3·4번).
5. 성공하면 게스트 쿠키를 지운다. 이후 이 브라우저의 게스트 경기는 새 게스트 토큰으로 시작한다.
6. 실패하면 로그인은 유지하고 게스트 행은 그대로 둔다. 다음 로그인 직후에 다시 시도한다(L-01 명세).

### 로그인 만료 중 결과 보관(R-01 공통 상태)

- 명세: L-01에서 "취소"하면 결과를 이 브라우저에 보관하고 다음 로그인 때 저장한다.
- 위험: 그 사이 같은 브라우저에서 **다른 사람**이 로그인하면 앞 사람의 경기가 뒷사람 기록에 들어간다(R-07).
- 결정(PM 2026-12-23, Q-7): 서버는 경기 행의 주인과 저장 요청의 주인이 같을 때만 받는다. 다르면 409 `MATCH_OWNER_MISMATCH`로 거부하고 화면은 그 보관 결과를 지운다. 이 409는 그 `match_id`를 이미 가진 브라우저에만 나오므로 경기 존재가 새로 드러나지 않는다. 명세의 "버리지 않는다"는 같은 사용자일 때만 적용되도록 PM이 #21에서 명세를 고친다.
- 보관 결과도 제출 기한(4절, 24시간) 안에 올려야 한다. 기한이 지나면 이미 포기로 처리돼 409 `MATCH_ALREADY_RECORDED`이고 화면은 보관 결과를 지운다(#16).

### 업로드 남용

- 게스트 경기 시작·저장은 로그인 없이 열린다. 저장 공간 채우기와 학습 데이터 오염(OWASP ML Top 10의 데이터 오염과 같은 종류) 위험이 있다.
- 쿠키를 버리고 새 게스트 토큰을 받으면 주체별 제한을 피할 수 있으므로, 새 게스트 발급과 게스트 경기 시작·저장에는 **IP별 제한**을 함께 건다(6절 표).
- 크기 상한은 #16대로 108,000프레임(30분). 넘으면 422 `VALIDATION_ERROR`, `fields.replay.inputs` = `TOO_LONG`. 재시뮬레이션을 통과한 것만 저장하고, 학습 때 출처(게스트·회원)별 비중 상한을 둔다.

## 4. 경기 저장과 위변조 방지

설계 1절은 "Python 게임 코어로 재시뮬레이션해서 결과 위변조 차단"을 정했다. 저장 흐름은 #16 4절을 따르고, 보안상 필요한 것을 적는다.

### 시작(`POST /games/{game_id}/matches`)

- 받는 값: `{ opponent_id }`. 규칙 버전은 받지 않는다(규칙 버전 확인은 결과 저장에서만 한다, PM 2026-12-23). 서버가 경기 행을 `status` = `started`로 만든다: `match_id`, `game_id`, 상대 배포(`deployment_id`, 서버 내부 값), `seed`(서버가 무작위로 정함), `rules_version`(서버의 현재 값), `started_at`(서버 시각), `submit_deadline`, 주인(`user_id` 또는 `guest_id`).
- 응답 201: `{ game_id, match_id, seed, started_at, opponent }`. 시드를 화면이 고르지 못하므로 미리 계산해 둔 "반드시 이기는 입력표"를 다시 쓸 수 없다.
- 경로의 `game_id`가 `games`에 없으면 404 `NOT_FOUND`. `opponent_id`가 그 게임의 현재 상대가 아니면 422 `VALIDATION_ERROR`(`fields.opponent_id` = `UNKNOWN`).

### 저장(`POST /games/{game_id}/matches/{match_id}/result`)

- 받는 값: `{ end_reason, rules_version, replay }`. `end_reason`은 `completed` / `forfeit`. 점수·승패·시간·Elo는 서버가 리플레이로 계산한다. 화면이 계산한 결과(`client_result`)와 브라우저 시각은 받지 않는다.
- 요청의 `rules_version`이 서버 규칙과 다르면 409 `RULES_OUTDATED`(배포 뒤 열어 둔 탭, 화면은 새로 고침 안내).
- 응답 200에는 `status`(`completed` / `forfeit`)와 `result`(`win` / `loss`)를 주고 `end_reason`은 주지 않는다. 포기는 `status` = `forfeit`, `result` = `loss`다.
- 경로의 `match_id`가 없거나 경로의 게임과 다르면 404 `NOT_FOUND`. 주인이 다르면 409 `MATCH_OWNER_MISMATCH`(3절).
- 서버는 `game_id`·규칙 버전·시드를 **경기 행에 기록된 값**으로 쓰고, 리플레이에 든 값은 대조만 한다. 다르면 422 `REPLAY_REJECTED`(`fields.replay` = `MISMATCH`).
- **멱등 재시도:** 같은 `match_id`로 같은 내용을 다시 보내면 처음 결과를 200으로 그대로 준다(R-01 "다시 시도"가 저장 후 응답이 끊긴 경우에도 결과를 그릴 수 있음). 결과가 이미 정해진 경기에 다른 내용을 보내면 409 `MATCH_ALREADY_RECORDED`. 처음 저장이면 검증 후 `status`를 `completed` 또는 `forfeit`으로 바꾸고 `submitted_at`(서버 시각)을 적는다.
- **포기:** 같은 경로에 `end_reason` = `forfeit`과 포기 시점까지의 리플레이를 싣는다. 회원 세션에서만 받는다. 게스트가 30분(108,000틱) 전에 스스로 보낸 `forfeit`만 422 `VALIDATION_ERROR`, `fields.end_reason` = `NOT_ALLOWED`(G-02, #16, #25). 30분에 닿은 리플레이와 24시간 기한 초과는 서버가 끝내는 경우라 해당하지 않는다. 서버는 리플레이로 포기 시점 점수를 계산하고 남은 랠리는 Elo 계산에만 더한다.
- **제출 기한:** `submit_deadline` = 서버 `started_at` + 24시간(확정, 오너 2026-12-23). 기한 안에 결과가 오지 않은 회원 경기는 `forfeit`(`result` = `loss`)으로 처리한다(질 것 같은 경기를 꺼서 Elo를 지키는 것 방지, 처리 세부는 #16 4절). 기한 뒤에 온 저장은 409 `MATCH_ALREADY_RECORDED`.
- **플레이 시간 상한:** 한 경기의 플레이 시간이 30분이 되면 그 경기는 `forfeit`(`result` = `loss`)으로 끝난다(확정, 오너 2026-12-23). 화면은 108,000틱에서 멈추고 `end_reason` = `completed`로 올린다. 서버는 리플레이가 108,000틱에 닿았는지로 판정해 요청 값과 관계없이 `forfeit`/`loss`로 정한다(브라우저 값을 믿지 않는다, #16 검증 2·6번, #25 G01-5). 이 경기의 `survived_ms`는 실제 플레이 시간으로 남지만, 최고 기록(`best_survived_ms`, `is_best_survival`)은 `completed` 경기만으로 구한다.
- 검증 순서와 트랜잭션, GCS 업로드 실패 처리는 #16 4절을 따른다.

### 보안 검사

1. **AI 입력 재계산.** 리플레이에는 P2(AI) 입력도 들어 있다. 업로드된 AI 입력을 믿으면 "아무것도 안 하는 AI"를 상대로 이긴 리플레이를 만들 수 있다. 서버는 그 배포의 모델과 손잡이(지연·온도, 온도 난수는 시드에서)로 AI 입력을 프레임마다 다시 계산하고, 다르면 422 `REPLAY_REJECTED`(`fields.replay` = `MISMATCH`). 브라우저와 Python의 계산이 프레임 단위로 같아야 하므로 AI(#17)·Back(#16) 확인 사항이다.
2. **시간 하한.** 서버 시각 기준 `submitted_at − started_at ≥ frames ÷ 60초 − 2초`여야 한다. 실제 경기 시간보다 빨리 온 저장은 422 `REPLAY_REJECTED`(`fields.replay` = `MISMATCH`).
3. 리플레이 안의 규칙 버전이 그 경기 시작 기록과 다르거나 재시뮬레이션이 어긋나면 422 `REPLAY_REJECTED`(`fields.replay` = `MISMATCH`). `UNSUPPORTED_VERSION`은 리플레이 형식 버전(`version`)이 맞지 않을 때만 쓴다.
4. 공개 사유는 `MISMATCH`(규칙 버전·시드·게임·재시뮬레이션·AI 입력·시간 하한 불일치를 하나로)와 `UNSUPPORTED_VERSION`(형식 버전) 둘뿐이다. 어느 검사에서 걸렸는지는 서버 로그와 이상치 감시(S-1)에만 남긴다. 부정 사용자에게 판정 단서를 덜 주기 위해서다(PM 2026-12-23).

### 버틴 시간

- 정의: 일시정지를 뺀 실제 플레이 틱을 ms로 바꾼 값이다. 바꾸는 식은 `round(틱 × 1000 ÷ 60)`. 리더보드에는 그 사람의 최고 기록(`best_survived_ms`)과 AI를 이겼는지를 함께 보이고, 순위는 Elo로 정한다(확정, 오너 2026-12-23). 계산은 서버가 재시뮬레이션으로 하고 브라우저 값은 쓰지 않는다.
- 공개 API 이름은 `_ms`로 끝난다(경기별 `survived_ms`, 리더보드·전적 `best_survived_ms`). 학습 파일 안의 틱 값(`total_ticks`, `rallies`)은 틱 그대로 둔다.

### 남는 위험

시드를 경기 시작 때 받으면 물리와 AI가 모두 결정론이므로, 공격자는 받은 즉시 오프라인 탐색으로 이기는 입력열을 만들고, 시간 하한만큼 기다린 뒤 제출 기한(24시간) 안에 올릴 수 있다. 이 리플레이는 재시뮬레이션·AI 입력 재계산·시간 하한을 모두 통과한다. 서버 시드가 막는 것은 미리 만든 표를 다시 쓰는 것뿐이고, 남는 위험은 자동 입력 프로그램(R-11)과 같은 종류다. MVP에서는 수용하고 S-1(이상치 감시)로 다룬다(R-10).

## 5. 리플레이 비식별·60일 보관·삭제 요청

### 비식별(가명) 처리

- 리플레이 파일 내용과 형식은 AI #17이 정한다. 보안 조건은 하나다: 이름·닉네임·`google_sub`·`user_id`·`guest_id`·게스트 토큰을 넣지 않는다. `game_id`와 `rules_version`은 사람을 가리키지 않으므로 넣어도 비식별에 영향이 없다.
- 저장 키는 `replays/{game_id}/{yyyy}/{mm}/{match_id}.json.gz`다(결정 PM 2026-12-23). 연월은 서버 `started_at`(UTC) 기준이고 파일은 gzip으로 압축한 JSON이다. 안의 필드 형식은 AI #17이 정한다. 키에 회원·게스트 ID를 넣지 않고, 키는 화면에 주지 않는다.
- 사람과의 연결은 DB `matches`(`user_id`·`guest_id` ↔ `replay_key`)에만 있다. 따라서 보관 중의 리플레이는 **익명이 아니라 가명 정보**다. 처리방침 문구 "이름 없이"와 맞지만 "익명"이라고 적지 않는 것을 권장한다(법무 확인 필요).
- 원본 리플레이는 학습용으로 내보내지 않는다. 학습용으로는 랠리 단위 사본만 쓰기로 했지만, 재식별 문제(#73 F01, 높음)가 열려 있어 **지금은 사본을 만들지 않는다**(`TRAINING_COPY_ENABLED` 기본 false). 서브 속도를 서버 난수로 바꾸거나 묶음 기준을 올리고 Security 재검수를 통과한 뒤에만 켠다(오너 2026-12-24, [back-model.md 7절](../api/back-model.md#학습용-익명-사본)).
- 리플레이 버킷은 비공개(균일 버킷 수준 접근, 공개 ACL 금지)로 두고 ONNX·manifest용 공개 버킷과 나눈다. V-01 재생은 API가 본인 확인 후 내용을 직접 준다(버킷 주소를 주지 않음).

### 60일 보관(결정 오너 2026-12-24)

- 기준은 서버 `started_at` + 60일(#16과 같음). 매일 도는 삭제 작업이 `started_at` + 60일이 지나고 `replay_deleted_at IS NULL`인 리플레이 객체를 지우고(404도 성공으로 봄) 그다음 `replay_key`를 비우고 `replay_deleted_at`을 채운다. 이 순서라 다시 돌려도 안전하다. 작업 계정에는 리플레이 버킷 삭제 권한만 준다.
- 작업이 멈춰도 지워지게 리플레이 버킷에 수명 주기 규칙(업로드 후 61일 삭제)을 함께 건다.
- 회원 경기 행(점수·승패·버틴 시간·Elo 변화)은 계정이 있는 동안 남긴다. 회원으로 옮기지 않은 게스트는 마지막 경기 뒤 60일에 게스트 행과 경기 행을 모두 지운다. S-01 "리플레이" 버튼은 리플레이가 지워졌으면 비활성이다.
- 지금은 원본에서 랠리 조각을 꺼내지 않는다. 사본 만들기를 켜면 조각도 같은 기한을 따른다. 원본을 지우는 실행에서 묶음 기준을 채우면 사본으로 넣고, 못 채우면 바로 버린다(오너 2026-12-24, [back-model.md 7절](../api/back-model.md#학습용-익명-사본)). 이미 만든 사본은 남고, 이미 학습한 모델은 다시 학습하지 않는다(사본 만들기를 켜기 전에 처리방침에 적는다).
- DB 백업에는 지운 데이터가 백업 보관 기간 동안 남는다. 지금 처리방침에는 이 기간이 없다(#90에서 정함). GCS 소프트 삭제와 객체 버전 관리는 꺼서 지운 리플레이가 버킷에 남지 않게 한다([infra-plan.md](../infra-plan.md)).

### 삭제 요청(문의 메일)

1. 받기: 처리방침에 적은 문의 메일로 받는다. 요청 메일 본문은 처리 기록 외에 따로 옮기지 않는다.
2. 본인 확인(결정 PM 2026-12-23, Q-4): 이메일 HMAC으로 계정을 찾는다.
   - 저장: `users.email_hmac`, `users.email_hmac_key_version`. 값은 `HMAC-SHA256(키, 정규화한 이메일)`이고 이메일 원문은 저장하지 않는다.
   - 정규화: 앞뒤 공백 제거 후 주소 전체를 소문자로 바꾼다. 요청 메일 주소도 같은 규칙으로 계산한다.
   - 갱신: 로그인할 때마다 다시 계산해 덮어쓴다(구글 계정 이메일이 바뀌어도 따라감). `email_verified=false`면 저장하지 않고 기존 값을 지운다.
   - 확인: 요청 주소로 계산한 값으로 계정을 찾고, 그 주소로 회신해 확인을 받은 뒤 처리한다. 값이 없거나 찾지 못하면 처리하지 않고 "구글 계정 이메일을 확인한 뒤 한 번 로그인하고 다시 요청해 달라"고 회신한다.
   - 키: DB 접속 정보와 다른 비밀값으로 둔다. 키를 바꾸면 새 버전 번호를 쓰고, 다음 로그인 때 새 키로 다시 계산한다. 옛 키는 그 버전의 행이 남아 있는 동안 조회용으로만 보관하고, 찾을 때는 남은 키 버전을 모두 시도한다. 키를 잃으면 그 버전의 행은 다음 로그인 전까지 찾을 수 없다.
3. 처리 범위: 그 사용자의 **모든 게임**의 리플레이 객체, `matches` 행, `user_game_ratings` 행(게임별 Elo·리더보드 값), 그리고 요청하면 `users` 행과 세션. 회원은 계정 화면에서 같은 범위를 직접 지울 수 있다(#50, `docs/api/back-model.md` 7절). 원본이 지워지므로 그 경기의 학습 사본은 만들지 않는다. 지금은 사본 만들기가 꺼져 있어 남는 사본도 없다. 켠 뒤에 만든 사본은 경기·회원 번호가 없어 골라내지 않고 남긴다.
4. 기한: 개인정보 보호법령의 정정·삭제 요구 처리 기한(10일 이내)에 맞춘다(법무 확인 필요).
5. 기록: 요청일, 처리일, 내부 사용자 ID, 처리 범위만 남긴다. 이메일 주소는 처리 기록에 남기지 않는다.
6. 게스트 리플레이: 게스트 ID를 화면에 주지 않으므로 요청자를 특정할 방법이 없다. 게스트 리플레이는 사람과 연결되지 않아 개별 삭제가 어렵고 60일 뒤 지워진다(결정 Q-5, #16과 같음). 처리방침에는 60일 보관만 적는다.

### 문의 기록 보관과 삭제(결정 오너 2026-12-24)

- 대상: 문의 메일(받은 메일, 답장, 첨부)과 위 5번의 처리 기록. 서버와 DB에는 저장하지 않는다.
- 기간: 처리를 마친 날(마지막 답장을 보낸 날)부터 1년.
- 운영자 절차:
  1. 처리를 마치면 처리 기록에 삭제 예정일(마친 날 + 1년)을 적고 달력 알림을 건다.
  2. 예정일에 그 문의의 받은 메일, 보낸 답장, 첨부를 지우고 메일함 휴지통에서도 지운다. 내려받은 사본이 있으면 함께 지운다.
  3. 처리 기록에서 그 문의의 줄을 지운다. 지운 날짜와 건수만 따로 남긴다.
  4. 기간은 문의마다 따로 센다. 같은 사람이 다시 문의해도 앞 문의의 삭제 예정일은 그대로 두고, 새 문의는 그 문의의 처리를 마친 날부터 1년을 센다.
- 메일함 자동 삭제 설정은 8단계 운영 항목이다. 그때까지는 위 절차로 지운다.

## 6. 엔드포인트별 인증·권한

경로는 #25 모양(게임별 자원은 `/games/{game_id}/...` 아래)을 따른다. 접두어 `/api/v1`은 생략했다.

| 묶음 | 예시 | 인증 | 권한 규칙 |
|---|---|---|---|
| 상대 목록 | `GET /games/{game_id}/opponents` | 없음 | 공개 |
| 리더보드 | `GET /games/{game_id}/leaderboard` | 없음(세션 있으면 `is_me`) | 허용 칸만(아래) |
| 내 순위 | `GET /games/{game_id}/leaderboard/me` | 세션 | 본인 것만 |
| 로그인 | `POST /auth/google` | 없음 | Origin 확인, IP별 제한 |
| 로그아웃 | `POST /auth/logout` | 세션(없어도 204) | 자기 세션만 |
| 내 계정 | `GET /me`, `PUT /me/nickname` | 세션 | 본인 것만 |
| 게스트 요약 | `GET /guests/me` | 게스트 쿠키(없으면 0판) | 경기 수만 |
| 기록 이전 | `POST /me/guest-claims` | 세션 + 게스트 쿠키 | 로그인 직후, `claim_guest_id`만, 세션 생성 10분 안, 미연결 게스트만, 한 번만 |
| 경기 시작 | `POST /games/{game_id}/matches` | 세션 또는 게스트(없으면 쿠키 발급) | 주체별·IP별 제한 |
| 경기 결과 저장 | `POST /games/{game_id}/matches/{match_id}/result` | 시작한 주인 | 주인이 다르면 409. 포기는 세션만 |
| 내 전적 | `GET /games/{game_id}/me/stats`, `GET /games/{game_id}/me/matches` | 세션 | 본인 것만 |
| 리플레이 | `GET /games/{game_id}/me/matches/{match_id}/replay` | 세션 | 본인 것만. 남의 것·없는 것·다른 게임의 것·지워진 것 모두 404 `NOT_FOUND`(V-01) |

리더보드 응답에 허용하는 칸(결정 PM 2026-12-23, 이름은 #16):

- 공통: `rank`, `kind`(`user`/`ai`), `name`(닉네임 또는 AI 이름), `elo`, `is_me`.
- 유저 행: `nickname`, `rated_match_count`, `win_rate`, `best_survived_ms`, `has_won_vs_ai`. 순위는 Elo로 정한다(확정, 오너 2026-12-23). `best_survived_ms`는 `completed` 경기 중 최고 버틴 시간이다(`forfeit` 경기는 넣지 않는다). `has_won_vs_ai`(boolean)는 그 회원이 그 게임 회원 경기에서 AI를 한 번이라도 이긴 적이 있는지이고, 최고 기록 경기의 승패가 아니다. 지금은 특정 AI 필터가 없어 그 게임의 모든 AI가 기준이다(#16, #25와 같음).
- 내 순위 카드(`GET /games/{game_id}/leaderboard/me`): `game_id`, `rank`, `elo`, `rated_match_count`, `required_matches`, `has_won_vs_ai`, `above`. `has_won_vs_ai`는 유저 행과 같은 정의다.
- AI 행: `opponent_id`, `name`, `difficulty`, `algorithm`, 유저 승률, `deployed_at`.
- 이 밖의 칸(`user_id`, `google_sub`, `guest_id`, 내부 `deployment_id`, 가입일 등)은 넣지 않는다(R-17).

공통 규칙:

- 인증이 기본값이다. 인증 없는 경로는 위 표에 "없음"으로 적은 것뿐이고, 새 경로도 따로 표시하지 않으면 인증이 걸리게 만든다(FastAPI 라우터 단위 의존성).
- 사용자 식별은 세션·게스트 쿠키에서만 얻는다. 경로·쿼리·본문에 `user_id`·`guest_id`를 받지 않는다. 예외는 기록 삭제·계정 삭제 두 요청의 본문 `user_id`다(#50). 세션의 계정과 대조만 하고, 지울 계정을 고르는 데 쓰지 않는다. 상대는 공개 `opponent_id`로만 받고, `deployment_id`는 서버 안에서만 쓴다. `match_id`는 무작위 UUID이고, 조회는 항상 `WHERE match_id = :id AND user_id = :current_user`(게스트는 `guest_id = :current_guest`).
- 남의 자원 조회는 403이 아니라 404(존재 여부를 알리지 않음). 예외는 결과 저장의 409 `MATCH_OWNER_MISMATCH`뿐이다(3절).
- `game_id`(오너 결정 2026-12-23, 지금은 `volleyball`만): `games`에 있는 값만 받는다. 경로의 없는 `game_id`는 404 `NOT_FOUND`, 쿼리·본문의 없는 `game_id`는 422 `VALIDATION_ERROR`(`fields.game_id` = `UNKNOWN`)(결정 PM 2026-12-23). 권한 검사는 게임과 관계없이 위와 같다. 경기 저장·재시뮬레이션은 경기 행에 서버가 기록한 `game_id`·규칙 버전을 쓰고 요청 값은 믿지 않는다. 60일 보관과 삭제 요청은 게임과 관계없이 사용자 단위로 모든 게임에 적용한다.
- 자동 테스트: 사용자 2명과 게스트 2명을 합성 데이터로 만들어 A로 B의 경기·리플레이·저장·기록 이전을 시도하면 404 또는 409, 인증 없는 요청은 401임을 경로마다 확인한다.

### 시도 제한(#16 8절 값 + IP 행)

| 대상 | 기준 | 초과 시 |
|---|---|---|
| `POST /auth/google`, IP별 | 15분 30회 | 429 `RATE_LIMITED` + `Retry-After` |
| 경기 시작, 주체별 | 1시간 60회 | 429 |
| 결과 저장, 주체별 | 1시간 60회 | 429 |
| 닉네임 설정, 회원별 | 1시간 20회 | 429 |
| 새 게스트 발급(쿠키 없는 경기 시작), IP별 | 1시간 30회 | 429 |
| 게스트 경기 시작·저장, IP별(쿠키와 관계없이) | 1시간 120회 | 429 |

- 아래 두 IP 행이 M-7 대응이다. 쿠키를 버리고 새로 받아도 IP 기준 제한이 걸린다.
- IP는 신뢰 프록시가 붙인 `X-Forwarded-For`에서 오른쪽부터 홉 수만큼 센 값만 쓴다. 클라이언트가 보낸 헤더를 그대로 믿지 않는다. 프록시 구성과 홉 수는 DevOps(#19)와 정한다.
- 확인과 증가는 DB 한 문장으로 처리한다. 영구 잠금은 하지 않는다.

## 7. 개인정보·비밀값·로그

### 수집 항목

| 항목 | 목적 | 보관 |
|---|---|---|
| `google_sub` | 로그인 | 계정이 있는 동안 |
| 닉네임 | 리더보드 표시 | 계정이 있는 동안 |
| 이메일 HMAC·키 버전 | 삭제 요청 본인 확인 | 계정이 있는 동안 |
| 세션(토큰 해시·시각·`claim_guest_id`) | 로그인 유지, 기록 이전 | 만료 후 매일 삭제 작업에서 삭제 |
| 게스트(토큰 해시·연결 정보) | 게스트 식별, 기록 이전 | 회원으로 옮기면 그 자리에서 삭제, 옮기지 않았으면 마지막 경기 후 60일(오너 2026-12-24) |
| 경기 행(결과·Elo 변화·버틴 시간·서버 시각) | 전적·리더보드 | 회원은 계정이 있는 동안, 옮기지 않은 게스트는 마지막 경기 후 60일 |
| 리플레이 | 재생, 경기 검증(지금은 AI 학습에 쓰지 않음) | `started_at` 후 60일 |
| 문의 메일과 처리 기록 | 개인정보 요청 처리 | 처리를 마친 날부터 1년(오너 2026-12-24, 5절) |
| 시도 제한용 IP | 남용 방지 | 제한 시간(최대 1시간)이 끝난 뒤 하루 안에 삭제 |

구글 이메일 원문·실명·사진, 브라우저 시각, IP 장기 기록, 브라우저 지문은 저장하지 않는다. 상단바 아바타는 MVP 밖이다(결정 PM 2026-12-23, Q-6).

### 비밀값

- 서버 비밀값(DB 접속 정보, 이메일 HMAC 키)은 서로 다른 값으로 환경 변수로만 넣는다(로컬 `.env`, 운영은 Secret Manager). `.env.example`에는 빈 값·예시 값만 둔다.
- 필수 비밀값이 비었거나 예시 값이면 서버가 시작하지 않는다.
- 구글 클라이언트 ID는 공개 값이라 비밀값이 아니지만, 운영·개발 ID를 나누고 승인된 출처를 운영 도메인과 localhost로만 둔다. OAuth 클라이언트 발급은 오너 작업이다.
- 비밀값 자동 검사(GitGuardian)·의존성 검사(Dependabot)를 CI에 넣는 일은 DevOps(#19)와 직접 정한다.

### 로그와 오류 응답

- 로그에 남기지 않는 것: 구글 ID 토큰, 세션·게스트 토큰, `Cookie`·`Set-Cookie`·`Authorization` 헤더, 요청 본문(리플레이 포함), 이메일.
- 남기는 것: `user_id` 또는 `guest_id`(내부 ID), 오류 코드, 경로, 상태 코드, `match_id`.
- FastAPI 기본 422 응답은 입력값(`input`)을 돌려줄 수 있어 ID 토큰이 응답에 실릴 수 있다. 검증 오류 응답을 직접 정의해 입력값을 빼고 자동 테스트로 확인한다.
- pytest 실패 출력에 접속 정보가 보이지 않게 `--tb=short`를 기본으로 둔다.

## 8. 백업 코드 공개 전 비밀값·개인정보 검사 기준

백업 번들의 코드를 2단계 첫 PR로 공개 저장소에 다시 올리기 전에 적용한다.

### 이력 포함 여부

- **이전 이력은 가져오지 않는다.** 복원할 파일만 골라 새 커밋으로 올린다. 이전 커밋을 가져오면 지금 트리에 없는 파일·작성자 메타데이터까지 다시 공개된다.
- 새 커밋의 작성자 메일은 GitHub noreply 주소로 둔다.
- 그래도 검사는 **번들 전체 이력**에 한 번 한다. 이전 이력의 비밀값은 예전 원격 저장소에서 이미 공개됐을 수 있으므로, 나오면 그 값을 폐기·교체(오너 작업)하고 노출된 것으로 본다.

### 대상

| 대상 | 내용 |
|---|---|
| A. 번들 전체 이력 | 모든 브랜치·커밋의 파일 내용과 커밋 메타데이터 |
| B. 올릴 파일 트리 | 2단계 PR에 실제로 들어갈 파일 전부 |
| C. 노트북·이미지·로그 | `.ipynb` 출력 칸, PNG 캡처, `*.log`, `manifest.json` |
| D. 백업 밖 ML 폴더 | 학습 산출물 보관 폴더. 올리지 않는다. 섞여 들어가지 않았는지만 확인 |

### 도구와 방법

1. 비밀값: **gitleaks**(로컬 실행, 계정·키 불필요). A는 번들을 작업 폴더 밖 임시 폴더에 clone해 `gitleaks git <폴더> --report-format sarif`, B는 `gitleaks dir <폴더>`. 기본 규칙에 구글 OAuth 시크릿(`GOCSPX-`), GCP 서비스 계정 키(`"type": "service_account"`), MLflow 주소 속 계정(`://user:pass@`)이 들어 있는지 확인하고 없으면 사용자 규칙으로 더한다.
2. 개인정보: 전체 이력에서 정규식 검사 — 메일 주소, 로컬 절대 경로(사용자 홈 폴더 경로 등), 전화번호 형식, 실명. 커밋 메타데이터는 `git log --all --format='%ae %ce'`로 따로 본다.
3. 금지 파일: AGENTS.md 금지 목록(`.env*`, `ml/mlflow.db`, `ml/mlruns/`, `ml/mlartifacts/`, `*.zip`, `*.onnx`, `*.pt`, 로그, `node_modules/`, `.next/`, `.venv/`, `dist/`)이 B에 없는지 파일 이름으로 확인한다. 예외는 `apps/web/public/models/*.bin`과 `manifest.json`뿐.
4. 사람 확인: C의 노트북 출력·이미지는 눈으로 본다(이름·연락처·내부 프로젝트명·토큰이 화면에 보이는지).
5. `.env`·비밀 파일은 열지 않는다. 이름으로 존재 여부만 기록한다.
6. GitGuardian(ggshield)은 API 키가 필요하므로 공개 전 관문으로 쓰지 않고 CI에서 DevOps가 붙인다.

### 통과 기준

- gitleaks A·B: 0건. 오탐은 위치와 이유(예: 합성 테스트 값)를 적어 `.gitleaks.toml` 허용 목록에 넣고 PR에서 검수자가 확인한다. 진짜 비밀값이 A에서 나오면 폐기·교체 완료 전에는 통과가 아니다.
- 개인정보 B: 0건. A의 메타데이터에서 나온 것은 이력을 가져오지 않으면 통과로 본다.
- 금지 파일 B: 0건.
- C 사람 확인 완료.
- 검사 원본(SARIF)과 결과는 비공개 보관소에 두고, 공개 PR에는 건수와 통과 여부만 적는다.

### 예비 확인 결과(2026-12-23, 정규식 수준, gitleaks 아님)

이 검토 중 번들을 임시 폴더에 clone해 읽기만 했다. gitleaks는 이 PC에 설치돼 있지 않아 돌리지 않았다.

- 전체 이력의 파일 이름: `.env`·키·인증서·서비스 계정 형태의 파일 0개.
- 내용 패턴(AWS·구글 API 키, OpenAI·GitHub 토큰, 개인 키, OAuth 시크릿, 메일 주소, 사용자 홈 폴더 경로): 0건.
- `password` 일치 2개 파일: MLflow 주소에 계정을 넣지 못하게 막는 코드의 설명과 합성 테스트 값. 오탐.
- 커밋 메타데이터에 개인 메일 주소 1종이 있다. 이력을 가져오지 않으면 다시 공개되지 않는다.
- 추적된 산출물: 웹 모델 `.bin` 6개(허용 예외), 노트북 3개, PNG 2개 → C 사람 확인 대상.
- 백업 밖 ML 폴더(D)에는 `mlflow.db`, `mlartifacts/`, `*.zip`, `*.onnx`, 학습 로그가 있다. 올리지 않는다.
- 번들의 어느 브랜치에도 API 서버(`apps/api`)·인증 코드가 없다. 이 문서의 인증 설계는 새로 만드는 것이다.

## 9. `openapi.yaml` 제안(PM 확정 대상)

`openapi.yaml` 초안은 2026-12-23 기준 저장소에 없다. 아래는 초안에 넣을 것의 제안이고, 초안이 나오면 필수 확인 항목(11절)으로 다시 본다. 본문·응답 모양의 세부는 #16 9절을 따른다.

```yaml
components:
  securitySchemes:
    sessionCookie:
      type: apiKey
      in: cookie
      name: __Host-gc_session
      description: 구글 로그인 성공 시 서버가 설정하는 httpOnly 쿠키. 화면 코드에서 읽지 않는다.
    guestCookie:
      type: apiKey
      in: cookie
      name: __Host-gc_guest
      description: 게스트 쿠키가 없는 경기 시작 때 서버가 발급하는 httpOnly 쿠키. 기록 이전 권한이므로 비밀값으로 다룬다.
  schemas:
    Error:
      type: object
      required: [code, message]
      properties:
        code:
          type: string
          description: 대문자 스네이크 코드. 아래 표 참고
        message: { type: string }
        fields:              # VALIDATION_ERROR·REPLAY_REJECTED일 때 칸별 사유 코드. 입력값은 넣지 않는다
          type: object
          additionalProperties: { type: string }   # 예: { nickname: RESERVED }
  parameters:
    GameId:
      name: game_id
      in: path
      required: true
      schema: { type: string, pattern: '^[a-z0-9-]+$' }   # games에 없으면 404 NOT_FOUND
  responses:
    Unauthorized:    { description: 세션 없음·만료(UNAUTHORIZED), content: { application/json: { schema: { $ref: '#/components/schemas/Error' } } } }
    NotFound:        { description: 경로 값이 없거나 본인 것이 아님, 없는 game_id(NOT_FOUND), content: { application/json: { schema: { $ref: '#/components/schemas/Error' } } } }
    TooManyRequests:
      description: 시도 제한(RATE_LIMITED)
      headers: { Retry-After: { schema: { type: integer } } }
      content: { application/json: { schema: { $ref: '#/components/schemas/Error' } } }
    InternalError:   { description: 서버 오류(INTERNAL_ERROR). 내부 정보·입력값 없음, content: { application/json: { schema: { $ref: '#/components/schemas/Error' } } } }

security:
  - sessionCookie: []          # 전체 기본값: 로그인 필요

paths:
  /auth/google:
    post:
      security: []             # 본문 { id_token }. 200 + Set-Cookie, 401 INVALID_CREDENTIALS, 422, 429
  /auth/logout:
    post:
      security: [ {}, { sessionCookie: [] } ]    # 204
  /games/{game_id}/opponents:
    get: { security: [] }      # 404 없는 game_id
  /games/{game_id}/leaderboard:
    get:
      security: [ {}, { sessionCookie: [] } ]    # 비로그인 허용, 세션 있으면 is_me
  /guests/me:
    get:
      security: [ {}, { guestCookie: [] } ]      # { match_count }. 쿠키 없으면 0
  /games/{game_id}/matches:
    post:
      security: [ { sessionCookie: [] }, { guestCookie: [] }, {} ]   # 게스트 쿠키가 없으면 발급
      # 본문 { opponent_id }. 201 { game_id, match_id, seed, started_at, opponent },
      # 404, 422 VALIDATION_ERROR(UNKNOWN), 429
  /games/{game_id}/matches/{match_id}/result:
    post:
      security: [ { sessionCookie: [] }, { guestCookie: [] } ]
      # 본문 { end_reason, rules_version, replay }. 200 { game_id, match_id, status, result, started_at, duration_ms, user_side, record, is_best_survival, elo }
      # (user_side는 항상 left(P1), end_reason 없음, 같은 내용 재전송은 처음 결과),
      # 404, 409 MATCH_OWNER_MISMATCH | MATCH_ALREADY_RECORDED | RULES_OUTDATED, 422 VALIDATION_ERROR(NOT_ALLOWED·TOO_LONG), 422 REPLAY_REJECTED, 429
  /me/guest-claims:
    post:
      security: [ { sessionCookie: [], guestCookie: [] } ]          # 둘 다 필요(AND)
      # 본문 없음. 200 { migrated_count, games }, 409 GUEST_ALREADY_LINKED | GUEST_MIGRATION_EXPIRED
  /games/{game_id}/me/matches/{match_id}/replay:
    get: {}                    # 기본 security. 404 NOT_FOUND(남의 것·다른 게임·지워진 것 포함)
```

### 오류 코드

공통 오류 형식 `{ code, message, fields? }`. 코드는 #16 9절과 같고, `GUEST_MIGRATION_EXPIRED` 하나만 이 문서가 더한다(12절). `ACCOUNT_MISMATCH`는 #50에서 더했다.

| 코드 | 상태 | 쓰임 |
|---|---|---|
| `VALIDATION_ERROR` | 422 | 입력 오류. `fields`에 칸별 사유 코드(`REQUIRED`, `INVALID_FORMAT`, `RESERVED`, `UNKNOWN`, `TOO_LONG`, `NOT_ALLOWED` 등) |
| `UNAUTHORIZED` | 401 | 세션 없음·만료 |
| `INVALID_CREDENTIALS` | 401 | 구글 ID 토큰 검증 실패(사유를 나누지 않음) |
| `NOT_FOUND` | 404 | 경로 값만: 없는 `game_id`, 없는 경기, 남의 경기, 경로의 게임과 다른 경기, 지워진 리플레이 |
| `RATE_LIMITED` | 429 | 시도 제한. `Retry-After` |
| `INTERNAL_ERROR` | 500 | 서버 오류, 리플레이 저장소 오류 |
| `NICKNAME_TAKEN` | 409 | 닉네임 중복(예약어는 포함하지 않음) |
| `NICKNAME_ALREADY_SET` | 409 | 닉네임 변경 시도 |
| `GUEST_ALREADY_LINKED` | 409 | 다른 계정에 이미 옮긴 게스트 |
| `GUEST_MIGRATION_EXPIRED` | 409 | 세션 생성 10분 뒤의 기록 이전 요청 |
| `MATCH_OWNER_MISMATCH` | 409 | 경기를 시작한 주인과 저장하는 주인이 다름. 화면은 보관 결과를 지움 |
| `MATCH_ALREADY_RECORDED` | 409 | 결과가 이미 정해진 경기(저장됨 또는 기한 초과 포기)에 다른 내용을 보냄 |
| `RULES_OUTDATED` | 409 | 결과 저장 요청의 `rules_version`이 서버 규칙과 다름(경기 시작에는 없음). 화면은 새로 고침 안내 |
| `REPLAY_REJECTED` | 422 | `fields.replay` 사유 둘: `MISMATCH`(리플레이 규칙 버전·시드·게임·재시뮬레이션·AI 입력·시간 하한 불일치를 하나로, 어느 쪽인지는 서버 로그에만), `UNSUPPORTED_VERSION`(리플레이 형식 버전 `version`만) |
| `ACCOUNT_MISMATCH` | 409 | 기록 삭제·계정 삭제에서 화면이 확인한 계정(`user_id`)과 세션의 계정이 다름. 아무것도 지우지 않음(#50) |

## 10. PM 질문과 결정

모두 PM이 2026-12-23에 정했다.

- Q-1. **결정됨:** 로그인 상태는 httpOnly 쿠키 + 서버 세션(`sessions`, 토큰 해시, 30일 고정 만료, 로그아웃 시 행 삭제). 설계 1절의 "자체 JWT"는 쓰지 않는다. 설계 문서 반영은 PM #21.
- Q-2. **결정됨:** 게스트 식별은 서버 발급 httpOnly 쿠키(해시 저장). localStorage `guest_id`나 게스트 헤더는 쓰지 않는다.
- Q-3. **결정됨:** 웹과 API를 같은 출처(Next.js rewrites)로 둔다. 신뢰 프록시·홉 수는 DevOps(#19).
- Q-4. **결정됨:** 삭제 요청 본인 확인은 이메일 HMAC 저장 + 회신 확인(5절 규칙).
- Q-5. **결정됨:** 보관 기간은 60일로 바뀌었다(오너 2026-12-24, 처음 결정은 1년). 리플레이 파일은 `started_at` + 60일, 회원 경기 행은 계정이 있는 동안 유지, 옮기지 않은 게스트의 경기 행은 마지막 경기 뒤 60일. 게스트 리플레이는 개별 삭제가 어렵다. 처리방침에는 60일 보관만 적는다.
- Q-6. **결정됨:** 닉네임 예약어를 막는다(422 `VALIDATION_ERROR`, `fields.nickname` = `RESERVED`). 중복만 409 `NICKNAME_TAKEN`. 상단바 아바타는 MVP 밖.
- Q-7. **결정됨:** 로그인 만료 중 보관한 결과를 다른 사용자가 올리면 409 `MATCH_OWNER_MISMATCH`로 거부하고 화면은 지운다. 보관 결과도 제출 기한(24시간, 확정) 안에 올려야 한다.

## 11. 위험 목록과 필수 확인 항목

### 위험 목록

| ID | 위험 | 심각도(현재) | 대응 | 결정 |
|---|---|---|---|---|
| R-01 | 로그인 토큰이 XSS로 탈취됨 | 낮음(결정 후) | httpOnly 쿠키, `dangerouslySetInnerHTML` 금지 | Q-1 결정으로 쿠키 |
| R-02 | 로그아웃 후에도 토큰 유효 | 해소 | 서버 세션으로 즉시 폐기 | Q-1 결정 |
| R-03 | 구글 ID 토큰을 서명·`aud` 확인 없이 믿음 | 높음 | 라이브러리 검증만 사용, 자동 테스트(다른 `aud`·만료 토큰 거부) | 2단계 구현 |
| R-04 | 게스트 식별값 탈취로 남의 게스트 기록을 가져감 | 낮음(결정 후) | httpOnly 쿠키, 해시 저장, 미연결 게스트만 한 번 이전 | Q-2 결정 |
| R-05 | 로그인 CSRF로 피해자 게스트 기록이 공격자 계정으로 이전 | 중간 | Origin 확인, JSON만, 로그인과 이전 분리, 로그인 직후에만, `claim_guest_id`, 세션 생성 10분 안 | 2단계 구현 |
| R-06 | 공용 PC에서 앞사람 게스트 경기가 뒷사람 계정으로 이전 | 낮음 | L-01 "N판을 옮깁니다" 안내(명세) | 수용 제안 |
| R-07 | 로그인 만료 중 보관한 결과가 다른 사용자 기록으로 저장 | 낮음(결정 후) | 경기 행 주인 확인, 다르면 409 `MATCH_OWNER_MISMATCH` | Q-7 결정 |
| R-08 | 같은 브라우저에서 계정을 바꾸면 앞 사용자 데이터가 화면 캐시에 남음 | 낮음 | 로그인·로그아웃 때 캐시 삭제 | 2-1단계 구현 |
| R-09 | 삭제 요청자가 계정 주인인지 확인 불가 | 낮음(결정 후) | 이메일 HMAC + 회신 확인. `email_verified=false`·키 분실 때는 다음 로그인 전까지 확인 불가 | Q-4 결정 |
| R-10 | 시드를 받은 뒤 오프라인 탐색으로 만든 이기는 리플레이로 리더보드 조작 | 중간 | 서버 시드·경기 행, AI 입력 재계산, 시간 하한, 제출 기한. 남는 위험은 R-11과 같음(4절) | MVP 수용 제안, S-1로 감시 |
| R-11 | 프로그램이 실시간으로 입력을 내 리더보드 상위 차지 | 중간 | 재시뮬레이션으로 구분 불가. 출시 후 이상치 감시(S-1) | 수용 제안 |
| R-12 | 열린 게스트 경기로 저장 공간 채우기·학습 데이터 오염 | 중간 | 주체별·IP별 제한, 크기 상한, 재시뮬레이션 통과분만, 출처별 비중 상한 | 2단계·ML |
| R-13 | 리플레이 버킷 공개·키에 사용자 정보 포함 | 중간 | 비공개 버킷, 키에 사용자 ID 없음, 본인 확인 후 제공 | DevOps #20·Back |
| R-14 | 60일 삭제 작업이 멈춰 보관 기한 초과 | 낮음 | 버킷 수명 주기 규칙 이중 장치 | DevOps #20 |
| R-15 | 422 기본 응답·로그·테스트 출력으로 토큰 노출 | 중간 | 오류 스키마 직접 정의, 로그 금지 항목, `--tb=short` | 2단계 구현 |
| R-16 | 백업 코드 공개 때 비밀값·개인정보·산출물이 함께 올라감 | 중간 | 8절 검사 기준, 이력 미포함 | 2단계 첫 PR 전 |
| R-17 | 리더보드·상대 목록 응답에 내부 ID(`user_id`, `deployment_id`)·`google_sub` 노출 | 낮음 | 6절 허용 칸만, 공개 상대 ID는 `opponent_id` | 1-1단계 명세 |
| R-18 | AI 입력 재계산의 부동소수점 차이로 정상 경기가 거부됨 | 중간 | 프레임 대조 테스트, 불일치 처리 방식(거부 또는 보류 저장 후 리더보드 제외)을 AI #17과 정함. 공개 사유는 `MISMATCH` 하나이므로 원인 구분은 서버 로그로 한다 | 2단계 |
| R-19 | 브라우저 시각을 보관·정렬 기준으로 써서 위조된 시각으로 보관 기한·Elo 순서를 바꿈 | 해소 | 서버 시각(`started_at`, `submitted_at`)만 씀 | 결정(PM 2026-12-23) |

심각도는 설계 단계의 추정이다. 실제 점검·판정은 7단계에서 한다.

### 필수 확인 항목

`openapi.yaml` 초안(#21)이 나오면 아래가 모두 맞아야 한다(C-01~C-10, C-16·C-17). 2단계 구현·리뷰 때는 C-11~C-15를 본다.

| ID | 확인 항목 | 확인 시점 |
|---|---|---|
| C-01 | 전체 기본 `security`가 로그인 필요이고, 인증 없는 경로는 상대 목록·리더보드·`/auth/google`·`/auth/logout`·`/guests/me`뿐이다(경기 시작·결과 저장은 세션 또는 게스트 쿠키) | 1-1 |
| C-02 | 어떤 경로·쿼리·본문에도 `user_id`·`guest_id`나 다른 사용자를 가리키는 값이 없다. 상대는 `opponent_id`로만 받는다. 예외: 기록 삭제·계정 삭제 두 요청의 본문 `user_id`(#50). 세션의 계정과 대조만 하고(다르면 409, 아무것도 지우지 않음) 지울 계정을 고르는 데 쓰지 않아야 통과다 | 1-1 |
| C-03 | 어떤 응답에도 `google_sub`, 이메일, 이메일 HMAC, 실명, 세션·게스트 토큰, `guest_id`, 구글 ID 토큰, 내부 `deployment_id`가 없다. 리더보드는 6절 허용 칸만 있다 | 1-1 |
| C-04 | 세션·게스트 토큰은 쿠키로만 주고받고 응답 본문에 없다 | 1-1 |
| C-05 | 인증이 필요한 모든 경로에 401 `UNAUTHORIZED`, 경로에 자원 ID가 있는 경로에 404 `NOT_FOUND`가 있다(남의 것도 404). `/auth/google`의 실패는 401 `INVALID_CREDENTIALS`다 | 1-1 |
| C-06 | 오류 스키마는 `{ code, message, fields? }`이고 입력값을 되돌려 주는 칸이 없다 | 1-1 |
| C-07 | 시드는 경기 시작 응답으로만 나오고, 결과 저장은 경로의 `match_id`로 받으며 시드·`game_id`·규칙 버전·시각을 저장 요청에서 믿지 않는다(본문 `rules_version`은 `RULES_OUTDATED` 판정에만 쓰고 검증은 경기 행의 값으로 한다) | 1-1 |
| C-08 | 결과 저장에 200(같은 내용 재전송은 처음 결과), 409 `MATCH_OWNER_MISMATCH`·`MATCH_ALREADY_RECORDED`, 409 `RULES_OUTDATED`(본문 `rules_version`), 422 `REPLAY_REJECTED`(사유 `MISMATCH`·`UNSUPPORTED_VERSION`만), 422 `VALIDATION_ERROR`(게스트가 30분 전에 스스로 보낸 `forfeit`만 `NOT_ALLOWED`)가 있고, 본문에 `client_result`가 없다. 경기 시작에는 `rules_version`·`RULES_OUTDATED`가 없다. 포기는 같은 경로의 `end_reason` = `forfeit`이고, 응답은 `end_reason` 없이 `status` = `forfeit`, `result` = `loss`다. 제출 기한(24시간, 확정)이 적혀 있다 | 1-1 |
| C-09 | 기록 이전은 로그인과 별도 경로(`POST /me/guest-claims`)이고 세션과 게스트 쿠키를 둘 다 요구하며, 로그인 때의 게스트만 옮기고 세션 생성 10분 뒤에는 거부한다 | 1-1 |
| C-10 | 리플레이 조회는 `/games/{game_id}/me/...` 아래 본인 것만이고 리플레이 파일 주소(버킷 경로)를 공개하지 않는다 | 1-1 |
| C-16 | 경로에 `game_id`가 있는 모든 API는 없는 값에 404 `NOT_FOUND`, 쿼리·본문의 `game_id`·`opponent_id`는 없는 값에 422 `VALIDATION_ERROR`(`UNKNOWN`)다 | 1-1 |
| C-17 | 닉네임 설정에 422 `VALIDATION_ERROR`(`INVALID_FORMAT`·`RESERVED` 등)와 409 `NICKNAME_TAKEN`(중복만)·`NICKNAME_ALREADY_SET`이 있다 | 1-1 |
| C-11 | 구글 ID 토큰을 라이브러리로 검증(서명·`aud`·`iss`·`exp`)하고, 다른 `aud`·만료 토큰 거부 테스트가 있다 | 2 |
| C-12 | 사용자 2명·게스트 2명 합성 데이터로 교차 접근이 404·409, 무인증이 401인 테스트가 경로마다 있다 | 2 |
| C-13 | 서버가 AI 입력을 다시 계산해 업로드 값과 비교하고, 시간 하한 검사와 제출 기한 처리가 있다. 이 검사들의 실패는 공개 응답에서 `MISMATCH` 하나로 나오고, 어느 검사인지는 서버 로그에만 남는다. 기한·보관·Elo 순서는 서버 시각만 쓴다 | 2 |
| C-14 | 리플레이 내용·저장 키·학습 내보내기에 `user_id`·`guest_id`가 없고, 저장 키는 `replays/{game_id}/{yyyy}/{mm}/{match_id}.json.gz`다. `started_at` + 60일 삭제 작업과 버킷 수명 주기 규칙이 있다. 삭제 요청 처리가 모든 게임의 행에 적용된다 | 2 |
| C-15 | 백업 코드 공개 PR에 8절 검사 결과(건수·통과 여부)가 있다 | 2 첫 PR |

권장(필수 아님): 로그인·경기 시작·결과 저장 429 문서화, `Set-Cookie` 헤더 문서화, 리플레이 요청 크기 상한, 닉네임 `pattern`·`maxLength`.

## 12. #16과 남은 차이(PR #27 head 6257084 기준)

남은 차이는 없다. 아래 항목은 #16과 같아졌다.

- 경로, 게스트 쿠키, 세션, 경기 시작 응답, 상태 값(`started`/`completed`/`forfeit`), 없는 `game_id`, 이메일 HMAC.
- 다른 사용자 결과(409 `MATCH_OWNER_MISMATCH`), 같은 `match_id`의 다른 내용(409 `MATCH_ALREADY_RECORDED`), 구글 검증 실패(401 `INVALID_CREDENTIALS`), 예약어(422 `RESERVED`).
- 시간 이름(`survived_ms`·`best_survived_ms`, `round`), 점수 이름(`user_score`·`ai_score`), 리플레이 저장 키(`replays/{game_id}/{yyyy}/{mm}/{match_id}.json.gz`), 보관 기준(`started_at` + 60일), 서버 시각만 씀, `opponent_id` 공개·`deployment_id` 내부, 제출 기한 24시간(확정).
- 결과 저장 본문 `{ end_reason, rules_version, replay }`(`client_result` 없음)와 결과 저장의 409 `RULES_OUTDATED`, 불일치 공개 사유를 `MISMATCH` 하나로 합침(AI 입력 포함), 포기는 `status` = `forfeit`·`result` = `loss`.
- 경기 시작 본문 `{ opponent_id }`(`rules_version`·`RULES_OUTDATED` 없음), 시간 하한을 `MISMATCH`로 합침(`TOO_FAST` 없음), 리플레이 규칙 버전 불일치는 `MISMATCH`이고 `UNSUPPORTED_VERSION`은 형식 버전(`version`)만, 결과 저장 응답은 `end_reason` 없이 `status`와 `user_side`(항상 `left`)를 줌.
- 기록 이전 시간 제한(`claim_guest_id` + 세션 생성 10분 안, 409 `GUEST_MIGRATION_EXPIRED`), 게스트 IP 제한(새 게스트 발급 IP별 1시간 30회, 게스트 경기 IP별 1시간 120회).

## 13. 별도 제안(이번 범위 밖)

- S-1. 출시 후 리더보드 이상치 감시(짧은 시간에 큰 Elo 상승, 사람이 낼 수 없는 반응 속도). R-10·R-11 대응. 7단계 이후.
- S-2. 처리방침 초안 작성. **반영됨(#44):** 화면 P-01(`/privacy`). 백업 보관 기간은 #90에서 정한다. 법무 확인이 필요하다.
- S-3. 계정 삭제 기능. **반영됨(#50):** `DELETE /me`, `DELETE /games/{game_id}/me/matches`. 화면이 확인한 계정 ID를 본문으로 받아 세션의 계정과 대조한다(다르면 409).
- S-4. MLflow 서버를 외부에 둘 때의 접근 통제(설계 1절 IAP). 이 이슈 범위 밖이고 GCP 배포 승인 때 본다.
- S-5. gitleaks를 재사용 코드 조각(설정 파일·실행 스크립트)으로 올릴지. PM 승인 후 별도 PR.
