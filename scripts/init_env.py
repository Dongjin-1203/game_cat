"""`.env.example`로 로컬 개발용 `.env`를 만든다. 이미 있으면 내용을 바꾸지 않는다.

- `POSTGRES_PASSWORD`, `EMAIL_HMAC_KEY`: 무작위 값. 화면에 출력하지 않는다.
- `COMPOSE_PROJECT_NAME`: 폴더 이름과 절대 경로 해시. 같은 PC의 클론·worktree마다 달라서
  컨테이너와 DB 볼륨이 섞이지 않고, 한 폴더의 `docker compose down -v`가 다른 폴더 DB를 지우지 않는다.

`.env`가 이미 있는데 `COMPOSE_PROJECT_NAME`이나 서버 필수 값(`SERVER_KEYS`)이 없거나 비어 있으면
경고하고 넣을 이름을 알려 준다(`compose.yaml`도 이 값이 없으면 멈춘다). `.env`의 다른 값은 읽어서 출력하지 않는다.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECT_KEY = "COMPOSE_PROJECT_NAME"
# 서버가 시작할 때 요구하는 값과 채우는 방법(값은 출력하지 않는다)
SERVER_KEYS = {
    "GOOGLE_CLIENT_ID": ".env.example의 같은 줄을 복사",
    "EMAIL_HMAC_KEY": "직접 만든 32자 이상의 무작위 문자열",
}


def project_name(root: Path) -> str:
    """Compose 프로젝트 이름 규칙(소문자, 숫자, -, _)에 맞춘 폴더별 이름."""
    folder = re.sub(r"[^a-z0-9_-]+", "-", root.name.lower()).strip("-_") or "dev"
    digest = hashlib.sha256(str(root).lower().encode("utf-8")).hexdigest()[:8]
    return f"game-cat-{folder}-{digest}"


def render(example: str, root: Path) -> str:
    values = {
        PROJECT_KEY: project_name(root),
        "POSTGRES_PASSWORD": secrets.token_urlsafe(32),
        "EMAIL_HMAC_KEY": secrets.token_urlsafe(32),
    }
    lines = example.splitlines()
    for name, value in values.items():
        # 이름이 바뀌었는데 빈 값으로 넘어가지 않도록 없으면 여기서 실패한다.
        lines[lines.index(f"{name}=")] = f"{name}={value}"
    return "\n".join(lines) + "\n"


def has_value(env_text: str, name: str) -> bool:
    """`.env` 내용에 비어 있지 않은 `name`이 있는가. 다른 줄은 보지 않는다."""
    for line in env_text.splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key.strip() == name and value.strip().strip("'\""):
            return True
    return False


def has_project_name(env_text: str) -> bool:
    return has_value(env_text, PROJECT_KEY)


def main(root: Path = ROOT) -> int:
    target = root / ".env"
    if target.exists():
        env_text = target.read_text(encoding="utf-8")
        missing = [name for name in SERVER_KEYS if not has_value(env_text, name)]
        if has_project_name(env_text) and not missing:
            print(".env가 이미 있어 그대로 둡니다.")
            return 0
        if not has_project_name(env_text):
            print(
                f"경고: .env에 {PROJECT_KEY} 값이 없습니다. 이대로는 docker compose가 멈춥니다.\n"
                "같은 PC의 다른 클론과 DB 볼륨이 섞이지 않도록 .env에 아래 한 줄을 넣으세요"
                "(빈 줄이 이미 있으면 그 줄을 바꿉니다).\n"
                f"{PROJECT_KEY}={project_name(root)}",
                file=sys.stderr,
            )
        if missing:
            print(
                "경고: .env에 API 서버 필수 값이 없습니다. 이대로는 docker compose가 멈춥니다.\n"
                ".env에 아래 이름을 직접 넣으세요.",
                *(f"- {name}: {SERVER_KEYS[name]}" for name in missing),
                sep="\n",
                file=sys.stderr,
            )
        return 1
    content = render((root / ".env.example").read_text(encoding="utf-8"), root)
    with target.open("x", encoding="utf-8", newline="\n") as file:
        file.write(content)
    print(".env를 만들었습니다. 저장소에 올리지 마세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
