"""환경 변수로 받는 서버 설정. 값은 `.env`(로컬)나 배포 환경의 비밀 저장소에서 들어온다.

`REQUIRED_SETTINGS`는 비어 있으면 서버가 시작하지 않는 값이다(`check_required_settings`).
호출 제한 값은 코드에 고정하지 않고 여기서 바꿀 수 있게 둔다(back-model.md 8절).
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# 없거나 비면(공백만 있어도) 서버가 시작을 거부하는 설정. 기본값으로 넘어가지 않는다.
REQUIRED_SETTINGS = ("database_url", "google_client_id", "email_hmac_key")


class MissingSettingsError(RuntimeError):
    """필수 설정이 없다. 메시지에는 환경 변수 이름만 담고 값은 담지 않는다."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    # 필수. 예: postgresql://game_cat:비밀번호@db:5432/game_cat
    database_url: str | None = None
    # 상태를 바꾸는 요청(POST·PUT·DELETE)의 `Origin` 허용 목록(쉼표로 여러 개).
    # 예전 이름 CORS_ORIGINS도 받는다(compose.yaml이 아직 이 이름을 쓴다).
    allowed_origins: str = Field(
        default="http://localhost:3000",
        validation_alias=AliasChoices("ALLOWED_ORIGINS", "CORS_ORIGINS"),
    )
    # 필수. 구글 OAuth 클라이언트 ID(공개 값). ID 토큰의 `aud`와 비교한다.
    google_client_id: str | None = None
    # 필수. 이메일 HMAC 키(비밀). 삭제 요청 때 본인 확인에 쓴다.
    email_hmac_key: str | None = None
    email_hmac_key_version: int = 1
    # X-Forwarded-For에서 믿을 프록시 홉 수. 0이면 소켓 주소를 쓴다(DevOps #19와 정함).
    trusted_proxy_hops: int = 0
    # 리플레이 파일을 두는 로컬 폴더(클라우드 저장소는 8단계).
    replay_dir: str = "var/replays"

    # 호출 제한(횟수/창 길이 초)
    rate_login_ip: int = 30
    rate_login_window: int = 15 * 60
    rate_match_subject: int = 60
    rate_result_subject: int = 60
    rate_nickname_user: int = 20
    # 기록 삭제와 계정 삭제를 합쳐서 센다.
    # 0 이하면 아무도 지울 수 없으므로 서버를 시작하지 않는다.
    rate_delete_user: int = Field(default=5, ge=1)
    rate_new_guest_ip: int = 30
    rate_guest_ip: int = 120
    rate_hour_window: int = 60 * 60

    @property
    def origin_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


def check_required_settings(settings: Settings) -> None:
    """필수 설정이 하나라도 없거나 비면 빠진 이름을 모두 알리고 멈춘다."""
    missing = [
        name.upper() for name in REQUIRED_SETTINGS if not (getattr(settings, name) or "").strip()
    ]
    if missing:
        raise MissingSettingsError(f"필수 환경 변수가 없거나 비어 있습니다: {', '.join(missing)}")


@lru_cache
def get_settings() -> Settings:
    return Settings()
