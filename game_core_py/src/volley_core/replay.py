"""Replay format: seed + one byte per frame (low nibble P1 input, high nibble P2).

Port of packages/game-core-ts/src/replay.ts. The API uses run_replay() to
re-simulate uploaded matches and verify the reported result.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field

from . import constants as C
from .core import GameState, hash_state, init, is_terminal, step

REPLAY_VERSION = 1


def pack_inputs(input0: int, input1: int) -> int:
    return (input0 & 0xF) | ((input1 & 0xF) << 4)


def encode_inputs(frames: bytes | list[int]) -> str:
    return base64.b64encode(bytes(b & 0xFF for b in frames)).decode("ascii")


def decode_inputs(b64: str) -> bytes:
    return base64.b64decode(b64)


def make_replay(seed: int, frames: bytes | list[int]) -> dict:
    return {
        "version": REPLAY_VERSION,
        "rulesVersion": C.RULES_VERSION,
        "seed": seed,
        "inputs": encode_inputs(frames),
    }


@dataclass
class ReplayResult:
    state: GameState
    checkpoints: list[list[int]] = field(default_factory=list)


def run_replay(replay: dict, checkpoint_every: int = 30) -> ReplayResult:
    frames = decode_inputs(replay["inputs"])
    state = init(replay["seed"])
    result = ReplayResult(state)
    for byte in frames:
        if is_terminal(state):
            break
        step(state, byte & 0xF, (byte >> 4) & 0xF)
        if state.frame % checkpoint_every == 0:
            result.checkpoints.append([state.frame, hash_state(state)])
    result.checkpoints.append([state.frame, hash_state(state)])
    return result
