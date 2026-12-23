"""Volley Cat game core (Python). Mirrors packages/game-core-ts."""

from . import constants
from .bot import BOT_STRONG, BOT_WEAK, bot_input, predict_landing_x, spike_clears_net
from .core import (
    Ball,
    GameState,
    Player,
    div,
    hash_state,
    init,
    is_terminal,
    rng_next,
    step,
    step_ball_free,
    to_array,
    winner,
)
from .observe import NUM_ACTIONS, OBS_SIZE, action_to_input, mirror_input, observe
from .replay import (
    GAME_ID,
    REPLAY_VERSION,
    decode_inputs,
    encode_inputs,
    make_replay,
    pack_inputs,
    run_replay,
)
from .verify import MAX_REPLAY_FRAMES, Rally, ReplayRejected, ReplaySummary, verify_replay

__all__ = [
    "BOT_STRONG",
    "BOT_WEAK",
    "GAME_ID",
    "MAX_REPLAY_FRAMES",
    "NUM_ACTIONS",
    "OBS_SIZE",
    "REPLAY_VERSION",
    "Ball",
    "GameState",
    "Player",
    "Rally",
    "ReplayRejected",
    "ReplaySummary",
    "action_to_input",
    "bot_input",
    "constants",
    "decode_inputs",
    "div",
    "encode_inputs",
    "hash_state",
    "init",
    "is_terminal",
    "make_replay",
    "mirror_input",
    "observe",
    "pack_inputs",
    "predict_landing_x",
    "rng_next",
    "run_replay",
    "spike_clears_net",
    "step",
    "step_ball_free",
    "to_array",
    "verify_replay",
    "winner",
]
