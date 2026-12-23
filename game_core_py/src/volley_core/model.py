"""Trained AI opponents: the score network (MLP) and the controller that plays it.

Port of packages/game-core-ts/src/model.ts, standard library only (no numpy,
no ML framework). The server uses it to re-derive the AI inputs of an uploaded
replay (verify.verify_ai_inputs), so it must choose the same action as the
browser on every tick, not just a statistically similar one. The arithmetic
therefore copies the TS code step for step:

- observations and weights are rounded to float32 (``array('f')``, like a
  ``Float32Array``);
- each output is ``bias + w[0]*x[0] + w[1]*x[1] + ...`` summed in that order in
  float64 (Python floats, like JS numbers; float32 x float32 is exact in
  float64), then rounded to float32;
- ReLU (``sum > 0``) between layers, none after the last;
- argmax keeps the lowest index on ties.

Terms with ``x[k] == 0`` are skipped: adding ``w*0`` (a signed zero) leaves a
nonzero sum unchanged and can only flip the sign of a zero sum, which neither
ReLU nor argmax can see. shared/model-parity/ holds TS-made fixtures that the
tests replay tick by tick (``npm run model-parity`` regenerates them).

Sampling at temperature > 0 uses ``Math.random`` in the browser, which the
server cannot reproduce, so load_model() rejects such models for verification.
"""

from __future__ import annotations

import sys
from array import array
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import repeat
from operator import add, mul
from typing import Any

from . import constants as C
from .core import GameState
from .observe import NUM_ACTIONS, OBS_SIZE, action_to_input, mirror_input, observe
from .replay import GAME_ID


class ModelError(ValueError):
    """The manifest entry or the weights file cannot be used."""


class ScoreNetwork:
    """MLP from an export.py ``.bin`` file: little-endian float32, per layer the
    weights [out][in] row-major, then the bias. Immutable after construction."""

    __slots__ = ("_layers", "shape")

    def __init__(self, weights: bytes, shape: Sequence[Sequence[int]]) -> None:
        data = array("f")
        if data.itemsize != 4:
            raise ModelError("this platform has no 4-byte float")
        data.frombytes(weights)
        if sys.byteorder != "little":
            data.byteswap()
        self.shape: tuple[tuple[int, int], ...] = tuple((int(i), int(o)) for i, o in shape)
        # Per layer: columns[k] = weights of input k for every output (the
        # transpose, so one input is applied to all outputs in one C-level map),
        # and the bias.
        self._layers: list[tuple[list[list[float]], list[float]]] = []
        off = 0
        for n_in, n_out in self.shape:
            w = data[off : off + n_in * n_out]
            off += n_in * n_out
            b = data[off : off + n_out]
            off += n_out
            columns = [list(w[k::n_in]) for k in range(n_in)]
            self._layers.append((columns, list(b)))
        if off != len(data):
            raise ModelError(f"weights size {len(data)} does not match layers ({off})")

    def forward(self, obs: Sequence[float]) -> list[float]:
        """Action scores (float32 values as Python floats) for one observation."""
        x: Sequence[float] = array("f", obs)
        last = len(self._layers) - 1
        for li, (columns, bias) in enumerate(self._layers):
            n_out = len(bias)
            s = bias
            for k, xk in enumerate(x):
                if xk != 0.0:
                    # s[o] += columns[k][o] * xk for every o, in input order k.
                    s = list(map(add, s, map(mul, columns[k], repeat(xk, n_out))))
            if li == last:
                x = array("f", s)
            else:
                x = array("f", [v if v > 0 else 0.0 for v in s])
        return list(x)


def choose_action(scores: Sequence[float], temperature: float) -> int:
    """Highest score, lowest index on ties. Only temperature <= 0 is supported
    (see the module docstring)."""
    if not temperature <= 0:  # NaN too: the browser would sample
        raise ModelError("temperature > 0 cannot be reproduced on the server")
    best = 0
    for i in range(1, len(scores)):
        if scores[i] > scores[best]:
            best = i
    return best


