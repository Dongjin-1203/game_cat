"""배포 모델이 P2를 둔 합성 경기. 유저 쪽(P1)은 코어의 규칙 봇이다."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from volley_core import (
    BOT_STRONG,
    MAX_REPLAY_FRAMES,
    bot_input,
    init,
    is_terminal,
    load_model,
    pack_inputs,
    step,
)

from game_cat_api.config import get_settings

MODELS_DIR = Path(get_settings().model_weights_dir)
OPPONENT = "volley-champion"
SEED = 1


def manifest() -> dict:
    return json.loads((MODELS_DIR / "manifest.json").read_text(encoding="utf-8"))


def manifest_entry(opponent_id: str = OPPONENT) -> dict:
    return next(e for e in manifest()["models"] if e["id"] == opponent_id)


def weights_file(opponent_id: str = OPPONENT) -> Path:
    """manifest가 가리키는 가중치 파일. 이름은 가중치를 바꿀 때마다 달라진다."""
    return MODELS_DIR / Path(manifest_entry(opponent_id)["file"]).name


@cache
def model_frames(seed: int = SEED, *, idle_ai: bool = False) -> bytes:
    """idle_ai면 AI가 가만히 있는(입력 0) 꾸민 경기다."""
    entry = manifest_entry()
    agent = load_model(entry, weights_file().read_bytes()).agent()
    state = init(seed)
    frames = bytearray()
    while not is_terminal(state) and len(frames) < MAX_REPLAY_FRAMES:
        ai = 0 if idle_ai else agent.next(state, 1)
        byte = pack_inputs(bot_input(state, 0, BOT_STRONG), ai)
        frames.append(byte)
        step(state, byte & 0xF, (byte >> 4) & 0xF)
    return bytes(frames)


def flip_ai_input(frames: bytes) -> bytes:
    """가운데 틱의 AI 입력 한 비트만 바꾼다."""
    changed = bytearray(frames)
    changed[len(frames) // 2] ^= 0x10
    return bytes(changed)
