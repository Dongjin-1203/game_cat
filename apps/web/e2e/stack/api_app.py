"""실제 API 서버에서 구글 확인만 합성 계정으로 바꾼 e2e 전용 앱.

`compose.e2e.yaml`로 띄울 때만 쓴다(제품 이미지와 `compose.yaml`은 이 파일을 모른다).
토큰 `ok:<이름>`을 그 이름의 합성 계정으로 받아들인다. 나머지는 모두 실제 서버 코드다.
"""

from __future__ import annotations

from game_cat_api.google_auth import GoogleIdentity, InvalidGoogleToken, get_google_verifier
from game_cat_api.main import app


class SyntheticGoogleVerifier:
    """진짜 구글 토큰은 받지 않는다. 이메일은 받을 수 없는 example.test 주소다."""

    def verify(self, id_token: str) -> GoogleIdentity:
        prefix, _, sub = id_token.partition(":")
        if prefix != "ok" or not sub:
            raise InvalidGoogleToken("synthetic accounts only")
        return GoogleIdentity(sub=sub, email=f"{sub}@example.test", email_verified=True)


app.dependency_overrides[get_google_verifier] = SyntheticGoogleVerifier
