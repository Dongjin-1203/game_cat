"""필수 설정이 있고 쓸 만한 값인지 확인한다(SEC-33-04·11·12).

- 비어 있거나, 약하거나, 예시로 적어 둔 자리표시값이면 서버가 요청을 처리하지 않는다.
- 메시지에는 환경 변수 이름과 사유만 담는다. 값은 어디에도 찍지 않는다.
- 로컬용 가짜 구글 클라이언트 ID는 로컬 설정에서만 받는다. 켜고 끄는 값을 따로 두지 않고
  이미 있는 주소로 판정한다(`_is_local`). 판정할 수 없으면 운영으로 본다.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from functools import lru_cache
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url
from starlette.types import ASGIApp, Receive, Scope, Send

from game_cat_api.config import REQUIRED_SETTINGS, Settings
from game_cat_api.db import sqlalchemy_url

logger = logging.getLogger("game_cat_api")

MIN_HMAC_KEY_LENGTH = 32
MIN_DB_PASSWORD_LENGTH = 16
# 무작위 값이면 이보다 적을 일이 사실상 없다(32자 hex도 1천만 분의 1 미만).
MIN_DISTINCT_CHARS = 8
# `.env.example`의 로컬용 가짜 값. 구글이 발급할 수 없는 이름이라 로그인은 늘 401이다.
LOCAL_GOOGLE_CLIENT_ID = "local-dev.invalid"

# 구글이 발급하는 형식: 프로젝트 번호, (있으면) 영문·숫자 구분자, 고정 접미어
_GOOGLE_CLIENT_ID = re.compile(r"[0-9]+(-[a-z0-9]+)?\.apps\.googleusercontent\.com")
# 영문·숫자만 남기고 소문자로 바꾼 값에서 찾는다. 무작위 값에 우연히 들어가지 않게 7자 이상만 쓴다.
_PLACEHOLDERS = (
    "changeme",
    "changethis",
    "replaceme",
    "replacethis",
    "placeholder",
    "example",
    "password",
    "yoursecret",
    "yourkey",
    "secretkey",
    "hmackey",
    "insecure",
    "testonly",
    "localdev",
    "synthetic",
)
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}
# compose.yaml의 DB 서비스 이름
_LOCAL_DB_HOSTS = _LOOPBACK | {"db"}


class InvalidSettingsError(RuntimeError):
    """필수 설정이 없거나 쓸 수 없는 값이다. 메시지에는 이름과 사유만 담는다."""


def _weak_secret(value: str, min_length: int) -> str | None:
    value = value.strip()
    if len(value) < min_length:
        return f"{min_length}자보다 짧습니다"
    plain = "".join(c for c in value.lower() if c.isalnum())
    if any(marker in plain for marker in _PLACEHOLDERS):
        return "예시로 적어 둔 자리표시값입니다"
    # 같은 조각을 이어 붙인 값은 두 번 이은 문자열의 안쪽에서 다시 나온다.
    if len(set(value)) < MIN_DISTINCT_CHARS or value in (value + value)[1:-1]:
        return "반복되는 값이라 추측하기 쉽습니다"
    return None


def _connect_args(database_url: str) -> dict[str, Any] | None:
    """드라이버가 실제로 받는 접속 값(쿼리로 덮어쓴 값 포함). 해석할 수 없으면 None."""
    try:
        url = make_url(sqlalchemy_url(database_url.strip()))
        if url.get_backend_name() != "postgresql":
            return None
        return dict(url.get_dialect()().create_connect_args(url)[1])
    except Exception:  # 오류 메시지에 주소(비밀번호 포함)가 들어갈 수 있어 버린다
        return None


def _is_local(connect_args: dict[str, Any] | None, origins: tuple[str, ...]) -> bool:
    """웹 출처가 모두 이 PC이고 DB도 이 PC나 compose의 DB일 때만 로컬이다."""
    if not connect_args or str(connect_args.get("host")) not in _LOCAL_DB_HOSTS or not origins:
        return False
    try:
        return all(urlsplit(origin).hostname in _LOOPBACK for origin in origins)
    except ValueError:
        return False


@lru_cache(maxsize=4)
def _problems(
    database_url: str, google_client_id: str, email_hmac_key: str, origins: tuple[str, ...]
) -> tuple[str, ...]:
    """비어 있지 않은 값의 문제 목록. 요청마다 부르므로 같은 값의 결과는 기억해 둔다."""
    found = []
    connect_args = _connect_args(database_url)
    if database_url:
        if connect_args is None:
            reason = "PostgreSQL 주소로 해석할 수 없습니다"
        elif not connect_args.get("password"):
            reason = "비밀번호가 없습니다"
        else:
            reason = _weak_secret(str(connect_args["password"]), MIN_DB_PASSWORD_LENGTH)
            reason = reason and f"비밀번호가 {reason}"
        if reason:
            found.append(f"DATABASE_URL: {reason}")
    if google_client_id == LOCAL_GOOGLE_CLIENT_ID:
        if not _is_local(connect_args, origins):
            found.append("GOOGLE_CLIENT_ID: 로컬용 가짜 값은 로컬 개발 환경에서만 쓸 수 있습니다")
    elif google_client_id and not _GOOGLE_CLIENT_ID.fullmatch(google_client_id):
        found.append("GOOGLE_CLIENT_ID: 구글이 발급한 클라이언트 ID 형식이 아닙니다")
    if email_hmac_key and (reason := _weak_secret(email_hmac_key, MIN_HMAC_KEY_LENGTH)):
        found.append(f"EMAIL_HMAC_KEY: {reason}")
    return tuple(found)


def check_required_settings(settings: Settings) -> None:
    """필수 설정의 문제를 모두 모아 알리고 멈춘다."""
    values = {name: getattr(settings, name) or "" for name in REQUIRED_SETTINGS}
    values = {name: value if value.strip() else "" for name, value in values.items()}
    missing = [
        f"{name.upper()}: 없거나 비어 있습니다" for name, value in values.items() if not value
    ]
    found = [*missing, *_problems(**values, origins=tuple(settings.origin_list))]
    if found:
        raise InvalidSettingsError("필수 환경 변수를 확인하세요. " + " / ".join(found))


class RequireSettingsMiddleware:
    """요청을 처리하기 전에도 같은 확인을 한다.

    lifespan의 확인은 `--lifespan off`로 띄우면 돌지 않는다. 그때도 잘못된 설정으로는
    어떤 요청도 처리하지 않는다(500 `INTERNAL_ERROR`, 로그에는 이름과 사유).
    """

    def __init__(self, app: ASGIApp, load_settings: Callable[[], Settings]) -> None:
        self.app = app
        self.load_settings = load_settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "lifespan":
            try:
                check_required_settings(self.load_settings())
            except InvalidSettingsError as error:
                logger.error("%s", error)
                raise
        await self.app(scope, receive, send)
