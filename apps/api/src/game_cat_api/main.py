"""FastAPI 앱 진입점. API는 저장소 루트의 `openapi.yaml`(유일한 기준)대로 `/api/v1` 아래에 둔다."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from game_cat_api.config import get_settings
from game_cat_api.errors import install_error_handlers
from game_cat_api.openapi import API_PREFIX, install_openapi
from game_cat_api.routers import auth, guests, leaderboard, matches, me, records
from game_cat_api.settings_check import RequireSettingsMiddleware, check_required_settings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """잘못된 설정이면 시작하지 않는다. API 문서 대조처럼 앱을 import만 할 때는 확인하지 않는다."""
    check_required_settings(get_settings())
    yield


app = FastAPI(
    title="game_cat API",
    version="0.1.0",
    summary="game_cat 1단계 API 명세 (PM 1-1단계 확정)",
    lifespan=lifespan,
)

# 운영은 웹과 같은 출처(Next.js rewrites)라 CORS가 필요 없다. 로컬 개발에서 웹 컨테이너가
# 다른 포트로 부르는 경우를 위해 남겨 둔다(허용 출처는 Origin 확인과 같은 목록).
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# lifespan을 끄고 띄워도 확인이 빠지지 않게 한다. 나중에 더한 것이 먼저 돌므로 맨 마지막에 둔다.
app.add_middleware(RequireSettingsMiddleware, load_settings=lambda: get_settings())

for module in (auth, me, guests, matches, records, leaderboard):
    app.include_router(module.router, prefix=API_PREFIX)

install_error_handlers(app)
install_openapi(app)
