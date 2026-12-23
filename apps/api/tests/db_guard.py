"""테스트가 개발 DB에 붙지 않게 막는 검사.

테스트는 데이터를 지울 수 있으므로 테스트 전용 DB(이름이 `_test`로 끝남)에서만 돈다.

원칙: 판정할 수 없으면 거부한다(fail closed).
- 주소는 psycopg가 실제로 쓰는 값으로 푼다(`conninfo_to_dict`: 퍼센트 인코딩, 쿼리 값, 반복 키는 마지막 값).
- 주소에 없는 값은 libpq와 같은 순서로 환경 변수(`PGHOST`·`PGHOSTADDR`·`PGPORT`·`PGSERVICE`)에서 채운다.
- 아래는 실제 접속 대상을 확정할 수 없으므로 거부한다.
  - `service` 파라미터나 `PGSERVICE`(서비스 파일이 host·dbname을 바꿀 수 있다)
  - `hostaddr`·`PGHOSTADDR`(이름과 실제 주소가 달라질 수 있다)
  - 여러 호스트·포트(`a,b`), 호스트 없음(기본값이 OS마다 다른 소켓), 소켓 경로
  - DB 이름이 주소에 없음. 그때 libpq는 `PGDATABASE`·서비스 파일·사용자 이름 순으로 정하므로,
    환경에 맡기지 않고 주소에 DB 이름을 적게 한다.
- 개발용 `DATABASE_URL`이 있으면 같은 방식으로 풀고, DB 이름이 같으면 호스트와 관계없이 거부한다
  (호스트 이름은 별칭·DNS로 같은 서버를 가리킬 수 있어 다르다고 확신할 수 없다).

메시지에는 주소(비밀번호 포함)를 넣지 않는다.
"""

from __future__ import annotations

import ipaddress
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass

from psycopg.conninfo import conninfo_to_dict

DEFAULT_PORT = "5432"


class Undecidable(Exception):
    """접속 대상을 확정할 수 없다. 메시지는 이유만 담고 주소는 담지 않는다."""


@dataclass(frozen=True)
class Target:
    host: str
    port: str
    dbname: str


def _normalize_host(host: str) -> str:
    host = host.strip().lower().rstrip(".")
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if host == "localhost":
        return "localhost"
    try:
        if ipaddress.ip_address(host).is_loopback:
            return "localhost"
    except ValueError:
        pass
    return host


def resolve(url: str, env: Mapping[str, str]) -> Target:
    """libpq가 접속할 (host, port, dbname). 확정할 수 없으면 Undecidable."""
    try:
        params = conninfo_to_dict(url)
    except Exception:  # 파싱 오류 메시지에 주소가 들어갈 수 있어 이유만 남긴다
        raise Undecidable("주소를 해석할 수 없습니다") from None

    def pick(key: str, env_key: str) -> str:
        value = params.get(key)
        if value is None or str(value) == "":
            value = env.get(env_key, "")
        return str(value)

    if pick("service", "PGSERVICE"):
        raise Undecidable("service(PGSERVICE)를 쓰면 서비스 파일이 대상을 바꿀 수 있습니다")
    if pick("hostaddr", "PGHOSTADDR"):
        raise Undecidable("hostaddr(PGHOSTADDR)를 쓰면 호스트 이름과 실제 주소가 다를 수 있습니다")

    host = pick("host", "PGHOST")
    if not host:
        raise Undecidable("호스트가 없습니다(기본 소켓은 확인할 수 없습니다)")
    if "," in host:
        raise Undecidable("여러 호스트는 어느 쪽에 붙을지 확인할 수 없습니다")
    # libpq는 `/`로 시작(윈도에서는 `C:/`·`\\`도)하는 값을 소켓 경로로 본다. `@`는 리눅스 추상 소켓이다.
    if host.startswith(("/", "@")) or "\\" in host or re.match(r"^[A-Za-z]:[/\\]", host):
        raise Undecidable("소켓 경로는 확인할 수 없습니다")

    port = pick("port", "PGPORT") or DEFAULT_PORT
    if not port.isdigit():
        raise Undecidable("포트를 확인할 수 없습니다(여러 포트 포함)")

    dbname = str(params.get("dbname") or "")
    if not dbname:
        raise Undecidable("DB 이름이 주소에 없습니다(PGDATABASE·사용자 이름에 맡기지 않습니다)")
    if "=" in dbname or "://" in dbname:
        raise Undecidable("DB 이름 자리에 접속 문자열이 들어 있습니다")

    return Target(_normalize_host(host), str(int(port)), dbname)


def unsafe_reason(
    test_url: str | None, dev_url: str | None, env: Mapping[str, str] | None = None
) -> str | None:
    """테스트 DB 주소가 위험하거나 판정할 수 없으면 이유를, 괜찮으면 None을 돌려준다."""
    if not test_url:
        return None
    env = os.environ if env is None else env
    try:
        test = resolve(test_url, env)
    except Undecidable as exc:
        return f"TEST_DATABASE_URL: {exc}"
    if not test.dbname.endswith("_test"):
        return "TEST_DATABASE_URL의 DB 이름이 '_test'로 끝나지 않습니다"
    if dev_url:
        try:
            dev = resolve(dev_url, env)
        except Undecidable as exc:
            return f"DATABASE_URL: {exc}. 테스트 DB와 다른지 확인할 수 없습니다"
        if dev.dbname == test.dbname:
            return "TEST_DATABASE_URL과 DATABASE_URL의 DB 이름이 같습니다(같은 DB일 수 있습니다)"
    return None
