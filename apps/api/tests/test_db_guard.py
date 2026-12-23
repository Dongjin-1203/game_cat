"""테스트 DB 안전장치가 위험하거나 판정할 수 없는 주소를 거르는지 합성 주소로 확인한다.

- 환경 변수는 `env` 인자로 직접 넘긴다(실행 환경의 PG* 값에 영향받지 않게 기본은 빈 환경).
- 주소의 인증 값은 실행할 때마다 무작위로 만든다(저장소에 비밀번호처럼 보이는 문자열을 두지 않는다).
- assert에 주소나 `unsafe_reason(...)` 호출을 직접 넣지 않는다. 실패하면 pytest가 인자(주소)를 찍기 때문이다.
  결과만 변수로 받아 그 변수를 assert한다(conftest.py 참고).
"""

from __future__ import annotations

import secrets

import pytest

from tests.db_guard import unsafe_reason

KEY = secrets.token_hex(8)  # 합성 인증 값
TEST = f"postgresql://test_user:{KEY}@test-db:5432/game_cat_test"
DEV = f"postgresql://app:{KEY}@db:5432/game_cat"
NO_ENV: dict[str, str] = {}


def _rejected(test_url, dev_url=None, env=None) -> bool:
    return unsafe_reason(test_url, dev_url, NO_ENV if env is None else env) is not None


def test_no_test_database_is_allowed():
    allowed = unsafe_reason(None, DEV, NO_ENV) is None

    assert allowed


@pytest.mark.parametrize(
    "test_url",
    [
        TEST,
        f"host=test-db port=5432 dbname=game_cat_test user=t password={KEY}",
        # 퍼센트 인코딩은 풀어서 본다.
        f"postgresql://t:{KEY}@test-db/game%5Fcat%5Ftest",
        # 반복 키는 마지막 값이 쓰인다(libpq와 같다).
        "host=db host=test-db dbname=game_cat dbname=game_cat_test",
        "postgresql://t@[::1]:5433/game_cat_test",
    ],
)
def test_dedicated_test_database_is_allowed(test_url):
    rejected = _rejected(test_url, DEV)

    assert not rejected


@pytest.mark.parametrize(
    "test_url",
    [
        DEV,
        f"postgresql://t:{KEY}@db:5432/game_cat_test_backup",
        # 경로는 _test지만 psycopg는 쿼리의 dbname(개발 DB)으로 접속한다.
        f"postgresql://t:{KEY}@db:5432/game_cat_test?dbname=game_cat",
        # 반복 키: 마지막 dbname이 개발 DB.
        "host=test-db dbname=game_cat_test dbname=game_cat",
        # 퍼센트 인코딩으로 감춘 개발 DB 이름.
        f"postgresql://t:{KEY}@db/game%5Fcat",
        "not a valid conninfo ===",
    ],
)
def test_non_test_database_is_rejected(test_url):
    rejected = _rejected(test_url)

    assert rejected


