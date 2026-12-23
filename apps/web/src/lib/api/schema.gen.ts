// 자동 생성 파일. 손으로 고치지 않는다. 원본: openapi.yaml, 명령: npm run gen:api
export interface paths {
    "/auth/google": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 구글 ID 토큰으로 로그인 (L-01)
         * @description 구글 ID 토큰을 검증하고(서명·`aud`·`iss`·`exp`) 회원을 찾거나 만든 뒤 새 세션 쿠키를 준다.
         *     로그인 요청에 게스트 쿠키가 붙어 있었으면 그 게스트를 세션에 기록해 두고, 화면은 곧바로 `POST /me/guest-claims`를 부른다.
         *     검증 실패는 사유를 나누지 않고 `401 INVALID_CREDENTIALS` 하나로 답한다. 호출 제한: IP별 15분 30회.
         */
        post: operations["loginWithGoogle"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/auth/logout": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 로그아웃 (상단바 아바타 메뉴)
         * @description 세션 행을 지우고 세션 쿠키 삭제 `Set-Cookie`를 준다. 본문은 없다.
         *     세션이 없거나 만료여도 `204`다. `Origin` 확인에 실패하면 `401 UNAUTHORIZED`.
         */
        post: operations["logout"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 로그인 상태 확인 (앱 공통, H-01 인사말)
         * @description `nickname`이 `null`이면 화면은 L-02를 연다. 앱을 열 때의 401은 화면이 게스트로 보인다.
         */
        get: operations["getMe"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/me/nickname": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * 닉네임 정하기 (L-02)
         * @description 한 번만 정할 수 있다(MVP 변경 불가). 요청은 정규화 전 값을 받는다. 서버가 앞뒤 공백을 지우고 NFC 정규화한 뒤
         *     `^[가-힣A-Za-z0-9]{2,12}$`로 판정한다(`TOO_SHORT`·`TOO_LONG`·`INVALID_FORMAT`).
         *     중복은 영문 대소문자를 구분하지 않는다. 예약어(AI 상대 이름, `AI`, `운영자`, `관리자`, `admin`, `gamecat`)를
         *     공백을 뺀 정규화 값이 같거나 포함하면 `422`(`fields.nickname` = `RESERVED`). 호출 제한: 회원별 1시간 20회.
         */
        put: operations["setNickname"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/guests/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 이 브라우저의 게스트 경기 수 (L-01, S-02)
         * @description 아직 회원에게 옮기지 않은, 결과가 정해진 게스트 경기 수(모든 게임 합계). 서버가 끝낸 게스트 `forfeit` 경기
         *     (30분 상한, 24시간 기한)도 센다. 게스트 쿠키가 없거나 모르는 쿠키면 `200`, `match_count: 0`(401이 아님).
         *     `guest_id`는 내부 값이라 주지 않는다.
         */
        get: operations["getGuestSummary"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/me/guest-claims": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 게스트 기록을 계정으로 옮기기 (L-01, 로그인 직후에만)
         * @description 본문은 없다. 조건: 로그인 때 붙어 있던 게스트(세션의 `claim_guest_id`)만, 지금 게스트 쿠키도 그 게스트일 때,
         *     세션 생성 10분 안, 미연결 게스트만, 이 세션에서 한 번만.
         *     조건에 맞는 게스트가 없거나(쿠키 없음·다른 게스트) 이미 같은 회원에 연결된 게스트면 `200`, `migrated_count: 0`.
         *     옮긴 경기가 있는 게임마다 서버 `started_at` 순서로 Elo를 1000부터 다시 계산한다. 서버가 끝낸 게스트 `forfeit` 경기도
         *     옮기고 패배로 Elo와 `rated_match_count`에 넣는다. 성공하면 게스트 쿠키를 지운다.
         *     `GUEST_MIGRATION_EXPIRED`이면 게스트 쿠키를 지우지 않는다. `GUEST_ALREADY_LINKED`이면 게스트 쿠키를 지운다.
         */
        post: operations["claimGuestMatches"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/games/{game_id}/opponents": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
            };
            cookie?: never;
        };
        /**
         * 지금 배포된 AI 상대 목록 (H-01 상대 카드, G-01)
         * @description 그 게임의 현재 배포만 난이도 순(`easy` → `champion`)으로 준다. 페이지네이션 없음.
         *     `elo`가 `null`이면 화면은 "Elo 배포 때 측정"을 보인다. 배포 ID(`deployment_id`)는 주지 않는다.
         *     `model.rules_version`·`obs_size`·`num_actions`가 현재 코어와 다른 배포는 서버가 목록에서 뺀다.
         */
        get: operations["listOpponents"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/games/{game_id}/matches": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
            };
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 경기 시작 (G-01, G-02 "처음부터 다시")
         * @description 서버가 `match_id`·시드·`started_at`·제출 기한(`started_at` + 24시간)을 정하고 경기를 `started`로 만든다.
         *     멱등이 아니다(부를 때마다 새 `match_id`). 규칙 버전은 받지 않는다(결과 저장에서 확인).
         *     주인: 유효한 세션이면 회원 경기, 세션 쿠키가 없으면 게스트 경기. 세션 쿠키가 있는데 만료·무효면 게스트로 넘기지 않고 `401`.
         *     게스트 쿠키도 없으면 새 게스트를 만들고 이 응답에 `__Host-gc_guest` 쿠키를 붙인다.
         *     호출 제한: 주체별 1시간 60회, 새 게스트 발급 IP별 1시간 30회, 게스트 경기 시작·결과 저장 IP별 1시간 120회.
         */
        post: operations["startMatch"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/games/{game_id}/matches/{match_id}/result": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
                /**
                 * @description 경기 ID(서버가 시작 때 발급한 UUID). UUID가 아니면 `422`(`INVALID_FORMAT`).
                 * @example c7a4e210-0000-4000-8000-000000001001
                 */
                match_id: components["parameters"]["MatchId"];
            };
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 경기 결과 저장 (G-01 경기 끝, G-02 포기, R-01)
         * @description 서버가 리플레이를 재시뮬레이션해 점수·승패·경기 시간·버틴 시간·Elo를 정한다. 화면이 계산한 결과는 받지 않는다.
         *
         *     주인 판정은 경기 행의 주인 종류로 한다.
         *     - 회원 경기: 유효한 세션이 없으면 `401`(화면은 결과를 보관하고 L-01). 다른 회원이면 `409 MATCH_OWNER_MISMATCH`.
         *     - 게스트 경기: 게스트 쿠키로 비교한다. 없거나 다르면 `409 MATCH_OWNER_MISMATCH`.
         *
         *     검사 순서와 오류
         *     - 요청 `rules_version`이 서버 규칙과 다르면 `409 RULES_OUTDATED`.
         *     - `replay.version`(리플레이 형식 버전)을 받지 않으면 `422 REPLAY_REJECTED`(`fields.replay` = `UNSUPPORTED_VERSION`).
         *     - 리플레이 안의 규칙 버전·시드·게임이 시작 기록과 다름, 재시뮬레이션 불일치, AI 입력 불일치, 서버 시각 검사 실패는
         *       모두 `422 REPLAY_REJECTED`(`fields.replay` = `MISMATCH`). 어느 검사인지는 응답에 넣지 않는다.
         *     - 프레임 108,000개(30분 × 60초 × 60틱) 초과는 `422 VALIDATION_ERROR`(`fields.replay.inputs` = `TOO_LONG`).
         *     - 게스트가 30분 전에 스스로 보낸 `end_reason: forfeit`은 `422 VALIDATION_ERROR`(`fields.end_reason` = `NOT_ALLOWED`).
         *
         *     30분 상한: 프레임이 정확히 108,000개이고 15점이 나지 않은 리플레이는 요청 `end_reason`(화면은 `completed`로 고정)과
         *     관계없이 `status` = `forfeit`, `result` = `loss`로 저장한다(회원·게스트 모두). 버틴 시간은 그 경기에 남지만
         *     최고 기록과 `is_best_survival`에는 넣지 않는다. 회원 Elo는 포기 규칙(남은 랠리를 모두 AI 득점)으로 계산한다.
         *
         *     멱등: 같은 `match_id`에 바이트 단위로 같은 본문이면 처음 결과를 그대로 `200`으로 준다.
         *     다른 본문이거나 이미 결과가 정해진 경기(기한 초과 포기 포함)면 `409 MATCH_ALREADY_RECORDED`.
         *     제출 기한은 서버 `started_at` + 24시간이다. 호출 제한: 주체별 1시간 60회(게스트는 IP별 1시간 120회도).
         */
        post: operations["submitMatchResult"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/games/{game_id}/me/stats": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
            };
            cookie?: never;
        };
        /**
         * 내 전적 지표 (S-01 지표 카드, H-01 회원 영역)
         * @description 결과가 정해진 회원 경기(`completed`, `forfeit`)만 서버 `started_at` 순서로 센다. 포기는 패다.
         *     그 게임 경기가 없으면 `elo` 1000, `elo_delta_last`·비율·`best_survived_ms`는 `null`.
         *     `best_survived_ms`는 `completed` 경기만으로 구한다(`forfeit` 경기는 넣지 않음).
         */
        get: operations["getMyStats"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/games/{game_id}/me/matches": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
            };
            cookie?: never;
        };
        /**
         * 내 경기 목록 (S-01)
         * @description 회원 본인의 그 게임 경기 중 결과가 정해진 것만, 서버 `started_at` 내림차순(같으면 `match_id`).
         *     `result=loss`는 포기를 포함한다. 커서 + `limit`(기본 50, 최대 100, 101 이상은 `422 TOO_LARGE`). 화면은 `limit=20`을 보낸다.
         */
        get: operations["listMyMatches"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/games/{game_id}/me/matches/{match_id}/replay": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
                /**
                 * @description 경기 ID(서버가 시작 때 발급한 UUID). UUID가 아니면 `422`(`INVALID_FORMAT`).
                 * @example c7a4e210-0000-4000-8000-000000001001
                 */
                match_id: components["parameters"]["MatchId"];
            };
            cookie?: never;
        };
        /**
         * 내 경기 리플레이 (V-01)
         * @description 본인 경기만. 남의 경기, 없는 경기, 경로의 게임과 다른 경기, 지워진 리플레이(1년 보관 만료)는 모두 `404`
         *     (V-01 "볼 수 없는 리플레이예요"). 버킷 주소는 주지 않고 API가 내용을 직접 준다.
         */
        get: operations["getMyMatchReplay"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/games/{game_id}/leaderboard": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
            };
            cookie?: never;
        };
        /**
         * 리더보드 (LB-01, LB-M)
         * @description 그 게임의 유저와 AI를 같은 Elo로 한 표에 줄 세운다. 순서: Elo 높은 순(저장된 소수 값) → 같으면 유저 행 먼저·AI 행 뒤 →
         *     유저끼리는 최고 버틴 시간 긴 순 → 먼저 기록한 순(`last_rated_at` 이른 순), AI끼리는 배포 순서(`deployed_at` 이른 순).
         *     순위 번호는 공동 순위 없이 정렬 순서이고, `filter`를 걸어도 전체 순위 번호를 유지한다.
         *     유저 행: 닉네임을 정했고 그 게임 `rated_match_count` 5 이상인 회원. AI 행: 현재 배포 중 `elo`가 있는 것.
         *     인증 없이 볼 수 있고, 유효한 세션이 있으면 내 행의 `is_me`가 `true`. 세션 쿠키가 만료·무효여도 401을 주지 않고
         *     게스트와 같이 `200`(모든 행 `is_me: false`)으로 답한다. 남의 `user_id`·전적은 주지 않는다.
         *     커서 + `limit`(기본 50, 최대 100, 101 이상은 `422 TOO_LARGE`). 화면은 `limit=20`을 보낸다.
         */
        get: operations["getLeaderboard"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/games/{game_id}/leaderboard/me": {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
            };
            cookie?: never;
        };
        /**
         * 내 순위 카드 (LB-01)
         * @description `rank`는 5경기 미만이거나 닉네임 전이면 `null`. `has_won_vs_ai`는 순위가 없어도 준다(그 게임의 모든 AI 기준).
         *     `above`는 리더보드 바로 위 행(AI 행 포함). 내가 1위이거나 순위가 없으면 `above`가 `null`이고 `elo_gap`도 없다.
         *     `above.kind`가 `user`이면 `opponent_id`는 `null`, `name`은 닉네임이고 화면은 대전 버튼을 숨긴다.
         */
        get: operations["getMyLeaderboardCard"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /**
         * @description 모든 오류의 본문. `fields`는 `VALIDATION_ERROR`와 `REPLAY_REJECTED`에만 있다.
         *     `fields`의 키는 칸 경로를 `.`으로 이은 문자열이다(예: `replay.inputs`, `replay.game_id`). 받은 값을 되돌려 주지 않는다.
         *     요청 본문에 모르는 칸이 오면 그 칸 이름에 `INVALID_FORMAT`을 준다.
         * @example {
         *       "code": "VALIDATION_ERROR",
         *       "message": "nickname must be 2-12 characters",
         *       "fields": {
         *         "nickname": "TOO_LONG"
         *       }
         *     }
         */
        Error: {
            code: components["schemas"]["ErrorCode"];
            /** @description 개발자용 설명. 화면에 그대로 보이지 않는다(문구는 화면 명세가 정한다). */
            message: string;
            fields?: {
                [key: string]: components["schemas"]["FieldReason"];
            };
        };
        /**
         * @description 공통 5개: `VALIDATION_ERROR` 422, `UNAUTHORIZED` 401, `NOT_FOUND` 404, `RATE_LIMITED` 429, `INTERNAL_ERROR` 500.
         *     도메인 9개: `INVALID_CREDENTIALS` 401, `NICKNAME_TAKEN` 409, `NICKNAME_ALREADY_SET` 409, `GUEST_ALREADY_LINKED` 409,
         *     `GUEST_MIGRATION_EXPIRED` 409, `MATCH_OWNER_MISMATCH` 409, `MATCH_ALREADY_RECORDED` 409, `RULES_OUTDATED` 409,
         *     `REPLAY_REJECTED` 422.
         * @enum {string}
         */
        ErrorCode: "VALIDATION_ERROR" | "UNAUTHORIZED" | "NOT_FOUND" | "RATE_LIMITED" | "INTERNAL_ERROR" | "INVALID_CREDENTIALS" | "NICKNAME_TAKEN" | "NICKNAME_ALREADY_SET" | "GUEST_ALREADY_LINKED" | "GUEST_MIGRATION_EXPIRED" | "MATCH_OWNER_MISMATCH" | "MATCH_ALREADY_RECORDED" | "RULES_OUTDATED" | "REPLAY_REJECTED";
        /**
         * @description `VALIDATION_ERROR` 사유: `REQUIRED`(비어 있음), `TOO_SHORT`(닉네임 2자 미만), `TOO_LONG`(닉네임 12자 초과 /
         *     `replay.inputs` 108,000프레임 초과), `INVALID_FORMAT`(허용 문자 밖, base64 아님, 형식 틀림, 코드 값 밖),
         *     `TOO_LARGE`(`limit` 101 이상), `UNKNOWN`(형식은 맞지만 없는 `opponent_id`·`replay.game_id`),
         *     `NOT_ALLOWED`(게스트가 30분 전에 스스로 보낸 `end_reason: forfeit`), `RESERVED`(예약어 닉네임).
         *     `REPLAY_REJECTED` 사유(`fields.replay`): `MISMATCH`, `UNSUPPORTED_VERSION`(리플레이 형식 버전만).
         * @enum {string}
         */
        FieldReason: "REQUIRED" | "TOO_SHORT" | "TOO_LONG" | "INVALID_FORMAT" | "TOO_LARGE" | "UNKNOWN" | "NOT_ALLOWED" | "RESERVED" | "MISMATCH" | "UNSUPPORTED_VERSION";
        /**
         * @description 게임 ID. 등록 게임은 `volleyball` 하나.
         * @example volleyball
         */
        GameIdValue: string;
        /**
         * @description AI 상대의 공개 ID(manifest `id`). 배포 ID(`deployment_id`)는 API에 없다.
         * @example volley-hard
         */
        OpponentIdValue: string;
        /**
         * @description 쉬움 / 보통 / 어려움 / 최강
         * @enum {string}
         */
        Difficulty: "easy" | "normal" | "hard" | "champion";
        /**
         * @description 알고리즘 배지. 다른 알고리즘은 추가할 때 오너가 정한다.
         * @enum {string}
         */
        Algorithm: "dqn";
        /**
         * @description 유저 진영. 항상 `left`(P1). AI는 오른쪽(P2).
         * @enum {string}
         */
        UserSide: "left";
        /**
         * @description 경기 상태. `started`: 시작했고 결과가 없음(서버 내부, 응답에 나오지 않는다).
         *     `completed`: 15점 선승으로 끝남. `forfeit`: 회원 스스로 포기, 플레이 시간 30분(108,000틱) 상한, 24시간 제출 기한 초과.
         *     `forfeit`은 모두 `result` = `loss`다.
         * @enum {string}
         */
        MatchStatus: "started" | "completed" | "forfeit";
        /**
         * @description 응답에 나오는 경기 상태(MatchStatus 중 결과가 정해진 값).
         * @enum {string}
         */
        FinishedMatchStatus: "completed" | "forfeit";
        /**
         * @description 유저 기준 승패. 포기는 `loss`.
         * @enum {string}
         */
        MatchOutcome: "win" | "loss";
        /**
         * @description 결과 저장 요청에만 쓰는 끝난 이유. 응답에는 넣지 않는다(`status`로 알 수 있다).
         *     30분 상한에서 멈춘 경기는 화면이 `completed`로 보내고 서버가 `forfeit`으로 정한다.
         * @enum {string}
         */
        EndReason: "completed" | "forfeit";
        /**
         * @description 전적 필터. `loss`는 포기를 포함한다.
         * @default all
         * @enum {string}
         */
        MatchResultFilter: "all" | "win" | "loss";
        /**
         * @description 리더보드 필터. 순위 번호는 전체 순위를 유지한다.
         * @default all
         * @enum {string}
         */
        LeaderboardFilter: "all" | "user" | "ai";
        /** @description Elo(정수, 서버 저장값을 반올림) */
        EloValue: number;
        /** @description 0~1 비율. 표본이 없으면 `null`. */
        Rate: number | null;
        LoginRequest: {
            /** @description Google Identity Services가 준 구글 ID 토큰 */
            id_token: string;
        };
        LoginResponse: {
            user: components["schemas"]["User"];
            /** @description 이번 로그인으로 계정을 처음 만들었으면 `true` */
            is_new_user: boolean;
        };
        /** @description 회원 본인 정보. 구글 실명·이메일·사진은 주지 않는다. */
        User: {
            /**
             * Format: uuid
             * @description 본인 응답에만 준다. 리더보드·남의 화면에는 없다.
             */
            user_id: string;
            /** @description 첫 로그인 직후는 `null`(화면은 L-02를 연다). */
            nickname: string | null;
        };
        NicknameRequest: {
            /**
             * @description 정규화 전 입력. 스키마는 입력 상한(64자)만 둔다. 길이·문자·예약어(`TOO_SHORT`·`TOO_LONG`·`INVALID_FORMAT`·`RESERVED`)는
             *     서버가 앞뒤 공백을 지우고 NFC 정규화한 뒤 `^[가-힣A-Za-z0-9]{2,12}$`와 예약어 목록으로 판정한다.
             *     64자를 넘는 입력도 `TOO_LONG`이다.
             */
            nickname: string;
        };
        GuestSummary: {
            /** @description 아직 옮기지 않은, 결과가 정해진 게스트 경기 수(모든 게임 합계, 서버가 끝낸 forfeit 포함) */
            match_count: number;
        };
        GuestClaimResponse: {
            /** @description 옮긴 경기 수(모든 게임 합계) */
            migrated_count: number;
            /** @description 옮긴 경기가 있는 게임별 결과. 옮긴 것이 없으면 빈 배열. */
            games: components["schemas"]["GuestClaimGame"][];
        };
        GuestClaimGame: {
            game_id: components["schemas"]["GameIdValue"];
            migrated_count: number;
            elo: components["schemas"]["EloValue"];
            rated_match_count: number;
            /** @description 옮긴 뒤의 최고 버틴 시간(`completed` 경기만). 없으면 `null`. */
            best_survived_ms: number | null;
        };
        OpponentList: {
            items: components["schemas"]["Opponent"][];
        };
        /** @description 배포된 AI 상대(H-01 상대 카드) */
        Opponent: {
            opponent_id: components["schemas"]["OpponentIdValue"];
            /** @example 베테랑 고양이 */
            name: string;
            difficulty: components["schemas"]["Difficulty"];
            algorithm: components["schemas"]["Algorithm"];
            /** @description 한 줄 소개 */
            tagline: string;
            /** @description 화면이 캐릭터 그림을 고르는 키 */
            character_key: string;
            /** @description 배포 때 잰 고정 Elo. 없으면 `null`("Elo 배포 때 측정"). */
            elo: number | null;
            /** Format: date-time */
            deployed_at: string;
            model: components["schemas"]["OpponentModel"];
        };
        /** @description 브라우저 AI 실행값. 서버의 AI 입력 대조에도 같은 값을 쓴다. */
        OpponentModel: {
            /** @description 가중치 파일 주소(정적 파일, API 아님) */
            url: string;
            /** @description 층마다 `[입력 크기, 출력 크기]` */
            layers: number[][];
            rules_version: number;
            obs_size: number;
            num_actions: number;
            frame_skip: number;
            temperature: number;
            /** @description 반응 지연(틱) */
            reaction_delay: number;
        };
        /** @description 경기를 둘 때의 상대 정보. 재배포 뒤에도 지난 경기 표시가 바뀌지 않는다. */
        OpponentRef: {
            opponent_id: components["schemas"]["OpponentIdValue"];
            name: string;
            difficulty: components["schemas"]["Difficulty"];
            algorithm: components["schemas"]["Algorithm"];
        };
        MatchStartRequest: {
            opponent_id: components["schemas"]["OpponentIdValue"];
        };
        MatchStartResponse: {
            game_id: components["schemas"]["GameIdValue"];
            /** Format: uuid */
            match_id: string;
            /** @description 서버가 정한 시드(요청에서 받지 않는다) */
            seed: number;
            /**
             * Format: date-time
             * @description 서버가 시작을 받은 시각. 제출 기한은 이 시각 + 24시간.
             */
            started_at: string;
            user_side: components["schemas"]["UserSide"];
            opponent: components["schemas"]["OpponentRef"];
        };
        /** @description 올리는 리플레이(형식은 docs/api/ai-plan.md 6-2). 사용자 식별자와 시각을 넣지 않는다. */
        Replay: {
            game_id: components["schemas"]["GameIdValue"];
            /**
             * @description 리플레이 형식 버전(지금 2). 서버가 받지 않으면 `REPLAY_REJECTED`(`UNSUPPORTED_VERSION`).
             * @example 2
             */
            version: number;
            /** @description 그 게임의 규칙 버전. 경기 시작 때 서버가 기록한 값과 같아야 한다. */
            rules_version: number;
            /** @description 경기 시작 응답의 시드 */
            seed: number;
            /** @description 틱마다 1바이트(하위 4비트 유저 P1, 상위 4비트 AI P2)의 base64. 최대 108,000틱. */
            inputs: string;
        };
        MatchResultRequest: {
            end_reason: components["schemas"]["EndReason"];
            /** @description 화면 게임 코어의 규칙 버전. 서버 규칙과 다르면 `409 RULES_OUTDATED`. */
            rules_version: number;
            replay: components["schemas"]["Replay"];
        };
        /** @description 경기 기록. 결과 저장 응답·전적·리플레이에 같은 모양을 쓴다. */
        MatchRecord: {
            /** @description 우승(15점 선승) 여부. `result = win`과 같다. 포기는 `false`. */
            won: boolean;
            /** @description 버틴 시간. 일시정지를 뺀 실제 플레이 틱을 ms로 바꾼 값. 24시간 기한 초과 포기는 `null`이고 화면은 "—"로 보인다. */
            survived_ms: number | null;
            /** @description 유저 점수. 포기는 포기 시점 점수, 24시간 기한 초과 포기는 0. */
            user_score: number;
            ai_score: number;
        };
        /** @description 회원 경기의 Elo 변화(정수). `delta` = `after` − `before`(반올림한 값끼리). */
        EloChange: {
            before: components["schemas"]["EloValue"];
            after: components["schemas"]["EloValue"];
            delta: number;
        };
        /** @description 결과 저장 응답(R-01) */
        MatchResult: {
            game_id: components["schemas"]["GameIdValue"];
            /** Format: uuid */
            match_id: string;
            status: components["schemas"]["FinishedMatchStatus"];
            result: components["schemas"]["MatchOutcome"];
            /** Format: date-time */
            started_at: string;
            /** @description R-01 경기 시간. 리플레이 전체 틱을 `round(틱 × 1000 / 60)` ms로 바꾼 값 */
            duration_ms: number;
            user_side: components["schemas"]["UserSide"];
            record: components["schemas"]["MatchRecord"];
            /**
             * @description 이번 경기가 이 회원의 이 게임 최고 버틴 시간을 새로 세웠으면 `true`(같은 값은 `false`).
             *     회원의 `completed` 경기만 계산한다. 게스트 경기와 `forfeit` 경기는 항상 `false`.
             */
            is_best_survival: boolean;
            /** @description 회원 경기의 Elo 변화. 게스트 경기와 Elo 측정 전 상대와의 경기는 `null`. */
            elo: components["schemas"]["EloChange"] | null;
        };
        MyStats: {
            game_id: components["schemas"]["GameIdValue"];
            /** @description 그 게임의 현재 Elo(정수). 경기가 없으면 1000. */
            elo: number;
            /** @description 가장 최근 Elo 반영 경기의 증감. 없으면 `null`. */
            elo_delta_last: number | null;
            /** @description Elo에 반영된 회원 경기 수(포기 포함) */
            rated_match_count: number;
            wins: number;
            /** @description 패 수(포기 포함) */
            losses: number;
            /** @description 패 중 포기 수 */
            forfeits: number;
            win_rate: components["schemas"]["Rate"];
            recent10_win_rate: components["schemas"]["Rate"];
            /** @description 가장 최근 경기부터 이어진 승 수(패·포기에서 끊김) */
            current_streak: number;
            best_streak: number;
            /** @description `completed` 경기 중 가장 긴 버틴 시간. 없으면 `null`. */
            best_survived_ms: number | null;
        };
        MyMatchItem: {
            /** Format: uuid */
            match_id: string;
            /**
             * Format: date-time
             * @description 목록의 날짜·시간 칸(서버 시작 시각)
             */
            started_at: string;
            opponent: components["schemas"]["OpponentRef"];
            status: components["schemas"]["FinishedMatchStatus"];
            result: components["schemas"]["MatchOutcome"];
            record: components["schemas"]["MatchRecord"];
            /** @description 이 경기의 Elo 증감. Elo에 반영되지 않은 경기는 `null`. */
            elo_delta: number | null;
            /** @description 게스트 때 둔 경기를 옮긴 것이면 `true` */
            migrated_from_guest: boolean;
            /** @description 리플레이가 없거나 지워졌으면(1년 보관 만료) `false` */
            replay_available: boolean;
        };
        MyMatchList: {
            items: components["schemas"]["MyMatchItem"][];
            /** @description 다음 페이지 커서. 마지막 페이지면 `null`. */
            next_cursor: string | null;
        };
        /** @description 리플레이 조회 응답(V-01) */
        ReplayView: {
            game_id: components["schemas"]["GameIdValue"];
            /** Format: uuid */
            match_id: string;
            /** Format: date-time */
            started_at: string;
            opponent: components["schemas"]["OpponentRef"];
            result: components["schemas"]["MatchOutcome"];
            record: components["schemas"]["MatchRecord"];
            /** @description 리플레이 전체 프레임 수 */
            frames: number;
            /** @description 득점한 프레임 번호(이전·다음 득점 이동용) */
            point_frames: number[];
            replay: components["schemas"]["Replay"];
        };
        Leaderboard: {
            items: components["schemas"]["LeaderboardRow"][];
            next_cursor: string | null;
        };
        /** @description 리더보드 행. `kind`가 `user`면 `user` 객체, `ai`면 `ai` 객체가 있다. */
        LeaderboardRow: components["schemas"]["LeaderboardUserRow"] | components["schemas"]["LeaderboardAiRow"];
        LeaderboardUserRow: {
            /** @description 전체 순위(필터와 관계없이) */
            rank: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "user";
            elo: components["schemas"]["EloValue"];
            is_me: boolean;
            user: components["schemas"]["LeaderboardUser"];
        };
        LeaderboardAiRow: {
            rank: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "ai";
            elo: components["schemas"]["EloValue"];
            /** @description AI 행은 항상 `false` */
            is_me: boolean;
            ai: components["schemas"]["LeaderboardAi"];
        };
        /** @description 유저 행 값. `user_id`·전적은 주지 않는다. */
        LeaderboardUser: {
            nickname: string;
            rated_match_count: number;
            win_rate: components["schemas"]["Rate"];
            /** @description `completed` 경기 중 최고 버틴 시간. 없으면 `null`. */
            best_survived_ms: number | null;
            /** @description 그 회원이 그 게임 회원 경기에서 AI를 한 번이라도 이긴 적이 있는지(그 게임의 모든 AI 기준) */
            has_won_vs_ai: boolean;
        };
        LeaderboardAi: {
            opponent_id: components["schemas"]["OpponentIdValue"];
            name: string;
            difficulty: components["schemas"]["Difficulty"];
            algorithm: components["schemas"]["Algorithm"];
            /** @description 유저 승률. 그 AI(현재 배포)와 둔 회원 경기에서 유저가 이긴 비율. 포기는 유저 패, 게스트 경기는 세지 않는다. */
            user_win_rate: number | null;
            /** Format: date-time */
            deployed_at: string;
        };
        LeaderboardMe: {
            game_id: components["schemas"]["GameIdValue"];
            /** @description 전체 순위. 5경기 미만이거나 닉네임 전이면 `null`. */
            rank: number | null;
            elo: components["schemas"]["EloValue"];
            rated_match_count: number;
            /**
             * @description 순위에 오르는 데 필요한 경기 수
             * @constant
             */
            required_matches: 5;
            /** @description 리더보드 유저 행과 같은 정의. 순위가 없어도 준다. */
            has_won_vs_ai: boolean;
            /** @description 바로 위 행. 1위이거나 순위가 없으면 `null`. */
            above: components["schemas"]["LeaderboardAbove"] | null;
        };
        LeaderboardAbove: {
            /** @enum {string} */
            kind: "user" | "ai";
            /** @description AI면 상대 ID, 유저면 `null` */
            opponent_id: string | null;
            /** @description AI 이름 또는 유저 닉네임 */
            name: string;
            elo: components["schemas"]["EloValue"];
            /**
             * @description 바로 위 행의 정수 Elo − 내 정수 Elo(0 이상, 같은 정수 Elo면 0).
             *     1위이거나 순위가 없으면 `above` 자체가 `null`이므로 `elo_gap`도 없다(값이 있는 `above` 안에서는 정수).
             */
            elo_gap: number | null;
        };
    };
    responses: {
        /** @description 세션 없음·만료(회원 API), 회원 경기를 세션 없이 올림, 만료된 세션 쿠키로 경기 시작 */
        Unauthorized: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
        /** @description 경로 값만. 없는 `game_id`, 없는 경기, 남의 경기, 경로의 게임과 다른 경기, 지워진 리플레이 */
        NotFound: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
        /** @description 경로 변수 형식 오류 */
        PathValidationError: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
        /** @description 목록 쿼리·경로 변수 오류 */
        ListValidationError: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
        /** @description 호출 제한 초과 */
        RateLimited: {
            headers: {
                "Retry-After": components["headers"]["RetryAfter"];
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
        /** @description 서버 오류 */
        InternalError: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
    };
    parameters: {
        /**
         * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
         * @example volleyball
         */
        GameId: string;
        /**
         * @description 경기 ID(서버가 시작 때 발급한 UUID). UUID가 아니면 `422`(`INVALID_FORMAT`).
         * @example c7a4e210-0000-4000-8000-000000001001
         */
        MatchId: string;
        /**
         * @description 한 페이지 개수. 기본 50, 최대 100. 101 이상이면 `422`(`fields.limit` = `TOO_LARGE`), 0 이하·정수 아님은 `INVALID_FORMAT`.
         * @example 20
         */
        Limit: number;
        /**
         * @description 앞 응답의 `next_cursor`(불투명 문자열). 틀리면 `422`(`INVALID_FORMAT`).
         * @example synthetic-cursor-01
         */
        Cursor: string;
    };
    requestBodies: never;
    headers: {
        /** @description 새 세션 쿠키. 예: `__Host-gc_session=<token>; Path=/; Max-Age=2592000; HttpOnly; Secure; SameSite=Lax` */
        SetSessionCookie: string;
        /** @description 세션 쿠키 삭제. 예: `__Host-gc_session=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax` */
        ClearSessionCookie: string;
        /** @description 게스트 쿠키가 없던 브라우저에만 붙는다. 예: `__Host-gc_guest=<token>; Path=/; Max-Age=31536000; HttpOnly; Secure; SameSite=Lax`(1년, #23) */
        SetGuestCookie: string;
        /** @description 게스트 쿠키 삭제. 기록 이전 200(옮긴 경우)과 409 `GUEST_ALREADY_LINKED`에만 붙고 `GUEST_MIGRATION_EXPIRED`에는 붙지 않는다. 예: `__Host-gc_guest=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax` */
        ClearGuestCookie: string;
        /**
         * @description 다시 시도할 수 있을 때까지의 초
         * @example 60
         */
        RetryAfter: number;
    };
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    loginWithGoogle: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["LoginRequest"];
            };
        };
        responses: {
            /** @description 로그인 성공. 새 세션 쿠키를 준다. */
            200: {
                headers: {
                    "Set-Cookie": components["headers"]["SetSessionCookie"];
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["LoginResponse"];
                };
            };
            /** @description 구글 ID 토큰 검증 실패 */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description 입력 오류(`id_token` 없음) */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            429: components["responses"]["RateLimited"];
            500: components["responses"]["InternalError"];
        };
    };
    logout: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 로그아웃 완료(본문 없음). 세션 쿠키를 지운다. */
            204: {
                headers: {
                    "Set-Cookie": components["headers"]["ClearSessionCookie"];
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description `Origin` 확인 실패 */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            500: components["responses"]["InternalError"];
        };
    };
    getMe: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 회원 정보 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["User"];
                };
            };
            401: components["responses"]["Unauthorized"];
            500: components["responses"]["InternalError"];
        };
    };
    setNickname: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["NicknameRequest"];
            };
        };
        responses: {
            /** @description 저장 완료. `GET /me`와 같은 본문. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["User"];
                };
            };
            401: components["responses"]["Unauthorized"];
            /** @description 닉네임 중복, 또는 이미 닉네임을 정한 회원 */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description 닉네임 형식 오류. `fields.nickname`에 사유 하나. */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            429: components["responses"]["RateLimited"];
            500: components["responses"]["InternalError"];
        };
    };
    getGuestSummary: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 게스트 경기 수 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GuestSummary"];
                };
            };
            500: components["responses"]["InternalError"];
        };
    };
    claimGuestMatches: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 이전 완료(옮긴 수가 0이어도). 옮겼으면 게스트 쿠키를 지운다. */
            200: {
                headers: {
                    "Set-Cookie": components["headers"]["ClearGuestCookie"];
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GuestClaimResponse"];
                };
            };
            401: components["responses"]["Unauthorized"];
            /** @description 다른 회원에 이미 옮긴 게스트, 또는 세션 생성 10분이 지남 */
            409: {
                headers: {
                    "Set-Cookie": components["headers"]["ClearGuestCookie"];
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            500: components["responses"]["InternalError"];
        };
    };
    listOpponents: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 상대 목록 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OpponentList"];
                };
            };
            404: components["responses"]["NotFound"];
            422: components["responses"]["PathValidationError"];
            500: components["responses"]["InternalError"];
        };
    };
    startMatch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MatchStartRequest"];
            };
        };
        responses: {
            /** @description 경기 시작. 게스트 쿠키가 없었으면 새 게스트 쿠키를 준다. */
            201: {
                headers: {
                    "Set-Cookie": components["headers"]["SetGuestCookie"];
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MatchStartResponse"];
                };
            };
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["NotFound"];
            /** @description 입력 오류. 배포에 없는 `opponent_id`는 `UNKNOWN`(화면은 상대 목록을 다시 불러온다). */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            429: components["responses"]["RateLimited"];
            500: components["responses"]["InternalError"];
        };
    };
    submitMatchResult: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
                /**
                 * @description 경기 ID(서버가 시작 때 발급한 UUID). UUID가 아니면 `422`(`INVALID_FORMAT`).
                 * @example c7a4e210-0000-4000-8000-000000001001
                 */
                match_id: components["parameters"]["MatchId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MatchResultRequest"];
            };
        };
        responses: {
            /** @description 저장 완료(멱등 재전송이면 처음 결과) */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MatchResult"];
                };
            };
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["NotFound"];
            /** @description 주인이 다름, 이미 결과가 정해진 경기, 요청 규칙 버전이 서버와 다름. 화면은 보관 결과를 지운다. */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description 리플레이 검증 실패(`REPLAY_REJECTED`) 또는 입력 오류(`VALIDATION_ERROR`) */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            429: components["responses"]["RateLimited"];
            /** @description 서버 오류, 리플레이 저장소 오류. 경기는 `started`로 남으므로 같은 `match_id`로 다시 올린다. */
            500: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    getMyStats: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 전적 지표 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MyStats"];
                };
            };
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["PathValidationError"];
            500: components["responses"]["InternalError"];
        };
    };
    listMyMatches: {
        parameters: {
            query?: {
                /**
                 * @description 결과 필터. `loss`는 포기를 포함한다.
                 * @example all
                 */
                result?: components["schemas"]["MatchResultFilter"];
                /**
                 * @description 한 페이지 개수. 기본 50, 최대 100. 101 이상이면 `422`(`fields.limit` = `TOO_LARGE`), 0 이하·정수 아님은 `INVALID_FORMAT`.
                 * @example 20
                 */
                limit?: components["parameters"]["Limit"];
                /**
                 * @description 앞 응답의 `next_cursor`(불투명 문자열). 틀리면 `422`(`INVALID_FORMAT`).
                 * @example synthetic-cursor-01
                 */
                cursor?: components["parameters"]["Cursor"];
            };
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 경기 목록 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MyMatchList"];
                };
            };
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["ListValidationError"];
            500: components["responses"]["InternalError"];
        };
    };
    getMyMatchReplay: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
                /**
                 * @description 경기 ID(서버가 시작 때 발급한 UUID). UUID가 아니면 `422`(`INVALID_FORMAT`).
                 * @example c7a4e210-0000-4000-8000-000000001001
                 */
                match_id: components["parameters"]["MatchId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 리플레이 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReplayView"];
                };
            };
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["PathValidationError"];
            500: components["responses"]["InternalError"];
        };
    };
    getLeaderboard: {
        parameters: {
            query?: {
                /**
                 * @description 행 종류 필터
                 * @example all
                 */
                filter?: components["schemas"]["LeaderboardFilter"];
                /**
                 * @description 한 페이지 개수. 기본 50, 최대 100. 101 이상이면 `422`(`fields.limit` = `TOO_LARGE`), 0 이하·정수 아님은 `INVALID_FORMAT`.
                 * @example 20
                 */
                limit?: components["parameters"]["Limit"];
                /**
                 * @description 앞 응답의 `next_cursor`(불투명 문자열). 틀리면 `422`(`INVALID_FORMAT`).
                 * @example synthetic-cursor-01
                 */
                cursor?: components["parameters"]["Cursor"];
            };
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 리더보드 한 페이지 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Leaderboard"];
                };
            };
            404: components["responses"]["NotFound"];
            422: components["responses"]["ListValidationError"];
            500: components["responses"]["InternalError"];
        };
    };
    getMyLeaderboardCard: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /**
                 * @description 게임 ID. 소문자·숫자·`-`만. 등록되지 않았으면 `404`, 형식이 틀리면 `422`(`INVALID_FORMAT`).
                 * @example volleyball
                 */
                game_id: components["parameters"]["GameId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 내 순위 카드 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["LeaderboardMe"];
                };
            };
            401: components["responses"]["Unauthorized"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["PathValidationError"];
            500: components["responses"]["InternalError"];
        };
    };
}
