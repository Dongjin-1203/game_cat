"""라우트의 OpenAPI 선언 조각(응답 코드·헤더·보안). openapi.yaml과 같은 모양을 만든다."""

from __future__ import annotations

from typing import Any

from game_cat_api.schemas import Error

SESSION = {"sessionCookie": []}
GUEST = {"guestCookie": []}
ANON: dict[str, list[str]] = {}

SET_SESSION_COOKIE = {"Set-Cookie": {"description": "새 세션 쿠키", "schema": {"type": "string"}}}
CLEAR_SESSION_COOKIE = {
    "Set-Cookie": {"description": "세션 쿠키 삭제", "schema": {"type": "string"}}
}
SET_GUEST_COOKIE = {
    "Set-Cookie": {"description": "게스트 쿠키가 없던 브라우저에만", "schema": {"type": "string"}}
}
CLEAR_GUEST_COOKIE = {
    "Set-Cookie": {"description": "게스트 쿠키 삭제", "schema": {"type": "string"}}
}
RETRY_AFTER = {
    "Retry-After": {
        "description": "다시 시도할 수 있을 때까지의 초",
        "schema": {"type": "integer", "minimum": 1},
    }
}

_DESCRIPTIONS = {
    401: "세션 없음·만료",
    404: "경로 값이 없음",
    409: "충돌",
    422: "입력 오류",
    429: "호출 제한 초과",
    500: "서버 오류",
}


def errors(*codes: int, headers: dict[int, dict[str, Any]] | None = None) -> dict[int | str, Any]:
    """Error 본문을 쓰는 응답 선언. 429에는 Retry-After 헤더를 붙인다."""
    out: dict[int | str, Any] = {}
    for code in codes:
        entry: dict[str, Any] = {"model": Error, "description": _DESCRIPTIONS.get(code, "오류")}
        extra = dict((headers or {}).get(code, {}))
        if code == 429:
            extra.update(RETRY_AFTER)
        if extra:
            entry["headers"] = extra
        out[code] = entry
    return out


def required_body(security_extra: dict[str, Any]) -> dict[str, Any]:
    """처리기에서 직접 확인하느라 기본값을 둔 본문을 문서에는 필수로 적는다."""
    return {**security_extra, "requestBody": {"required": True}}


def security(*alternatives: dict[str, list[str]]) -> dict[str, Any]:
    return {"security": list(alternatives)}
