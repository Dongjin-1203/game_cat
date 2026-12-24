"""API 테스트 도구. 모든 값은 합성 데이터다(실제 계정·플레이 데이터 없음).

- 구글 인증은 실제로 부르지 않는다(FakeGoogleVerifier). 실제 검증 경로는 test_google_auth.py가 본다.
- API 흐름 테스트는 정해 둔 결과를 돌려주는 FakeSimulator를 쓴다. 실제 코어 연결은 test_replay_check.py가 본다.
- 규칙 버전은 Python 게임 코어의 RULES_VERSION을 쓴다.
"""

from __future__ import annotations

import base64
import contextlib
import secrets
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from volley_core.constants import RULES_VERSION

from game_cat_api import db as db_module
from game_cat_api.ai_check import AiChecker, AiCheckInput, get_ai_checker
from game_cat_api.config import get_settings
from game_cat_api.db import get_db, sqlalchemy_url
from game_cat_api.google_auth import GoogleIdentity, InvalidGoogleToken, get_google_verifier
from game_cat_api.main import app
from game_cat_api.models import AiModel, Match
from game_cat_api.replay_check import (
    ReplayMismatch,
    SimulationInput,
    SimulationResult,
    get_simulator,
)

API_DIR = Path(__file__).resolve().parents[1]
ORIGIN = "http://localhost:3000"
BASE = "/api/v1"


def synthetic_client_id() -> str:
    """구글이 발급하는 형식의 합성 클라이언트 ID(실제로 없는 값)."""
    number = secrets.randbelow(10**12)
    return f"{number:012d}-{secrets.token_hex(16)}.apps.googleusercontent.com"


# 실행할 때마다 만드는 합성 값. 코드에 값을 적지 않는다(비밀값 검사 오탐 방지).
SYNTHETIC_CLIENT_ID = synthetic_client_id()
SYNTHETIC_HMAC_KEY = secrets.token_hex(32)
SYNTHETIC_DB_PASSWORD = secrets.token_hex(16)
TABLES = (
    "rate_limits",
    "matches",
    "sessions",
    "user_game_ratings",
    "guests",
    "ai_models",
    "users",
    "training_rallies",
)


def alembic_config(url: str) -> Config:
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def migrate_fresh(url: str) -> Engine:
    config = alembic_config(url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    return create_engine(sqlalchemy_url(url))


def reset_tables(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} CASCADE"))
        conn.execute(text("UPDATE games SET rules_version = :v"), {"v": RULES_VERSION})


class FakeGoogleVerifier:
    """토큰 `ok:<sub>`만 통과시킨다. 이메일은 합성 주소."""

    def verify(self, id_token: str) -> GoogleIdentity:
        if not id_token.startswith("ok:"):
            raise InvalidGoogleToken("synthetic failure")
        sub = id_token[3:]
        return GoogleIdentity(sub=sub, email=f"{sub}@example.test", email_verified=True)


class FakeSimulator:
    """다음 시뮬레이션 결과를 테스트가 정한다. 기본은 유저 15 : 12 승, 10,812틱."""

    def __init__(self) -> None:
        self.result: SimulationResult | Exception = finished(15, 12, 10_812)
        self.calls: list[SimulationInput] = []

    def simulate(self, data: SimulationInput) -> SimulationResult:
        self.calls.append(data)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeAiChecker:
    """AI 입력 대조를 통과시킨다. 실제 대조는 test_ai_check.py와 test_ai_check_api.py가 본다."""

    def __init__(self) -> None:
        self.calls: list[AiCheckInput] = []
        # 대조하는 동안 일어날 일(예외나 다른 요청)을 테스트가 넣는다.
        self.during: Callable[[], None] = lambda: None

    def check(self, data: AiCheckInput) -> None:
        self.calls.append(data)
        self.during()


def finished(user: int, ai: int, ticks: int) -> SimulationResult:
    winners = [True] * user + [False] * ai
    return SimulationResult(
        user_score=user,
        ai_score=ai,
        total_ticks=ticks,
        finished=True,
        rally_winners=winners,
        point_frames=[100 * (i + 1) for i in range(user + ai)],
        survived_ticks=ticks,
    )


def unfinished(user: int, ai: int, ticks: int) -> SimulationResult:
    result = finished(user, ai, ticks)
    return SimulationResult(**{**result.__dict__, "finished": False})


MISMATCH = ReplayMismatch("synthetic")


@contextlib.contextmanager
def make_app_client(
    engine: Engine,
    simulator: FakeSimulator,
    verifier: FakeGoogleVerifier,
    tmp_path: Path,
    ai_checker: AiChecker | None = None,
) -> Iterator[TestClient]:
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def _db() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        except BaseException:
            session.rollback()
            raise
        finally:
            session.close()

    settings = get_settings()
    # 서버 시작 확인을 통과할 합성 값. DB는 위 `_db`로만 접속하므로 주소는 쓰이지 않는다.
    overrides = {
        "replay_dir": str(tmp_path / "replays"),
        "database_url": f"postgresql://unused:{SYNTHETIC_DB_PASSWORD}@unused.invalid/unused_test",
        "google_client_id": SYNTHETIC_CLIENT_ID,
        "email_hmac_key": SYNTHETIC_HMAC_KEY,
    }
    saved = {name: getattr(settings, name) for name in overrides}
    for name, value in overrides.items():
        setattr(settings, name, value)
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_simulator] = lambda: simulator
    checker = ai_checker or FakeAiChecker()
    app.dependency_overrides[get_ai_checker] = lambda: checker
    app.dependency_overrides[get_google_verifier] = lambda: verifier
    db_module.get_sessionmaker.cache_clear()
    try:
        with TestClient(
            app,
            base_url="https://testserver",
            headers={"Origin": ORIGIN},
            raise_server_exceptions=False,
        ) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        for name, value in saved.items():
            setattr(settings, name, value)


