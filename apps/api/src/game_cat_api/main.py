"""FastAPI 앱 진입점.

API는 저장소 루트의 `openapi.yaml`(1-1단계에서 PM 확정)대로 2단계에서 추가한다.
지금은 개발 환경과 CI 확인용으로 라우트 없이 둔다.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from game_cat_api.config import get_settings

app = FastAPI(title="game_cat API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# [#32 시연용, 되돌릴 커밋] 명세와 어긋난 합성 라우트: nickname이 null 불가, 명세에 없는 필드, 인증 없음.
from pydantic import BaseModel  # noqa: E402


class _DemoUser(BaseModel):
    user_id: str
    nickname: str
    email: str


@app.get("/api/v1/me", response_model=_DemoUser)
def _demo_me() -> None: ...
