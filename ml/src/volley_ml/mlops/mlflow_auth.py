# 출처: github.com/Dongjin-1203/code-snippet python/mlops/mlflow_auth.py @ fa64edd630b6f143ec95ce27d95f22c70f7505ec
#       (PR #6, 머지 전). 원본 그대로이고 `from __future__ import annotations` 한 줄만 더했다.
#       고칠 때는 원본을 먼저 고치고 다시 복사한다.
"""
용도: IAP로 보호된 MLflow 서버(Cloud Run 직접 연결)에 기록할 수 있게 연결한다.
    키 파일 없이, 내 Google 사용자 인증으로 기록용 서비스 계정을 가장해 짧은 토큰을
    받는다. 토큰은 환경 변수(MLFLOW_TRACKING_TOKEN)에만 두고 파일·로그에 쓰지 않는다.
    로컬·개발자 계정에서 기록하는 용도다. 앱 서버에서 쓰는 용도가 아니다.
의존성: Python>=3.11 (mlflow 3.19 요구), mlflow==3.19.0 (서버와 같은 버전),
    google-auth>=2.30, requests
설정(환경 변수):
    MLFLOW_TRACKING_URI   서버 주소. https만 받는다. 예: https://mlflow.example.com
    MLFLOW_CLIENT_SA      가장할 서비스 계정 이메일
    MLFLOW_IAP_CLIENT_ID  (선택) 있으면 이 OAuth 클라이언트 ID를 audience로 한 OIDC
                          ID 토큰을 쓴다. 없으면 서명된 서비스 계정 JWT를 쓴다.
사용 예:
    # 한 번: gcloud auth application-default login
    from mlflow_auth import child_env, connect, disconnect
    connect()  # 이후 mlflow.log_* 를 그대로 쓴다
    subprocess.run(cmd, env=child_env())  # 자식 프로세스에는 토큰을 넘기지 않는다
    disconnect()  # 다른 추적 URI로 바꾸기 전에 토큰을 지운다
주의:
    MLflow는 MLFLOW_TRACKING_TOKEN을 지금 추적 URI가 어디든 함께 보낸다. connect() 뒤에
    mlflow.set_tracking_uri()로 다른 서버를 가리키려면 먼저 disconnect()를 부른다.
    환경 변수는 자식 프로세스가 물려받으므로 외부 명령은 env=child_env()로 실행한다.
출처: IAP 프로그램 인증 https://cloud.google.com/iap/docs/authentication-howto
"""

from __future__ import annotations

import json
import os
import threading
import time
import warnings

import google.auth
import google.auth.exceptions
from google.auth import impersonated_credentials
from google.auth.transport.requests import AuthorizedSession, Request

CLOUD_PLATFORM_SCOPE = ["https://www.googleapis.com/auth/cloud-platform"]
TOKEN_LIFETIME_SEC = 3600
JWT_TTL_SEC = 3500  # IAP 상한 3600초보다 짧게 (시계 차이 여유)
REFRESH_EVERY_SEC = 45 * 60  # 수명 1시간보다 일찍 갱신
RETRY_AFTER_SEC = 60  # 갱신 실패 시 다시 시도할 간격
SIGN_JWT_URL = (
    "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{sa}:signJwt"
)

TOKEN_ENV = "MLFLOW_TRACKING_TOKEN"

DISCONNECT_JOIN_SEC = 5  # disconnect()가 갱신 스레드 종료를 기다리는 최대 시간

# 일하는 갱신 스레드는 프로세스당 하나만 둔다. connect()를 다시 부르면 대상만 바꾼다.
# _generation은 connect()·disconnect()마다 1씩 오른다. 갱신 스레드는 발급을 시작할 때의
# 세대 번호를 기억했다가, 쓰기 직전 _lock 안에서 세대가 그대로일 때만 토큰을 쓴다.
# 그래서 발급 도중 끊기거나 대상이 바뀌면 늦게 도착한 토큰은 버려진다.
_target: dict[str, str] = {}
_generation = 0
_refresher: threading.Thread | None = None
_stop = threading.Event()  # 지금 _refresher의 정지 신호 (스레드마다 새로 만든다)
_lock = threading.Lock()