def add_opponent(
    db: Session,
    opponent_id: str = "volley-hard",
    *,
    name: str = "베테랑 고양이",
    difficulty: str = "hard",
    elo: float | None = 1258.0,
    deployed_at: datetime | None = None,
    rules_version: int = RULES_VERSION,
    obs_size: int = 20,
    score_blind: bool = False,
) -> AiModel:
    model = AiModel(
        deployment_id=uuid.uuid4(),
        game_id="volleyball",
        opponent_id=opponent_id,
        name=name,
        tagline="합성 상대",
        character_key=opponent_id,
        difficulty=difficulty,
        algorithm="dqn",
        elo=elo,
        model={
            "url": f"/models/{opponent_id}.bin",
            "layers": [[20, 256], [256, 256], [256, 9]],
            "rules_version": rules_version,
            "obs_size": obs_size,
            "num_actions": 9,
            "frame_skip": 4,
            "temperature": 0.0,
            "reaction_delay": 4,
            # 표시가 없는 것이 기본이다(점수를 보는 상대).
            **({"score_blind": True} if score_blind else {}),
        },
        deployed_at=deployed_at or datetime(2026, 12, 17, 1, tzinfo=UTC),
    )
    db.add(model)
    db.commit()
    return model


def login(client: TestClient, sub: str = "synthetic-sub-1") -> dict[str, Any]:
    response = client.post(f"{BASE}/auth/google", json={"id_token": f"ok:{sub}"})
    assert response.status_code == 200, response.text
    return response.json()


def set_nickname(client: TestClient, nickname: str) -> None:
    response = client.put(f"{BASE}/me/nickname", json={"nickname": nickname})
    assert response.status_code == 200, response.text


def start(client: TestClient, opponent_id: str = "volley-hard") -> dict[str, Any]:
    response = client.post(f"{BASE}/games/volleyball/matches", json={"opponent_id": opponent_id})
    assert response.status_code == 201, response.text
    return response.json()


def replay_body(
    started: dict[str, Any], *, frames: int = 10_812, end_reason: str = "completed", **replay: Any
) -> dict[str, Any]:
    body = {
        "end_reason": end_reason,
        "rules_version": RULES_VERSION,
        "replay": {
            "game_id": "volleyball",
            "version": 2,
            "rules_version": RULES_VERSION,
            "seed": started["seed"],
            "inputs": base64.b64encode(bytes(frames)).decode("ascii"),
        },
    }
    body["replay"].update(replay)
    return body


def backdate(db: Session, match_id: str, *, seconds: int) -> None:
    """서버 시각 검사를 통과하게 경기 시작 시각을 앞으로 당긴다(기한도 함께)."""
    db.expire_all()
    match = db.get(Match, uuid.UUID(match_id))
    assert match is not None
    match.started_at -= timedelta(seconds=seconds)
    match.submit_deadline -= timedelta(seconds=seconds)
    db.commit()


def submit(
    client: TestClient, db: Session, started: dict[str, Any], *, frames: int = 10_812, **kwargs: Any
):
    backdate(db, started["match_id"], seconds=frames // 60 + 5)
    return client.post(
        f"{BASE}/games/volleyball/matches/{started['match_id']}/result",
        json=replay_body(started, frames=frames, **kwargs),
    )
