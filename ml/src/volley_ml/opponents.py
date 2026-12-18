"""Opponents an agent can train or be evaluated against.

Every opponent returns an absolute IN_* bitmask for the side it plays, so rule
bots and frozen networks are interchangeable (same idea as the web
PlayerController).
"""

from __future__ import annotations

import copy
from typing import Protocol

import numpy as np
import torch
from volley_core import (
    BOT_STRONG,
    BOT_WEAK,
    GameState,
    action_to_input,
    bot_input,
    mirror_input,
    observe,
)
from volley_core import constants as C

from .policies import choose_action


class Opponent(Protocol):
    name: str

    def reset(self) -> None: ...

    def act(self, state: GameState, side: int) -> int: ...


class RuleBotOpponent:
    def __init__(self, level: int) -> None:
        self.level = level
        self.name = "bot-strong" if level >= BOT_STRONG else "bot-weak"

    def reset(self) -> None:
        pass

    def act(self, state: GameState, side: int) -> int:
        return bot_input(state, side, self.level)


class NetOpponent:
    """A frozen score network (policies.score_net). Decides every `frame_skip`
    frames, like the agent, with policies.choose_action: argmax at temperature 0,
    otherwise sampled from softmax(scores / temperature) with its own generator.

    The decision cycle restarts with every rally, like the web controller
    (ModelAgentController) and calibrate.WebAgent: the env skips the pause
    between points without asking the opponent, so a new rally is detected by
    the score having changed since the last frame.
    """

    def __init__(
        self,
        net: torch.nn.Module,
        name: str,
        frame_skip: int = 4,
        temperature: float = 0.0,
        rng: np.random.Generator | None = None,
    ) -> None:
        self.net = net.eval()
        self.name = name
        self.frame_skip = frame_skip
        self.temperature = temperature
        self.rng = rng if rng is not None else np.random.default_rng(0)
        self._input = 0
        self._counter = 0
        self._score: tuple[int, int] | None = None

    def reset(self) -> None:
        self._input = 0
        self._counter = 0
        self._score = None

    def act(self, state: GameState, side: int) -> int:
        score = (state.score[0], state.score[1])
        if state.phase == C.PHASE_PAUSE or score != self._score:
            self._counter = 0
        self._score = score
        if state.phase == C.PHASE_PAUSE:
            self._input = 0
            return 0
        if self._counter % self.frame_skip == 0:
            obs = torch.as_tensor(np.asarray(observe(state, side), dtype=np.float32))[None]
            with torch.no_grad():
                scores = self.net(obs)[0].numpy()
            action = choose_action(scores, self.temperature, self.rng)
            self._input = mirror_input(action_to_input(action), side)
        self._counter += 1
        return self._input


class OpponentPool:
    """Samples an opponent per episode. Rule bots stay in the pool so the agent
    keeps beating the Elo anchors while it trains against past versions of itself."""

    def __init__(
        self, bots: list[Opponent], max_snapshots: int = 10, bot_prob: float = 0.3, seed: int = 0
    ) -> None:
        self.bots = bots
        self.snapshots: list[Opponent] = []
        self.max_snapshots = max_snapshots
        self.bot_prob = bot_prob
        # Each snapshot gets a child generator, so sampling snapshots stay
        # reproducible and never touch the env's or the learner's random state.
        self._seeds = np.random.SeedSequence(seed)

    def add_snapshot(self, net: torch.nn.Module, name: str, temperature: float = 0.0) -> None:
        frozen = copy.deepcopy(net).cpu()
        for p in frozen.parameters():
            p.requires_grad_(False)
        rng = np.random.default_rng(self._seeds.spawn(1)[0])
        self.snapshots.append(NetOpponent(frozen, name, temperature=temperature, rng=rng))
        if len(self.snapshots) > self.max_snapshots:
            self.snapshots.pop(0)

    def sample(self, rng: np.random.Generator) -> Opponent:
        if not self.snapshots or rng.random() < self.bot_prob:
            return self.bots[int(rng.integers(len(self.bots)))]
        return self.snapshots[int(rng.integers(len(self.snapshots)))]


def make_bots(kind: str) -> list[Opponent]:
    """kind: weak | strong | mix"""
    if kind == "weak":
        return [RuleBotOpponent(BOT_WEAK)]
    if kind == "strong":
        return [RuleBotOpponent(BOT_STRONG)]
    if kind == "mix":
        return [RuleBotOpponent(BOT_WEAK), RuleBotOpponent(BOT_STRONG)]
    raise ValueError(f"unknown opponent kind: {kind}")
