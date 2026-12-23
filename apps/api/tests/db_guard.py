"""테스트가 개발 DB에 붙지 않게 막는 검사.

테스트는 데이터를 지울 수 있으므로 테스트 전용 DB(이름이 `_test`로 끝남)에서만 돈다.
"""

from __future__ import annotations

from urllib.parse import urlsplit


def unsafe_reason(test_url: str | None, dev_url: str | None) -> str | None:
    """테스트 DB 주소가 위험하면 이유를, 괜찮으면 None을 돌려준다. 주소 자체는 메시지에 넣지 않는다."""
    if not test_url:
        return None
    parts = urlsplit(test_url)
    name = parts.path.lstrip("/")
    if not name.endswith("_test"):
        return "TEST_DATABASE_URL의 DB 이름이 '_test'로 끝나지 않습니다"
    if dev_url:
        dev = urlsplit(dev_url)
        if (parts.hostname, parts.port, name) == (dev.hostname, dev.port, dev.path.lstrip("/")):
            return "TEST_DATABASE_URL이 개발용 DATABASE_URL과 같은 DB를 가리킵니다"
    return None
