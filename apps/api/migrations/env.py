"""Alembic 실행 환경. 접속 주소는 `sqlalchemy.url` 설정(테스트) 또는 DATABASE_URL에서 읽는다."""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, pool

from game_cat_api.config import get_settings
from game_cat_api.db import sqlalchemy_url
from game_cat_api.models import Base

config = context.config
target_metadata = Base.metadata


def _url() -> str:
    url = config.get_main_option("sqlalchemy.url") or get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL이 없습니다")
    return sqlalchemy_url(url)


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
