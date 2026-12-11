"""Opponents an agent can train or be evaluated against.

Every opponent returns an absolute IN_* bitmask for the side it plays, so rule
bots and frozen networks are interchangeable (same idea as the web
PlayerController).
"""

from __future__ import annotations

import copy
import random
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


class QNetOpponent:
    """A frozen Q-network. Decides every `frame_skip` frames, like the agent."""

    def __init__(self, q_net: torch.nn.Module, name: str, frame_skip: int = 4, epsilon: float = 0.0) -> None:
        self.q_net = q_net.eval()
        self.name = name
        self.frame_skip = frame_skip
        self.epsilon = epsilon
        self._input = 0
        self._counter = 0

    def reset(self) -> None:
        self._input = 0
        self._counter = 0

    def act(self, state: GameState, side: int) -> int:
        if self._counter % self.frame_skip == 0:
            if self.epsilon > 0 and random.random() < self.epsilon:
                action = random.randrange(9)
            else:
                obs = torch.as_tensor(np.asarray(observe(state, side), dtype=np.float32))[None]
                with torch.no_grad():
                    action = int(self.q_net(obs).argmax(dim=1)[0])
            self._input = mirror_input(action_to_input(action), side)
        self._counter += 1
        return self._input


class OpponentPool:
    """Samples an opponent per episode. Rule bots stay in the pool so the agent
    keeps beating the Elo anchors while it trains against past versions of itself."""

    def __init__(self, bots: list[Opponent], max_snapshots: int = 10, bot_prob: float = 0.3) -> None:
        self.bots = bots
        self.snapshots: list[Opponent] = []
        self.max_snapshots = max_snapshots
        self.bot_prob = bot_prob

    def add_snapshot(self, q_net: torch.nn.Module, name: str) -> None:
        frozen = copy.deepcopy(q_net).cpu()
        for p in frozen.parameters():
            p.requires_grad_(False)
        self.snapshots.append(QNetOpponent(frozen, name))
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