class TokenError(RuntimeError):
    """토큰 발급 실패. 메시지에 계정·주소·토큰을 넣지 않는다."""


def _signed_jwt(client_sa: str, tracking_uri: str) -> str:
    """서비스 계정으로 서명한 JWT (aud = 서비스 URL/*)."""
    source, _ = google.auth.default(scopes=CLOUD_PLATFORM_SCOPE)
    now = int(time.time())
    payload = {
        "iss": client_sa,
        "sub": client_sa,
        "aud": f"{tracking_uri.rstrip('/')}/*",
        "iat": now,
        "exp": now + JWT_TTL_SEC,
    }
    resp = AuthorizedSession(source).post(
        SIGN_JWT_URL.format(sa=client_sa),
        json={"payload": json.dumps(payload)},
        timeout=30,
    )
    if not resp.ok:
        # 응답·URL에 계정 주소가 들어 있으므로 상태 코드만 남긴다.
        raise TokenError(f"signJwt 실패 (HTTP {resp.status_code})")
    return resp.json()["signedJwt"]


def _id_token(client_sa: str, client_id: str) -> str:
    """서비스 계정을 가장해 받은 OIDC ID 토큰 (audience = OAuth 클라이언트 ID)."""
    source, _ = google.auth.default(scopes=CLOUD_PLATFORM_SCOPE)
    target = impersonated_credentials.Credentials(
        source_credentials=source,
        target_principal=client_sa,
        target_scopes=CLOUD_PLATFORM_SCOPE,
        lifetime=TOKEN_LIFETIME_SEC,
    )
    creds = impersonated_credentials.IDTokenCredentials(
        target, target_audience=client_id, include_email=True
    )
    creds.refresh(Request())
    return creds.token


def _fetch_token(client_sa: str, tracking_uri: str) -> str:
    """방식을 골라 토큰을 받는다. 실패 메시지에는 계정·주소·토큰을 넣지 않는다."""
    client_id = os.environ.get("MLFLOW_IAP_CLIENT_ID")
    try:
        if client_id:
            return _id_token(client_sa, client_id)
        return _signed_jwt(client_sa, tracking_uri)
    except TokenError:
        raise
    except Exception as e:
        # 원래 예외 메시지(인증 오류, 응답 본문, KeyError 등)에 계정 주소가 있을 수
        # 있어 유형 이름만 남기고 원래 예외와의 연결을 끊는다.
        hint = ""
        if isinstance(e, google.auth.exceptions.DefaultCredentialsError):
            hint = " - gcloud auth application-default login 필요"
        raise TokenError(f"MLflow 토큰 발급 실패 ({type(e).__name__}){hint}") from None


def _clear_token() -> None:
    """토큰 환경 변수를 지운다."""
    os.environ.pop(TOKEN_ENV, None)


def _refresh_loop(stop: threading.Event) -> None:
    """주기적으로 토큰을 새로 받아 환경 변수를 바꾼다. stop이 set되면 멈춘다."""
    import mlflow

    delay = REFRESH_EVERY_SEC
    while not stop.wait(delay):
        with _lock:
            sa, uri, gen = _target.get("sa"), _target.get("uri"), _generation
        try:
            if not sa or not uri or mlflow.get_tracking_uri() != uri:
                # 추적 URI가 바뀌었으면 토큰을 다른 곳으로 보내지 않게 지우고 멈춘다.
                # 그 사이 connect()가 새 대상으로 바꿨으면(세대가 다름) 이 스레드가 계속
                # 일해야 하므로 멈추지 않고 다음 주기에 새 대상을 읽는다.
                with _lock:
                    if gen != _generation:
                        continue
                    _clear_token()
                return
            token = _fetch_token(sa, uri)
            with _lock:
                # 발급 도중 disconnect()·connect()·URI 변경이 있었으면 쓰지 않는다.
                if gen != _generation or mlflow.get_tracking_uri() != uri:
                    continue
                os.environ[TOKEN_ENV] = token
            delay = REFRESH_EVERY_SEC
        except Exception as e:
            # 어떤 예외에도 스레드를 살려 두고 다시 시도한다. 실패는 경고로 드러낸다.
            # 기존 토큰은 만료 전까지 유효하고, 계속 실패하면 요청이 401로 드러난다.
            reason = str(e) if isinstance(e, TokenError) else type(e).__name__
            warnings.warn(
                f"MLflow 토큰 갱신 실패, {RETRY_AFTER_SEC}초 뒤 다시 시도: {reason}",
                RuntimeWarning,
                stacklevel=1,
            )
            delay = RETRY_AFTER_SEC


