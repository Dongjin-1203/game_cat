"""환경 변수로 받는 서버 설정. 값은 `.env`(로컬)나 배포 환경의 비밀 저장소에서 들어온다."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    # 예: postgresql://game_cat:비밀번호@db:5432/game_cat
    database_url: str | None = None
    # 브라우저에서 API를 부를 웹 주소(쉼표로 여러 개).
    cors_origins: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    return Settings()