@dataclass(frozen=True)
class Model:
    """One deployed opponent: its network and the controller settings from the
    manifest. Load once, then call agent() for each match."""

    id: str
    net: ScoreNetwork
    frame_skip: int
    temperature: float
    reaction_delay: int

    def agent(self) -> ModelAgent:
        return ModelAgent(self.net, self.frame_skip, self.temperature, self.reaction_delay)


class ModelAgent:
    """Plays a score network like the browser (model.ts ModelAgent): decides
    every ``frame_skip`` frames from the observation ``reaction_delay`` frames
    old, restarting the cycle at each serve. One per match; call next() once
    per frame, before step()."""

    __slots__ = ("_net", "frame_skip", "temperature", "reaction_delay", "_action", "_counter", "_history")

    def __init__(self, net: ScoreNetwork, frame_skip: int, temperature: float, reaction_delay: int) -> None:
        self._net = net
        self.frame_skip = frame_skip
        self.temperature = temperature
        self.reaction_delay = reaction_delay
        self._action = 0
        self._counter = 0
        self._history: list[list[float]] = []

    def next(self, state: GameState, side: int) -> int:
        """Absolute IN_* bitmask for ``side`` this frame."""
        self._history.append(observe(state, side))
        if len(self._history) > self.reaction_delay + 1:
            self._history.pop(0)
        if state.phase == C.PHASE_PAUSE:
            # Inputs are ignored between points; the training env skips these frames.
            self._counter = 0
            return 0
        if self._counter % self.frame_skip == 0:
            self._action = choose_action(self._net.forward(self._history[0]), self.temperature)
        self._counter += 1
        return mirror_input(action_to_input(self._action), side)


def _int(entry: dict[str, Any], key: str, minimum: int) -> int:
    v = entry.get(key)
    if not isinstance(v, int) or isinstance(v, bool) or v < minimum:
        raise ModelError(f"{key} {v!r} is not an integer >= {minimum}")
    return v


def load_model(
    entry: dict[str, Any],
    weights: bytes,
    *,
    game_id: str = GAME_ID,
    rules_version: int = C.RULES_VERSION,
) -> Model:
    """Builds a Model from one web manifest entry (apps/web/public/models/
    manifest.json, snake_case) and its ``.bin`` bytes. Raises ModelError if the
    entry is for another game, rule set or observation layout, or cannot be
    reproduced on the server (temperature > 0)."""
    for key, expected in (
        ("game_id", game_id),
        ("rules_version", rules_version),
        ("obs_size", OBS_SIZE),
        ("num_actions", NUM_ACTIONS),
    ):
        got = entry.get(key)
        if got != expected or (key != "game_id" and isinstance(got, bool)):
            raise ModelError(f"{key} {got!r} != {expected!r}")
    layers = entry.get("layers")
    if (
        not isinstance(layers, list)
        or not layers
        or not all(
            isinstance(p, list)
            and len(p) == 2
            and all(isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in p)
            for p in layers
        )
    ):
        raise ModelError(f"layers {layers!r} is not a list of [in, out]")
    chain = [layers[0][0]] + [p[1] for p in layers]
    if (
        chain[0] != OBS_SIZE
        or chain[-1] != NUM_ACTIONS
        or any(layers[i][1] != layers[i + 1][0] for i in range(len(layers) - 1))
    ):
        raise ModelError(f"layers {layers!r} do not chain {OBS_SIZE} -> ... -> {NUM_ACTIONS}")
    temperature = entry.get("temperature")
    if not isinstance(temperature, int | float) or isinstance(temperature, bool):
        raise ModelError(f"temperature {temperature!r} is not a number")
    if not temperature <= 0:  # NaN too: the browser would sample
        raise ModelError(f"temperature {temperature!r} > 0 cannot be reproduced on the server")
    model_id = entry.get("id")
    if not isinstance(model_id, str):
        raise ModelError(f"id {model_id!r} is not a string")
    return Model(
        id=model_id,
        net=ScoreNetwork(weights, layers),
        frame_skip=_int(entry, "frame_skip", 1),
        temperature=float(temperature),
        reaction_delay=_int(entry, "reaction_delay", 0),
    )