def connect(
    tracking_uri: str | None = None,
    client_sa: str | None = None,
    keep_fresh: bool = True,
) -> None:
    """MLflow가 쓰는 환경 변수(MLFLOW_TRACKING_URI, MLFLOW_TRACKING_TOKEN)를 채운다.

    Args:
        tracking_uri: 서버 주소. 없으면 MLFLOW_TRACKING_URI 환경 변수.
        client_sa: 가장할 서비스 계정 이메일. 없으면 MLFLOW_CLIENT_SA 환경 변수.
        keep_fresh: True면 백그라운드 스레드가 45분마다 토큰을 새로 받는다.

    토큰은 환경 변수에 있으므로 자식 프로세스는 env=child_env()로 실행한다.
    다른 추적 URI로 바꾸기 전에는 disconnect()를 부른다. 갱신 스레드도 추적 URI가
    바뀐 것을 보면 토큰을 지우고 멈추지만, 그때까지(최대 45분) 토큰이 남는다.

    Raises:
        ValueError: 설정이 없거나 주소가 https가 아닐 때 (토큰이 평문으로 나가지 않게).
        TokenError: 토큰 발급에 실패했을 때 (RuntimeError의 하위 클래스).
    """
    import mlflow

    global _generation, _refresher, _stop
    uri = tracking_uri or os.environ.get("MLFLOW_TRACKING_URI")
    sa = client_sa or os.environ.get("MLFLOW_CLIENT_SA")
    if not uri or not sa:
        raise ValueError("MLFLOW_TRACKING_URI와 MLFLOW_CLIENT_SA가 필요하다")
    if not uri.startswith("https://"):
        raise ValueError("MLFLOW_TRACKING_URI는 https:// 주소여야 한다")

    token = _fetch_token(sa, uri)
    with _lock:
        _generation += 1  # 진행 중인 갱신 결과(이전 대상)는 버려진다
        os.environ[TOKEN_ENV] = token
        os.environ["MLFLOW_TRACKING_URI"] = uri
        mlflow.set_tracking_uri(uri)
        _target.update(sa=sa, uri=uri)
        # 일하는 스레드(살아 있고 정지 신호 없음)가 없으면 새로 띄운다. disconnect()의
        # join이 시간 초과돼 끝나는 중인 옛 스레드는 세대가 달라 토큰을 쓰지 못한다.
        working = _refresher is not None and _refresher.is_alive()
        if keep_fresh and not (working and not _stop.is_set()):
            _stop = threading.Event()
            _refresher = threading.Thread(
                target=_refresh_loop,
                args=(_stop,),
                name="mlflow-token-refresh",
                daemon=True,
            )
            _refresher.start()


def disconnect() -> None:
    """토큰 환경 변수를 지우고 갱신 스레드를 멈춘다. 추적 URI는 바꾸지 않는다."""
    global _generation
    with _lock:
        _generation += 1  # 진행 중인 갱신 결과는 버려진다
        _target.clear()
        _stop.set()
        _clear_token()
        thread = _refresher
    if thread is not None and thread is not threading.current_thread():
        thread.join(timeout=DISCONNECT_JOIN_SEC)


def child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """토큰을 뺀 환경 변수 사본. subprocess.run(..., env=child_env())로 쓴다.

    Args:
        extra: 덧붙일 환경 변수.

    Returns:
        MLFLOW_TRACKING_TOKEN이 없는 환경 변수 dict.
    """
    env = {k: v for k, v in os.environ.items() if k != TOKEN_ENV}
    env.update(extra or {})
    return env


if __name__ == "__main__":
    import mlflow

    # 예시: export MLFLOW_TRACKING_URI=https://mlflow.example.com
    #       export MLFLOW_CLIENT_SA=YOUR_CLIENT_SA
    connect()
    print(mlflow.get_tracking_uri() == os.environ["MLFLOW_TRACKING_URI"])
    disconnect()
