"""테스트가 개발 DB에 붙지 않게 막는 검사.

테스트는 데이터를 지울 수 있으므로 테스트 전용 DB(이름이 `_test`로 끝남)에서만 돈다.
주소는 psycopg가 실제로 접속할 값(host, port, dbname)으로 풀어서 비교한다. 그래서 포트 생략,
쿼리의 `?dbname=`·`?host=`·`?port=`도 같은 기준으로 본다. `localhost`·`127.0.0.1`·`::1`은 같은 PC의
같은 서버이므로 하나로 본다.
"""

from __future__ import annotations

from psycopg.conninfo import conninfo_to_dict

DEFAULT_PORT = "5432"
# 같은 PC를 가리키는 이름. 하나로 맞춰야 `localhost`와 `127.0.0.1`로 적은 같은 DB를 놓치지 않는다.
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def _target(url: str) -> tuple[str, str, str]:
    """(host, port, dbname). 값이 없으면 libpq 기본값(포트 5432, DB 이름은 사용자 이름)으로 채운다."""
    params = conninfo_to_dict(url)
    host = str(params.get("host") or params.get("hostaddr") or "")
    port = str(params.get("port") or DEFAULT_PORT)
    dbname = str(params.get("dbname") or params.get("user") or "")
    host = host.lower()
    if host in LOOPBACK_HOSTS:
        host = "localhost"
    return host, port, dbname


def unsafe_reason(test_url: str | None, dev_url: str | None) -> str | None:
    """테스트 DB 주소가 위험하면 이유를, 괜찮으면 None을 돌려준다. 주소 자체는 메시지에 넣지 않는다."""
    if not test_url:
        return None
    try:
        test = _target(test_url)
    except Exception:  # 파싱 오류 메시지에 주소가 들어갈 수 있어 이유만 돌려준다
        return "TEST_DATABASE_URL을 해석할 수 없습니다"
    if not test[2].endswith("_test"):
        return "TEST_DATABASE_URL의 DB 이름이 '_test'로 끝나지 않습니다"
    if dev_url:
        try:
            dev = _target(dev_url)
        except Exception:
            return "DATABASE_URL을 해석할 수 없어 테스트 DB와 다른지 확인할 수 없습니다"
        if test == dev:
            return "TEST_DATABASE_URL이 개발용 DATABASE_URL과 같은 DB를 가리킵니다"
    return None
