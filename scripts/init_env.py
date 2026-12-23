"""`.env.example`로 로컬 개발용 `.env`를 만든다. 이미 있으면 내용을 바꾸지 않는다.

- `POSTGRES_PASSWORD`: 무작위 값.
- `COMPOSE_PROJECT_NAME`: 폴더 이름과 절대 경로 해시. 같은 PC의 클론·worktree마다 달라서
  컨테이너와 DB 볼륨이 섞이지 않고, 한 폴더의 `docker compose down -v`가 다른 폴더 DB를 지우지 않는다.

`.env`가 이미 있는데 `COMPOSE_PROJECT_NAME`이 없거나 비어 있으면 경고하고 넣을 줄을 알려 준다.
(`compose.yaml`도 이 값이 없으면 멈춘다.) `.env`의 다른 값은 읽어서 출력하지 않는다.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECT_KEY = "COMPOSE_PROJECT_NAME"


def project_name(root: Path) -> str:
    """Compose 프로젝트 이름 규칙(소문자, 숫자, -, _)에 맞춘 폴더별 이름."""
    folder = re.sub(r"[^a-z0-9_-]+", "-", root.name.lower()).strip("-_") or "dev"
    digest = hashlib.sha256(str(root).lower().encode("utf-8")).hexdigest()[:8]
    return f"game-cat-{folder}-{digest}"


def render(example: str, root: Path) -> str:
    values = {
        PROJECT_KEY: project_name(root),
        "POSTGRES_PASSWORD": secrets.token_urlsafe(32),
    }
    lines = example.splitlines()
    for name, value in values.items():
        # 이름이 바뀌었는데 빈 값으로 넘어가지 않도록 없으면 여기서 실패한다.
        lines[lines.index(f"{name}=")] = f"{name}={value}"
    return "\n".join(lines) + "\n"


def has_project_name(env_text: str) -> bool:
    """`.env` 내용에 비어 있지 않은 COMPOSE_PROJECT_NAME이 있는가. 다른 줄은 보지 않는다."""
    for line in env_text.splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key.strip() == PROJECT_KEY and value.strip().strip("'\""):
            return True
    return False


def main(root: Path = ROOT) -> int:
    target = root / ".env"
    if target.exists():
        if has_project_name(target.read_text(encoding="utf-8")):
            print(".env가 이미 있어 그대로 둡니다.")
            return 0
        print(
            f"경고: .env에 {PROJECT_KEY} 값이 없습니다. 이대로는 docker compose가 멈춥니다.\n"
            "같은 PC의 다른 클론과 DB 볼륨이 섞이지 않도록 .env에 아래 한 줄을 넣으세요"
            "(빈 줄이 이미 있으면 그 줄을 바꿉니다).\n"
            f"{PROJECT_KEY}={project_name(root)}",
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
