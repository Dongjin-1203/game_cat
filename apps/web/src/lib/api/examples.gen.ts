// 자동 생성 파일. 손으로 고치지 않는다. 원본: openapi.yaml, 명령: npm run api:mock
import type { components } from "./schema";

type S = components["schemas"];

/** operationId → HTTP 상태 → 예시 이름 → 응답 본문 */
export const apiExamples = {
  loginWithGoogle: {
    "200": {
      "first_login": {"user":{"user_id":"8f1c2a7e-0000-4000-8000-000000000001","nickname":null},"is_new_user":true} satisfies S["LoginResponse"],
      "returning_user": {"user":{"user_id":"8f1c2a7e-0000-4000-8000-000000000001","nickname":"테스트냥01"},"is_new_user":false} satisfies S["LoginResponse"],
    },
    "401": {
      "invalid_credentials": {"code":"INVALID_CREDENTIALS","message":"google id token could not be verified"} satisfies S["Error"],
    },
    "422": {
      "required": {"code":"VALIDATION_ERROR","message":"id_token is required","fields":{"id_token":"REQUIRED"}} satisfies S["Error"],
    },
    "429": {
      "rate_limited": {"code":"RATE_LIMITED","message":"too many requests"} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  logout: {
    "401": {
      "origin_rejected": {"code":"UNAUTHORIZED","message":"origin is not allowed"} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  getMe: {
    "200": {
      "with_nickname": {"user_id":"8f1c2a7e-0000-4000-8000-000000000001","nickname":"테스트냥01"} satisfies S["User"],
      "without_nickname": {"user_id":"8f1c2a7e-0000-4000-8000-000000000001","nickname":null} satisfies S["User"],
    },
    "401": {
      "unauthorized": {"code":"UNAUTHORIZED","message":"login required"} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  deleteMe: {
    "401": {
      "unauthorized": {"code":"UNAUTHORIZED","message":"login required"} satisfies S["Error"],
    },
    "409": {
      "account_mismatch": {"code":"ACCOUNT_MISMATCH","message":"user_id does not match the logged-in account"} satisfies S["Error"],
    },
    "422": {
      "confirm_required": {"code":"VALIDATION_ERROR","message":"confirm is required","fields":{"confirm":"REQUIRED"}} satisfies S["Error"],
      "confirm_and_user_id_required": {"code":"VALIDATION_ERROR","message":"confirm is required","fields":{"confirm":"REQUIRED","user_id":"REQUIRED"}} satisfies S["Error"],
      "user_id_required": {"code":"VALIDATION_ERROR","message":"user_id is invalid","fields":{"user_id":"REQUIRED"}} satisfies S["Error"],
      "user_id_invalid_format": {"code":"VALIDATION_ERROR","message":"user_id is invalid","fields":{"user_id":"INVALID_FORMAT"}} satisfies S["Error"],
    },
    "429": {
      "rate_limited": {"code":"RATE_LIMITED","message":"too many requests"} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  setNickname: {
    "200": {
      "saved": {"user_id":"8f1c2a7e-0000-4000-8000-000000000001","nickname":"테스트냥01"} satisfies S["User"],
    },
    "401": {
      "unauthorized": {"code":"UNAUTHORIZED","message":"login required"} satisfies S["Error"],
    },
    "409": {
      "nickname_taken": {"code":"NICKNAME_TAKEN","message":"nickname is already taken"} satisfies S["Error"],
      "nickname_already_set": {"code":"NICKNAME_ALREADY_SET","message":"nickname is already set"} satisfies S["Error"],
    },
    "422": {
      "required": {"code":"VALIDATION_ERROR","message":"nickname is required","fields":{"nickname":"REQUIRED"}} satisfies S["Error"],
      "too_short": {"code":"VALIDATION_ERROR","message":"nickname must be 2-12 characters","fields":{"nickname":"TOO_SHORT"}} satisfies S["Error"],
      "too_long": {"code":"VALIDATION_ERROR","message":"nickname must be 2-12 characters","fields":{"nickname":"TOO_LONG"}} satisfies S["Error"],
      "invalid_format": {"code":"VALIDATION_ERROR","message":"nickname allows hangul, latin letters and digits only","fields":{"nickname":"INVALID_FORMAT"}} satisfies S["Error"],
      "reserved": {"code":"VALIDATION_ERROR","message":"nickname is reserved","fields":{"nickname":"RESERVED"}} satisfies S["Error"],
    },
    "429": {
      "rate_limited": {"code":"RATE_LIMITED","message":"too many requests"} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  getGuestSummary: {
    "200": {
      "has_matches": {"match_count":3} satisfies S["GuestSummary"],
      "no_cookie": {"match_count":0} satisfies S["GuestSummary"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  claimGuestMatches: {
    "200": {
      "migrated": {"migrated_count":3,"games":[{"game_id":"volleyball","migrated_count":3,"elo":1042,"rated_match_count":15,"best_survived_ms":241800}]} satisfies S["GuestClaimResponse"],
      "nothing_to_migrate": {"migrated_count":0,"games":[]} satisfies S["GuestClaimResponse"],
    },
    "401": {
      "unauthorized": {"code":"UNAUTHORIZED","message":"login required"} satisfies S["Error"],
    },
    "409": {
      "guest_already_linked": {"code":"GUEST_ALREADY_LINKED","message":"guest records are linked to another account"} satisfies S["Error"],
      "guest_migration_expired": {"code":"GUEST_MIGRATION_EXPIRED","message":"guest migration is only allowed within 10 minutes after login"} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  listOpponents: {
    "200": {
      "deployed": {"items":[{"opponent_id":"volley-easy","name":"아기 고양이","difficulty":"easy","algorithm":"dqn","tagline":"공만 보면 일단 달려들고 보는 새내기","character_key":"kitten","elo":null,"deployed_at":"2026-12-17T01:00:00Z","model":{"url":"/models/volley-easy-1f670123.bin","layers":[[20,256],[256,256],[256,9]],"rules_version":3,"obs_size":20,"num_actions":9,"frame_skip":4,"temperature":0.3,"reaction_delay":8}},{"opponent_id":"volley-hard","name":"베테랑 고양이","difficulty":"hard","algorithm":"dqn","tagline":"빈틈을 놓치지 않고 스파이크를 꽂는다","character_key":"veteran","elo":1258,"deployed_at":"2026-12-17T01:00:00Z","model":{"url":"/models/volley-hard-1f670123.bin","layers":[[20,256],[256,256],[256,9]],"rules_version":3,"obs_size":20,"num_actions":9,"frame_skip":4,"temperature":0,"reaction_delay":4}}]} satisfies S["OpponentList"],
      "empty": {"items":[]} satisfies S["OpponentList"],
    },
    "404": {
      "not_found": {"code":"NOT_FOUND","message":"resource not found"} satisfies S["Error"],
    },
    "422": {
      "invalid_game_id": {"code":"VALIDATION_ERROR","message":"game_id has an invalid format","fields":{"game_id":"INVALID_FORMAT"}} satisfies S["Error"],
      "invalid_match_id": {"code":"VALIDATION_ERROR","message":"match_id must be a uuid","fields":{"match_id":"INVALID_FORMAT"}} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  startMatch: {
    "201": {
      "started": {"game_id":"volleyball","match_id":"c7a4e210-0000-4000-8000-000000001001","seed":424242,"started_at":"2026-12-23T05:02:00Z","user_side":"left","opponent":{"opponent_id":"volley-hard","name":"베테랑 고양이","difficulty":"hard","algorithm":"dqn"}} satisfies S["MatchStartResponse"],
    },
    "401": {
      "unauthorized": {"code":"UNAUTHORIZED","message":"login required"} satisfies S["Error"],
    },
    "404": {
      "not_found": {"code":"NOT_FOUND","message":"resource not found"} satisfies S["Error"],
    },
    "422": {
      "unknown_opponent": {"code":"VALIDATION_ERROR","message":"opponent is not deployed","fields":{"opponent_id":"UNKNOWN"}} satisfies S["Error"],
      "invalid_opponent_id": {"code":"VALIDATION_ERROR","message":"opponent_id has an invalid format","fields":{"opponent_id":"INVALID_FORMAT"}} satisfies S["Error"],
    },
    "429": {
      "rate_limited": {"code":"RATE_LIMITED","message":"too many requests"} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  submitMatchResult: {
    "200": {
      "member_win": {"game_id":"volleyball","match_id":"c7a4e210-0000-4000-8000-000000001001","status":"completed","result":"win","started_at":"2026-12-23T05:02:00Z","duration_ms":180200,"user_side":"left","record":{"won":true,"survived_ms":180200,"user_score":15,"ai_score":12},"is_best_survival":true,"elo":{"before":1180,"after":1196,"delta":16}} satisfies S["MatchResult"],
      "member_forfeit": {"game_id":"volleyball","match_id":"c7a4e210-0000-4000-8000-000000001002","status":"forfeit","result":"loss","started_at":"2026-12-23T05:20:00Z","duration_ms":95000,"user_side":"left","record":{"won":false,"survived_ms":95000,"user_score":7,"ai_score":5},"is_best_survival":false,"elo":{"before":1196,"after":1171,"delta":-25}} satisfies S["MatchResult"],
      "member_time_limit_forfeit": {"game_id":"volleyball","match_id":"c7a4e210-0000-4000-8000-000000001003","status":"forfeit","result":"loss","started_at":"2026-12-23T06:00:00Z","duration_ms":1800000,"user_side":"left","record":{"won":false,"survived_ms":1800000,"user_score":11,"ai_score":13},"is_best_survival":false,"elo":{"before":1171,"after":1160,"delta":-11}} satisfies S["MatchResult"],
      "guest_completed": {"game_id":"volleyball","match_id":"c7a4e210-0000-4000-8000-000000002001","status":"completed","result":"loss","started_at":"2026-12-23T07:00:00Z","duration_ms":168500,"user_side":"left","record":{"won":false,"survived_ms":168500,"user_score":4,"ai_score":15},"is_best_survival":false,"elo":null} satisfies S["MatchResult"],
      "guest_time_limit_forfeit": {"game_id":"volleyball","match_id":"c7a4e210-0000-4000-8000-000000002002","status":"forfeit","result":"loss","started_at":"2026-12-23T07:10:00Z","duration_ms":1800000,"user_side":"left","record":{"won":false,"survived_ms":1800000,"user_score":12,"ai_score":14},"is_best_survival":false,"elo":null} satisfies S["MatchResult"],
    },
    "401": {
      "unauthorized": {"code":"UNAUTHORIZED","message":"login required"} satisfies S["Error"],
    },
    "404": {
      "not_found": {"code":"NOT_FOUND","message":"resource not found"} satisfies S["Error"],
    },
    "409": {
      "match_owner_mismatch": {"code":"MATCH_OWNER_MISMATCH","message":"match was started by another owner"} satisfies S["Error"],
      "match_already_recorded": {"code":"MATCH_ALREADY_RECORDED","message":"match result is already recorded"} satisfies S["Error"],
      "rules_outdated": {"code":"RULES_OUTDATED","message":"rules_version does not match the server"} satisfies S["Error"],
    },
    "422": {
      "replay_mismatch": {"code":"REPLAY_REJECTED","message":"replay was rejected","fields":{"replay":"MISMATCH"}} satisfies S["Error"],
      "replay_unsupported_version": {"code":"REPLAY_REJECTED","message":"replay format version is not supported","fields":{"replay":"UNSUPPORTED_VERSION"}} satisfies S["Error"],
      "inputs_too_long": {"code":"VALIDATION_ERROR","message":"replay is longer than 108000 frames","fields":{"replay.inputs":"TOO_LONG"}} satisfies S["Error"],
      "guest_forfeit_not_allowed": {"code":"VALIDATION_ERROR","message":"guests cannot submit a forfeit","fields":{"end_reason":"NOT_ALLOWED"}} satisfies S["Error"],
      "invalid_replay_game_id": {"code":"VALIDATION_ERROR","message":"replay.game_id has an invalid format","fields":{"replay.game_id":"INVALID_FORMAT"}} satisfies S["Error"],
      "invalid_replay_inputs": {"code":"VALIDATION_ERROR","message":"replay.inputs must be base64","fields":{"replay.inputs":"INVALID_FORMAT"}} satisfies S["Error"],
      "invalid_end_reason": {"code":"VALIDATION_ERROR","message":"unsupported end_reason value","fields":{"end_reason":"INVALID_FORMAT"}} satisfies S["Error"],
      "unknown_replay_game": {"code":"VALIDATION_ERROR","message":"replay game is not registered","fields":{"replay.game_id":"UNKNOWN"}} satisfies S["Error"],
    },
    "429": {
      "rate_limited": {"code":"RATE_LIMITED","message":"too many requests"} satisfies S["Error"],
    },
    "500": {
      "storage_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  getMyStats: {
    "200": {
      "active": {"game_id":"volleyball","elo":1196,"elo_delta_last":16,"rated_match_count":12,"wins":7,"losses":5,"forfeits":1,"win_rate":0.583,"recent10_win_rate":0.6,"current_streak":3,"best_streak":4,"best_survived_ms":241800} satisfies S["MyStats"],
      "no_matches": {"game_id":"volleyball","elo":1000,"elo_delta_last":null,"rated_match_count":0,"wins":0,"losses":0,"forfeits":0,"win_rate":null,"recent10_win_rate":null,"current_streak":0,"best_streak":0,"best_survived_ms":null} satisfies S["MyStats"],
    },
    "401": {
      "unauthorized": {"code":"UNAUTHORIZED","message":"login required"} satisfies S["Error"],
    },
    "404": {
      "not_found": {"code":"NOT_FOUND","message":"resource not found"} satisfies S["Error"],
    },
    "422": {
      "invalid_game_id": {"code":"VALIDATION_ERROR","message":"game_id has an invalid format","fields":{"game_id":"INVALID_FORMAT"}} satisfies S["Error"],
      "invalid_match_id": {"code":"VALIDATION_ERROR","message":"match_id must be a uuid","fields":{"match_id":"INVALID_FORMAT"}} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  listMyMatches: {
    "200": {
      "page": {"items":[{"match_id":"c7a4e210-0000-4000-8000-000000001001","started_at":"2026-12-23T05:02:00Z","opponent":{"opponent_id":"volley-hard","name":"베테랑 고양이","difficulty":"hard","algorithm":"dqn"},"status":"completed","result":"win","record":{"won":true,"survived_ms":180200,"user_score":15,"ai_score":12},"elo_delta":16,"migrated_from_guest":false,"replay_available":true},{"match_id":"c7a4e210-0000-4000-8000-000000001000","started_at":"2026-12-23T04:38:00Z","opponent":{"opponent_id":"volley-normal","name":"훈련생 고양이","difficulty":"normal","algorithm":"dqn"},"status":"forfeit","result":"loss","record":{"won":false,"survived_ms":62000,"user_score":4,"ai_score":9},"elo_delta":-21,"migrated_from_guest":false,"replay_available":true},{"match_id":"c7a4e210-0000-4000-8000-000000000999","started_at":"2026-12-22T12:00:00Z","opponent":{"opponent_id":"volley-normal","name":"훈련생 고양이","difficulty":"normal","algorithm":"dqn"},"status":"forfeit","result":"loss","record":{"won":false,"survived_ms":1800000,"user_score":11,"ai_score":13},"elo_delta":-11,"migrated_from_guest":true,"replay_available":true},{"match_id":"c7a4e210-0000-4000-8000-000000000998","started_at":"2026-12-21T09:00:00Z","opponent":{"opponent_id":"volley-normal","name":"훈련생 고양이","difficulty":"normal","algorithm":"dqn"},"status":"forfeit","result":"loss","record":{"won":false,"survived_ms":null,"user_score":0,"ai_score":0},"elo_delta":-30,"migrated_from_guest":false,"replay_available":false}],"next_cursor":"synthetic-cursor-01"} satisfies S["MyMatchList"],
      "empty": {"items":[],"next_cursor":null} satisfies S["MyMatchList"],
    },
    "401": {
      "unauthorized": {"code":"UNAUTHORIZED","message":"login required"} satisfies S["Error"],
    },
    "404": {
      "not_found": {"code":"NOT_FOUND","message":"resource not found"} satisfies S["Error"],
    },
    "422": {
      "limit_too_large": {"code":"VALIDATION_ERROR","message":"limit must be 100 or less","fields":{"limit":"TOO_LARGE"}} satisfies S["Error"],
      "invalid_filter": {"code":"VALIDATION_ERROR","message":"unsupported filter value","fields":{"filter":"INVALID_FORMAT"}} satisfies S["Error"],
      "invalid_result_filter": {"code":"VALIDATION_ERROR","message":"unsupported result value","fields":{"result":"INVALID_FORMAT"}} satisfies S["Error"],
      "invalid_cursor": {"code":"VALIDATION_ERROR","message":"cursor is invalid","fields":{"cursor":"INVALID_FORMAT"}} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  deleteMyMatches: {
    "401": {
      "unauthorized": {"code":"UNAUTHORIZED","message":"login required"} satisfies S["Error"],
    },
    "404": {
      "not_found": {"code":"NOT_FOUND","message":"resource not found"} satisfies S["Error"],
    },
    "409": {
      "account_mismatch": {"code":"ACCOUNT_MISMATCH","message":"user_id does not match the logged-in account"} satisfies S["Error"],
    },
    "422": {
      "confirm_required": {"code":"VALIDATION_ERROR","message":"confirm is required","fields":{"confirm":"REQUIRED"}} satisfies S["Error"],
      "confirm_and_user_id_required": {"code":"VALIDATION_ERROR","message":"confirm is required","fields":{"confirm":"REQUIRED","user_id":"REQUIRED"}} satisfies S["Error"],
      "user_id_required": {"code":"VALIDATION_ERROR","message":"user_id is invalid","fields":{"user_id":"REQUIRED"}} satisfies S["Error"],
      "user_id_invalid_format": {"code":"VALIDATION_ERROR","message":"user_id is invalid","fields":{"user_id":"INVALID_FORMAT"}} satisfies S["Error"],
      "invalid_game_id": {"code":"VALIDATION_ERROR","message":"game_id has an invalid format","fields":{"game_id":"INVALID_FORMAT"}} satisfies S["Error"],
    },
    "429": {
      "rate_limited": {"code":"RATE_LIMITED","message":"too many requests"} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  getMyMatchReplay: {
    "200": {
      "replay": {"game_id":"volleyball","match_id":"c7a4e210-0000-4000-8000-000000001001","started_at":"2026-12-23T05:02:00Z","opponent":{"opponent_id":"volley-hard","name":"베테랑 고양이","difficulty":"hard","algorithm":"dqn"},"status":"completed","result":"win","user_side":"left","record":{"won":true,"survived_ms":180200,"user_score":15,"ai_score":12},"frames":10812,"point_frames":[640,1322,2050],"replay":{"game_id":"volleyball","version":2,"rules_version":3,"seed":424242,"inputs":"AAECAwQFBgcICQ=="}} satisfies S["ReplayView"],
      "time_limit_forfeit": {"game_id":"volleyball","match_id":"c7a4e210-0000-4000-8000-000000001003","started_at":"2026-12-23T06:00:00Z","opponent":{"opponent_id":"volley-hard","name":"베테랑 고양이","difficulty":"hard","algorithm":"dqn"},"status":"forfeit","result":"loss","user_side":"left","record":{"won":false,"survived_ms":1800000,"user_score":11,"ai_score":13},"frames":108000,"point_frames":[3100,9800,15020],"replay":{"game_id":"volleyball","version":2,"rules_version":3,"seed":515151,"inputs":"AAECAwQFBgcICQ=="}} satisfies S["ReplayView"],
      "user_forfeit": {"game_id":"volleyball","match_id":"c7a4e210-0000-4000-8000-000000001002","started_at":"2026-12-23T05:20:00Z","opponent":{"opponent_id":"volley-hard","name":"베테랑 고양이","difficulty":"hard","algorithm":"dqn"},"status":"forfeit","result":"loss","user_side":"left","record":{"won":false,"survived_ms":95000,"user_score":7,"ai_score":5},"frames":5700,"point_frames":[420,1190,2005],"replay":{"game_id":"volleyball","version":2,"rules_version":3,"seed":616161,"inputs":"AAECAwQFBgcICQ=="}} satisfies S["ReplayView"],
    },
    "401": {
      "unauthorized": {"code":"UNAUTHORIZED","message":"login required"} satisfies S["Error"],
    },
    "404": {
      "not_found": {"code":"NOT_FOUND","message":"resource not found"} satisfies S["Error"],
    },
    "422": {
      "invalid_game_id": {"code":"VALIDATION_ERROR","message":"game_id has an invalid format","fields":{"game_id":"INVALID_FORMAT"}} satisfies S["Error"],
      "invalid_match_id": {"code":"VALIDATION_ERROR","message":"match_id must be a uuid","fields":{"match_id":"INVALID_FORMAT"}} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  getLeaderboard: {
    "200": {
      "all": {"items":[{"rank":1,"kind":"ai","elo":1746,"is_me":false,"ai":{"opponent_id":"volley-champion","name":"챔피언 고양이","difficulty":"champion","algorithm":"dqn","user_win_rate":0.04,"deployed_at":"2026-12-17T01:00:00Z"}},{"rank":2,"kind":"user","elo":1320,"is_me":false,"user":{"nickname":"테스트냥02","rated_match_count":18,"win_rate":0.611,"best_survived_ms":252000,"has_won_vs_ai":true}},{"rank":3,"kind":"ai","elo":1258,"is_me":false,"ai":{"opponent_id":"volley-hard","name":"베테랑 고양이","difficulty":"hard","algorithm":"dqn","user_win_rate":0.21,"deployed_at":"2026-12-17T01:00:00Z"}},{"rank":4,"kind":"user","elo":1196,"is_me":true,"user":{"nickname":"테스트냥01","rated_match_count":12,"win_rate":0.583,"best_survived_ms":241800,"has_won_vs_ai":true}},{"rank":5,"kind":"user","elo":1104,"is_me":false,"user":{"nickname":"테스트냥03","rated_match_count":6,"win_rate":0.167,"best_survived_ms":null,"has_won_vs_ai":false}}],"next_cursor":"synthetic-cursor-02"} satisfies S["Leaderboard"],
      "guest_view": {"items":[{"rank":1,"kind":"ai","elo":1746,"is_me":false,"ai":{"opponent_id":"volley-champion","name":"챔피언 고양이","difficulty":"champion","algorithm":"dqn","user_win_rate":0.04,"deployed_at":"2026-12-17T01:00:00Z"}},{"rank":2,"kind":"user","elo":1320,"is_me":false,"user":{"nickname":"테스트냥02","rated_match_count":18,"win_rate":0.611,"best_survived_ms":252000,"has_won_vs_ai":true}},{"rank":3,"kind":"ai","elo":1258,"is_me":false,"ai":{"opponent_id":"volley-hard","name":"베테랑 고양이","difficulty":"hard","algorithm":"dqn","user_win_rate":0.21,"deployed_at":"2026-12-17T01:00:00Z"}},{"rank":4,"kind":"user","elo":1196,"is_me":false,"user":{"nickname":"테스트냥01","rated_match_count":12,"win_rate":0.583,"best_survived_ms":241800,"has_won_vs_ai":true}},{"rank":5,"kind":"user","elo":1104,"is_me":false,"user":{"nickname":"테스트냥03","rated_match_count":6,"win_rate":0.167,"best_survived_ms":null,"has_won_vs_ai":false}}],"next_cursor":"synthetic-cursor-02"} satisfies S["Leaderboard"],
      "filter_user": {"items":[{"rank":2,"kind":"user","elo":1320,"is_me":false,"user":{"nickname":"테스트냥02","rated_match_count":18,"win_rate":0.611,"best_survived_ms":252000,"has_won_vs_ai":true}},{"rank":4,"kind":"user","elo":1196,"is_me":true,"user":{"nickname":"테스트냥01","rated_match_count":12,"win_rate":0.583,"best_survived_ms":241800,"has_won_vs_ai":true}},{"rank":5,"kind":"user","elo":1104,"is_me":false,"user":{"nickname":"테스트냥03","rated_match_count":6,"win_rate":0.167,"best_survived_ms":null,"has_won_vs_ai":false}}],"next_cursor":null} satisfies S["Leaderboard"],
      "filter_ai": {"items":[{"rank":1,"kind":"ai","elo":1746,"is_me":false,"ai":{"opponent_id":"volley-champion","name":"챔피언 고양이","difficulty":"champion","algorithm":"dqn","user_win_rate":0.04,"deployed_at":"2026-12-17T01:00:00Z"}},{"rank":3,"kind":"ai","elo":1258,"is_me":false,"ai":{"opponent_id":"volley-hard","name":"베테랑 고양이","difficulty":"hard","algorithm":"dqn","user_win_rate":0.21,"deployed_at":"2026-12-17T01:00:00Z"}}],"next_cursor":null} satisfies S["Leaderboard"],
      "empty": {"items":[],"next_cursor":null} satisfies S["Leaderboard"],
    },
    "404": {
      "not_found": {"code":"NOT_FOUND","message":"resource not found"} satisfies S["Error"],
    },
    "422": {
      "limit_too_large": {"code":"VALIDATION_ERROR","message":"limit must be 100 or less","fields":{"limit":"TOO_LARGE"}} satisfies S["Error"],
      "invalid_filter": {"code":"VALIDATION_ERROR","message":"unsupported filter value","fields":{"filter":"INVALID_FORMAT"}} satisfies S["Error"],
      "invalid_result_filter": {"code":"VALIDATION_ERROR","message":"unsupported result value","fields":{"result":"INVALID_FORMAT"}} satisfies S["Error"],
      "invalid_cursor": {"code":"VALIDATION_ERROR","message":"cursor is invalid","fields":{"cursor":"INVALID_FORMAT"}} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
  getMyLeaderboardCard: {
    "200": {
      "ranked_below_ai": {"game_id":"volleyball","rank":4,"elo":1196,"rated_match_count":12,"required_matches":5,"has_won_vs_ai":true,"above":{"kind":"ai","opponent_id":"volley-hard","name":"베테랑 고양이","elo":1258,"elo_gap":62}} satisfies S["LeaderboardMe"],
      "ranked_below_user": {"game_id":"volleyball","rank":3,"elo":1320,"rated_match_count":20,"required_matches":5,"has_won_vs_ai":true,"above":{"kind":"user","opponent_id":null,"name":"테스트냥02","elo":1320,"elo_gap":0}} satisfies S["LeaderboardMe"],
      "first_place": {"game_id":"volleyball","rank":1,"elo":1801,"rated_match_count":40,"required_matches":5,"has_won_vs_ai":true,"above":null} satisfies S["LeaderboardMe"],
      "unranked": {"game_id":"volleyball","rank":null,"elo":1042,"rated_match_count":3,"required_matches":5,"has_won_vs_ai":false,"above":null} satisfies S["LeaderboardMe"],
    },
    "401": {
      "unauthorized": {"code":"UNAUTHORIZED","message":"login required"} satisfies S["Error"],
    },
    "404": {
      "not_found": {"code":"NOT_FOUND","message":"resource not found"} satisfies S["Error"],
    },
    "422": {
      "invalid_game_id": {"code":"VALIDATION_ERROR","message":"game_id has an invalid format","fields":{"game_id":"INVALID_FORMAT"}} satisfies S["Error"],
      "invalid_match_id": {"code":"VALIDATION_ERROR","message":"match_id must be a uuid","fields":{"match_id":"INVALID_FORMAT"}} satisfies S["Error"],
    },
    "500": {
      "internal_error": {"code":"INTERNAL_ERROR","message":"internal error"} satisfies S["Error"],
    },
  },
};
