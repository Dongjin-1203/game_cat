"""character_key가 배포 manifest, 상대 목록 응답, 화면 그림에서 서로 맞는지 확인한다.

manifest에 값이 없으면 등록 명령이 opponent_id를 대신 넣으므로, 빠진 것을 여기서 잡는다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from game_cat_api.config import get_settings
from game_cat_api.opponents_import import register
from tests.support import BASE

MODELS_DIR = Path(get_settings().model_weights_dir)
WEB_DIR = Path(__file__).resolve().parents[2] / "web"
CAT_ART = WEB_DIR / "src/components/common/CatArt.tsx"

# PM 확정 2026-12-24(#58)
CHARACTER_KEYS = {
    "volley-easy": "kitten",
    "volley-normal": "trainee",
    "volley-hard": "veteran",
    "volley-champion": "champion",
}


def _manifest() -> dict:
    return json.loads((MODELS_DIR / "manifest.json").read_text(encoding="utf-8"))


def _art_by_key(source: str) -> dict[str, str]:
    """CatArt.tsx의 `키: "/art/파일.svg"` 대응표."""
    return dict(re.findall(r'["\']?([\w-]+)["\']?\s*:\s*["\'](/art/[\w.-]+)["\']', source))


def test_manifest_and_api_use_the_decided_character_keys(client, db):
    manifest = _manifest()
    if not any("character_key" in m for m in manifest["models"]):
        pytest.skip("manifest에 character_key가 아직 없다. #63이 머지되면 저절로 켜진다")
    assert {m["id"]: m.get("character_key") for m in manifest["models"]} == CHARACTER_KEYS

    report = register(db, manifest, MODELS_DIR)
    db.commit()
    assert report.skipped == []

    items = client.get(f"{BASE}/games/volleyball/opponents").json()["items"]
    assert {i["opponent_id"]: i["character_key"] for i in items} == CHARACTER_KEYS


def test_every_character_key_has_a_picture_on_the_screen():
    if not CAT_ART.is_file():
        pytest.skip("웹 코드가 없는 환경(api 이미지)이다. 저장소 전체를 받는 CI api 검사에서 돈다")
    art = _art_by_key(CAT_ART.read_text(encoding="utf-8"))
    if "kitten" not in art:
        pytest.skip("화면이 아직 difficulty로 그림을 고른다. #57이 머지되면 저절로 켜진다")
    missing = set(CHARACTER_KEYS.values()) - art.keys()
    assert not missing
    for key in CHARACTER_KEYS.values():
        assert (WEB_DIR / "public" / art[key].lstrip("/")).is_file(), key
