"""오류 응답. 모든 오류 본문은 `{ code, message, fields? }`(openapi.yaml Error 스키마)다.

- FastAPI 기본 422 본문은 받은 값(`input`)을 되돌려 주므로 쓰지 않고 칸별 사유 코드로 바꾼다.
- 500에는 내부 정보를 넣지 않는다. 로그에는 경로·상태·오류 코드만 남긴다(back-model.md 8절).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("game_cat_api")

# 칸 이름을 붙이는 위치. 경로·쿼리·본문 모두 칸 이름만 쓴다(예: replay.inputs).
_LOCATIONS = {"body", "query", "path", "header", "cookie"}

# pydantic 오류 종류 → 사유 코드. 여기 없는 종류는 INVALID_FORMAT.
_REASONS = {
    "missing": "REQUIRED",
    "string_too_long": "TOO_LONG",
    "too_long": "TOO_LONG",
    "too_short": "TOO_SHORT",
    "string_too_short": "TOO_SHORT",
}


class ApiError(Exception):
    """처리기에서 던지면 Error 본문으로 바뀐다."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        fields: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.fields = fields
        self.headers = headers or {}


def validation_error(field: str, reason: str, message: str) -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", message, {field: reason})


def not_found() -> ApiError:
    return ApiError(404, "NOT_FOUND", "resource not found")


def unauthorized(message: str = "login required") -> ApiError:
    return ApiError(401, "UNAUTHORIZED", message)


def replay_rejected(reason: str = "MISMATCH") -> ApiError:
    message = (
        "replay format version is not supported"
        if reason == "UNSUPPORTED_VERSION"
        else "replay was rejected"
    )
    return ApiError(422, "REPLAY_REJECTED", message, {"replay": reason})


def error_body(code: str, message: str, fields: dict[str, str] | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message}
    if fields:
        body["fields"] = fields
    return body


def _field_name(loc: Sequence[Any]) -> str:
    parts = [str(p) for p in loc]
    if parts and parts[0] in _LOCATIONS:
        parts = parts[1:]
    return ".".join(parts) or "body"


def _reason(error: dict[str, Any]) -> str:
    kind = str(error.get("type", ""))
    loc = tuple(error.get("loc", ()))
    if kind == "less_than_equal" and loc[-1:] == ("limit",):
        return "TOO_LARGE"
    if kind.startswith("gc_"):
        # 직접 만든 오류 종류(예: gc_too_long)는 접두어를 떼면 사유 코드다.
        return kind[3:].upper()
    if error.get("input", ...) is None and kind.endswith("_type"):
        # null을 보낸 필수 칸은 비어 있는 것으로 본다.
        return "REQUIRED"
    return _REASONS.get(kind, "INVALID_FORMAT")


def fields_from_validation(errors: Sequence[dict[str, Any]]) -> dict[str, str]:
    fields: dict[str, str] = {}
    for error in errors:
        fields.setdefault(_field_name(error.get("loc", ())), _reason(error))
    return fields


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            error_body(exc.code, exc.message, exc.fields),
            status_code=exc.status,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = fields_from_validation(exc.errors())
        first = next(iter(fields))
        return JSONResponse(
            error_body("VALIDATION_ERROR", f"{first} is invalid", fields), status_code=422
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return JSONResponse(error_body("NOT_FOUND", "resource not found"), status_code=404)
        if exc.status_code == 401:
            return JSONResponse(error_body("UNAUTHORIZED", "login required"), status_code=401)
        # 405 등은 명세의 코드가 없으므로 상태만 맞추고 요청 오류로 알린다.
        return JSONResponse(
            error_body("VALIDATION_ERROR", str(exc.detail)),
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def _internal(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "internal error path=%s type=%s", request.url.path, type(exc).__name__, exc_info=False
        )
        return JSONResponse(error_body("INTERNAL_ERROR", "internal error"), status_code=500)
