"""리플레이 파일 저장. 지금은 로컬 폴더(설정 REPLAY_DIR)에 둔다. 클라우드 버킷은 8단계.

키는 `replays/{game_id}/{yyyy}/{mm}/{match_id}.json.gz`(연월은 서버 started_at, UTC). 파일은 gzip JSON이다.
"""

from __future__ import annotations

import gzip
import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from game_cat_api.config import get_settings


class StorageError(Exception):
    pass


def replay_key(game_id: str, started_at: datetime, match_id: uuid.UUID) -> str:
    when = started_at.astimezone(UTC)
    return f"replays/{game_id}/{when:%Y}/{when:%m}/{match_id}.json.gz"


def _path(key: str) -> Path:
    root = Path(get_settings().replay_dir).resolve()
    path = (root / key).resolve()
    if root not in path.parents:
        raise StorageError("invalid key")
    return path


def save(key: str, document: dict[str, Any]) -> None:
    path = _path(key)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(json.dumps(document, ensure_ascii=False).encode("utf-8")))
        os.replace(tmp, path)
    except OSError as exc:
        raise StorageError("write failed") from exc


def delete(key: str) -> bool:
    """파일을 지운다. 이미 없으면 성공으로 보고 False를 돌려준다(여러 번 불러도 같다).

    저장 폴더 자체가 없으면 파일이 없는 것이 아니라 설정이나 연결이 잘못된 것이므로 StorageError다.
    """
    path = _path(key)
    try:
        # 쓰다가 멈춘 임시 파일에도 원본이 들어 있을 수 있다.
        path.with_suffix(".tmp").unlink(missing_ok=True)
        path.unlink()
    except FileNotFoundError:
        if not root_exists():
            raise StorageError("replay root is missing") from None
        return False
    except OSError as exc:
        raise StorageError("delete failed") from exc
    return True


def root_exists() -> bool:
    try:
        return Path(get_settings().replay_dir).is_dir()
    except OSError as exc:
        raise StorageError("replay root is not accessible") from exc


def load(key: str) -> dict[str, Any] | None:
    path = _path(key)
    try:
        return json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise StorageError("read failed") from exc
