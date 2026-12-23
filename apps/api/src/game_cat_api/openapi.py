"""코드가 만드는 API 문서를 openapi.yaml 모양에 맞춘다.

- 실제 경로는 `/api/v1/...`이고, 문서는 `servers: /api/v1` + 접두어 없는 경로로 낸다(openapi.yaml과 같음).
- FastAPI 기본 422(HTTPValidationError)를 Error 스키마로 바꾼다.
- 쿠키 인증 방식(securitySchemes)을 더한다. 각 라우트의 security는 라우트 선언에 있다.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

API_PREFIX = "/api/v1"
ERROR_REF = {"$ref": "#/components/schemas/Error"}

SECURITY_SCHEMES = {
    "sessionCookie": {
        "type": "apiKey",
        "in": "cookie",
        "name": "__Host-gc_session",
        "description": "회원 세션. httpOnly·Secure·SameSite=Lax, 로그인 시각부터 30일 고정 만료.",
    },
    "guestCookie": {
        "type": "apiKey",
        "in": "cookie",
        "name": "__Host-gc_guest",
        "description": "게스트 쿠키. 첫 경기 시작 때 서버가 발급한다.",
    },
}


def build_openapi(app: FastAPI) -> dict[str, Any]:
    doc = get_openapi(
        title=app.title,
        version=app.version,
        summary=app.summary,
        description=app.description,
        routes=app.routes,
        servers=[{"url": API_PREFIX}],
    )
    paths: dict[str, Any] = {}
    for path, item in doc.get("paths", {}).items():
        if not path.startswith(API_PREFIX + "/"):
            continue
        for operation in item.values():
            response_422 = operation.get("responses", {}).get("422")
            if response_422:
                response_422["content"] = {"application/json": {"schema": ERROR_REF}}
        paths[path[len(API_PREFIX) :]] = item
    doc["paths"] = paths
    components = doc.setdefault("components", {})
    schemas = components.setdefault("schemas", {})
    schemas.pop("HTTPValidationError", None)
    schemas.pop("ValidationError", None)
    components["securitySchemes"] = SECURITY_SCHEMES
    return doc


def install_openapi(app: FastAPI) -> None:
    def _openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            app.openapi_schema = build_openapi(app)
        return app.openapi_schema

    app.openapi = _openapi  # type: ignore[method-assign]
