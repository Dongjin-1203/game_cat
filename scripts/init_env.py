"""`.env.example`로 로컬 개발용 `.env`를 만든다. 이미 있으면 건드리지 않는다.

- `POSTGRES_PASSWORD`: 무작위 값.
- `COMPOSE_PROJECT_NAME`: 폴더 이름과 절대 경로 해시. 같은 PC의 클론·worktree마다 달라서
  컨테이너와 DB 볼륨이 섞이지 않고, 한 폴더의 `docker compose down -v`가 다른 폴더 DB를 지우지 않는다.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def project_name(root: Path) -> str:
    """Compose 프로젝트 이름 규칙(소문자, 숫자, -, _)에 맞춘 폴더별 이름."""
    folder = re.sub(r"[^a-z0-9_-]+", "-", root.name.lower()).strip("-_") or "dev"
    digest = hashlib.sha256(str(root).lower().encode("utf-8")).hexdigest()[:8]
    return f"game-cat-{folder}-{digest}"


def render(example: str, root: Path) -> str:
    values = {
        "COMPOSE_PROJECT_NAME": project_name(root),
        "POSTGRES_PASSWORD": secrets.token_urlsafe(32),
    }
    lines = example.splitlines()
    for name, value in values.items():
        # 이름이 바뀌었는데 빈 값으로 넘어가지 않도록 없으면 여기서 실패한다.
        lines[lines.index(f"{name}=")] = f"{name}={value}"
    return "\n".join(lines) + "\n"


def main() -> int:
    target = ROOT / ".env"
    if target.exists():
        print(".env가 이미 있어 그대로 둡니다.")
        return 0
    content = render((ROOT / ".env.example").read_text(encoding="utf-8"), ROOT)
    with target.open("x", encoding="utf-8", newline="\n") as file:
        file.write(content)
    print(".env를 만들었습니다. 저장소에 올리지 마세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