@pytest.mark.parametrize(
    ("test_url", "env"),
    [
        # dbname이 없으면 libpq는 PGDATABASE를 쓴다(사용자 이름이 _test여도 개발 DB로 붙는다).
        ("postgresql://app_test@localhost:5432", {"PGDATABASE": "game_cat"}),
        # PGDATABASE가 _test여도 주소에 dbname이 없으면 거부한다(환경에 맡기지 않는다).
        ("postgresql://app_test@localhost:5432", {"PGDATABASE": "game_cat_test"}),
        # dbname이 없으면 사용자 이름·OS 계정으로 정해진다.
        ("postgresql://app_test@localhost:5432", {}),
        # service는 서비스 파일이 host·dbname을 바꿀 수 있다.
        ("postgresql://localhost/game_cat_test?service=dev", {}),
        ("postgresql://localhost/game_cat_test", {"PGSERVICE": "dev"}),
        # hostaddr은 호스트 이름과 실제 주소를 다르게 만든다(한쪽만 있어도 거부).
        ("postgresql://remote-name/game_cat_test?hostaddr=127.0.0.1", {}),
        ("postgresql://test-db/game_cat_test", {"PGHOSTADDR": "127.0.0.1"}),
        # 여러 호스트·여러 포트.
        ("postgresql://remote-name,localhost/game_cat_test", {}),
        ("host=a,b port=5432,5433 dbname=game_cat_test", {}),
        ("postgresql://localhost:5432,5433/game_cat_test", {}),
        # 호스트 없음(기본 소켓), 소켓 경로.
        ("postgresql:///game_cat_test", {}),
        ("host=/var/run/postgresql dbname=game_cat_test", {}),
        ("postgresql://%2Fvar%2Frun%2Fpostgresql/game_cat_test", {}),
        ("host=@abstract dbname=game_cat_test", {}),
        ("host=C:/pgsock dbname=game_cat_test", {}),
        # 포트가 숫자가 아님.
        ("postgresql://test-db/game_cat_test", {"PGPORT": "x"}),
        # dbname 자리에 접속 문자열.
        ("dbname='host=db dbname=game_cat_test'", {}),
    ],
)
def test_undecidable_target_is_rejected(test_url, env):
    rejected = _rejected(test_url, None, env)

    assert rejected


def test_environment_fills_host_and_port_like_libpq():
    """주소에 없는 host·port는 PG* 환경 변수로 채운다. 주소에 있는 값이 우선한다."""
    filled_ok = not _rejected("postgresql:///game_cat_test", DEV, {"PGHOST": "test-db"})
    socket_env = _rejected("postgresql:///game_cat_test", DEV, {"PGHOST": "/tmp"})
    url_wins = not _rejected("postgresql://test-db/game_cat_test", DEV, {"PGHOST": "/tmp"})
    bad_port = _rejected("postgresql://test-db/game_cat_test", DEV, {"PGPORT": "5432,5433"})

    assert filled_ok
    assert socket_env
    assert url_wins
    assert bad_port


@pytest.mark.parametrize(
    ("dev_url", "env"),
    [
        # DB 이름이 같으면 호스트와 관계없이 거부한다(별칭·DNS로 같은 서버일 수 있다).
        (f"postgresql://b:{KEY}@db:5432/game_cat_test", {}),
        (f"postgresql://b:{KEY}@LOCALHOST./game_cat_test", {}),
        (f"postgresql://b:{KEY}@other:6000/game_cat_test", {}),
        # 개발 주소의 dbname 생략(+ PGDATABASE)도 확정할 수 없다.
        (f"postgresql://b:{KEY}@db", {"PGDATABASE": "game_cat"}),
        # 개발 주소도 판정할 수 없으면 다른 DB인지 확인할 수 없어 거부한다.
        (f"postgresql://b:{KEY}@db/game_cat?service=x", {}),
        (f"postgresql://b:{KEY}@db1,db2/game_cat", {}),
        ("postgresql:///game_cat", {}),
    ],
)
def test_same_or_unknown_development_database_is_rejected(dev_url, env):
    rejected = _rejected(TEST, dev_url, env)

    assert rejected


@pytest.mark.parametrize(
    "dev_url",
    [
        f"postgresql://u:{KEY}@db:5432/game_cat",
        f"postgresql://u:{KEY}@test-db:5432/game_cat",  # 같은 서버라도 DB 이름이 다르면 다른 DB
    ],
)
def test_different_database_is_allowed(dev_url):
    rejected = _rejected(TEST, dev_url)

    assert not rejected


def test_reason_does_not_contain_secret():
    urls = [
        f"postgresql://u:{KEY}@db:5432/game_cat",
        f"{KEY} ===",
        f"postgresql://u:{KEY}@a,b/game_cat_test",
        f"postgresql://u:{KEY}@db/game_cat_test?service={KEY}",
    ]
    leaked = [KEY in (unsafe_reason(url, DEV, NO_ENV) or "") for url in urls]
    all_rejected = all(unsafe_reason(url, None, NO_ENV) for url in urls)

    assert not any(leaked)
    assert all_rejected
