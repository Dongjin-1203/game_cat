"""정상 경기 하나가 실제 저장 폴더에 저장되는지 api 컨테이너 안에서 확인한다(CI `dev environment`).

DB 테이블을 만들고 AI 상대를 등록한 뒤 저장소 루트에서 실행한다. 개발 DB에 합성 게스트 경기가 하나 남는다.
    docker compose cp apps/web/public/models api:/tmp/models
    docker compose exec -T api python - < scripts/check_match_save.py

경기는 합성이다. 유저(P1)는 코어의 규칙 봇, AI(P2)는 등록한 모델이 고른 입력이라 AI 입력을 대조하는 서버에서도 통과한다.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

import psycopg
from game_cat_api import storage
from game_cat_api.config import get_settings
from volley_core import BOT_STRONG, bot_input, init, is_terminal, load_model, pack_inputs, step
from volley_core.constants import RULES_VERSION

MATCHES = "http://127.0.0.1:8000/api/v1/games/volleyball/matches"
MODELS_DIR = Path("/tmp/models")
OPPONENT = "volley-champion"
# 서버 사용자가 고칠 수 없어야 하는 곳(코드, 의존성, 저장 폴더의 위)
READ_ONLY = ("/srv/api", "/srv/api/var", "/opt/venv", "/game_core_py")


def check_permissions() -> None:
    assert os.getuid() != 0, "서버 컨테이너가 root로 돈다"
    writable = [path for path in READ_ONLY if os.access(path, os.W_OK)]
    assert not writable, f"쓰기 권한이 없어야 하는 폴더에 쓸 수 있다: {writable}"


def post(url: str, body: dict, cookie: str = "") -> tuple[int, dict, str]:
    headers = {"Content-Type": "application/json", "Origin": get_settings().origin_list[0]}
    if cookie:
        headers["Cookie"] = cookie
    request = urllib.request.Request(url, json.dumps(body).encode(), headers)
    try:
        response = urllib.request.urlopen(request, timeout=120)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        # 쿠키가 Secure라 http에서는 자동으로 다시 보내지지 않는다. 이름과 값만 직접 옮긴다.
        set_cookie = response.headers.get("Set-Cookie", "").split(";")[0]
        return response.status, json.loads(response.read()), set_cookie


def play(seed: int) -> bytes:
    manifest = json.loads((MODELS_DIR / "manifest.json").read_text(encoding="utf-8"))
    entry = next(e for e in manifest["models"] if e["id"] == OPPONENT)
    agent = load_model(entry, (MODELS_DIR / Path(entry["file"]).name).read_bytes()).agent()
    state = init(seed)
    frames = bytearray()
    while not is_terminal(state):
        byte = pack_inputs(bot_input(state, 0, BOT_STRONG), agent.next(state, 1))
        frames.append(byte)
        step(state, byte & 0xF, byte >> 4)
    return bytes(frames)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--saved-before", type=int, default=0, help="이미 저장돼 있어야 하는 리플레이 수"
    )
    args = parser.parse_args()

    check_permissions()
    replays = Path(get_settings().replay_dir)
    before = len(list(replays.rglob("*.json.gz")))
    assert before >= args.saved_before, (
        f"기존 리플레이가 {before}개뿐이다(기대 {args.saved_before}개 이상)"
    )

    status, started, cookie = post(MATCHES, {"opponent_id": OPPONENT})
    assert status == 201, f"경기 시작 {status} {started}"
    frames = play(started["seed"])
    with psycopg.connect(get_settings().database_url) as db:
        # 서버 시각 검사를 통과하도록 시작 시각을 경기 길이만큼 당긴다.
        db.execute(
            "UPDATE matches SET started_at = started_at - make_interval(secs => %s) WHERE match_id = %s",
            (len(frames) // 60 + 5, started["match_id"]),
        )

    replay = {
        "game_id": "volleyball",
        "version": 2,
        "rules_version": RULES_VERSION,
        "seed": started["seed"],
        "inputs": base64.b64encode(frames).decode("ascii"),
    }
    body = {"end_reason": "completed", "rules_version": RULES_VERSION, "replay": replay}
    status, saved, _ = post(f"{MATCHES}/{started['match_id']}/result", body, cookie)
    assert status == 200, f"결과 저장 {status} {saved}"

    with psycopg.connect(get_settings().database_url) as db:
        (key,) = db.execute(
            "SELECT replay_key FROM matches WHERE match_id = %s", (started["match_id"],)
        ).fetchone()
    document = storage.load(key)
    assert document is not None and document["inputs"] == replay["inputs"], (
        "저장한 리플레이가 다르다"
    )
    print(f"결과 저장 200, 리플레이 {before} -> {before + 1}개, uid {os.getuid()}, {len(frames)}틱")


if __name__ == "__main__":
    main()
