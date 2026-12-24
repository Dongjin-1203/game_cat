# 빌드 위치는 apps/api/ 폴더다. compose.yaml의 api와 api-test가 dev 단계를 쓴다.
# Python 게임 코어(저장소 루트 game_core_py/)는 추가 빌드 위치 `core`로 받는다
# (compose.yaml의 additional_contexts, 직접 빌드는 `--build-context core=game_core_py`).
# AI 가중치(apps/web/public/models/)도 추가 빌드 위치 `models`로 받는다
# (직접 빌드는 `--build-context models=apps/web/public/models`).
# server 단계는 운영 이미지의 기준이다. 배포 대상은 8단계에서 오너 승인을 받아 정한다.
FROM python:3.12.16-slim-bookworm AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.1 /uv /uvx /bin/

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH

WORKDIR /srv/api
RUN useradd --system --no-create-home appuser

# 코드만 바뀌면 의존성을 다시 설치하지 않도록 잠금 파일을 먼저 복사한다.
# pyproject.toml의 코어 경로(../../game_core_py)가 이미지 안에서도 가리키도록 /game_core_py에 둔다.
COPY --from=core pyproject.toml /game_core_py/pyproject.toml
COPY --from=core src /game_core_py/src
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project

# 서버가 리플레이의 AI 입력을 대조할 때 읽는 가중치와 manifest.
COPY --from=models . /srv/models/
ENV MODEL_WEIGHTS_DIR=/srv/models

# 로컬 개발·테스트용. 테스트·린트 도구를 더하고, 코드는 compose가 폴더째 연결한다.
# 앱 패키지는 편집 가능 설치라 연결된 src/를 그대로 읽는다.
FROM base AS dev
RUN uv sync --locked --no-install-project
COPY . ./
RUN uv sync --locked
USER appuser
EXPOSE 8000
CMD ["uvicorn", "game_cat_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--reload-dir", "src"]

# 운영용. 개발 도구 없이 앱 패키지만 설치한다.
FROM base AS server
COPY . ./
RUN uv sync --locked --no-dev --no-editable
USER appuser
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn game_cat_api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
