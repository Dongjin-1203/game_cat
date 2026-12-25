"""Gymnasium environment: the agent plays one side of Volley Cat against an opponent.

- Observation: volley_core.observe() from the agent's side (20 floats, mirrored
  so the agent always sees itself on the left). With score_blind the two score
  inputs are always 0, as in the rally copy (rallies.py, issue #47).
- Action: 9 discrete actions {stay, left, right} x {none, jump, spike}, in the
  mirrored view; mapped back with mirror_input().
- One decision every `frame_skip` frames (60 fps / 4 = 15 Hz).
- Reward: +1 per point won, -1 per point lost, plus a small optional bonus for
  touching the ball (annealed to 0 by the training script). A 4th-touch fault
  earns no touch bonus, so it costs -1 whether or not it ends the game.
- Episode: one full game (first to 15). Truncated after `max_decisions` because
  evenly matched bots can rally for a very long time.
"""

from __future__ import annotations

from typing import Any, Callable

import gymnasium as gym
import numpy as np
from gymnasium import spaces
from volley_core import (
    NUM_ACTIONS,
    OBS_SIZE,
    GameState,
    action_to_input,
    constants as C,
    init,
    is_terminal,
    mirror_input,
    observe,
    step,
)

from .opponents import Opponent, OpponentPool

FRAME_SKIP = 4
# observe(): own score, opponent's score
SCORE_INPUTS = (16, 17)


class VolleyEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(
        self,
        opponent_fn: Callable[[np.random.Generator], Opponent],
        frame_skip: int = FRAME_SKIP,
        max_decisions: int = 3000,
        touch_reward: float = 0.0,
        agent_side: int | None = None,
        pool: OpponentPool | None = None,
        score_blind: bool = False,
    ) -> None:
        """
        opponent_fn: called at every reset to pick this episode's opponent.
        agent_side: 0, 1, or None to pick a random side each episode.
        """
        super().__init__()
        self.observation_space = spaces.Box(low=-2.0, high=2.0, shape=(OBS_SIZE,), dtype=np.float32)
        self.action_space = spaces.Discrete(NUM_ACTIONS)
        self.opponent_fn = opponent_fn
        self.frame_skip = frame_skip
        self.max_decisions = max_decisions
        self.touch_reward = touch_reward
        self.fixed_side = agent_side
        self.pool = pool
        self.score_blind = score_blind

        self.state: GameState | None = None
        self.side = 0
        self.opponent: Opponent | None = None
        self.decisions = 0

    # Called through VecEnv.env_method so it also works with subprocess envs.
    def set_touch_reward(self, value: float) -> None:
        self.touch_reward = value

    def add_snapshot(self, net: Any, name: str, temperature: float = 0.0) -> None:
        if self.pool is not None:
            self.pool.add_snapshot(net, name, temperature)

    def _obs(self) -> np.ndarray:
        assert self.state is not None
        obs = np.asarray(observe(self.state, self.side), dtype=np.float32)
        if self.score_blind:
            obs[list(SCORE_INPUTS)] = 0.0
        return obs

    def _skip_pause(self) -> None:
        """Pauses between points need no decisions."""
        assert self.state is not None
        while self.state.phase == C.PHASE_PAUSE:
            step(self.state, 0, 0)

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        super().reset(seed=seed)
        rng = self.np_random
        self.side = int(rng.integers(2)) if self.fixed_side is None else self.fixed_side
        self.state = init(int(rng.integers(2**32)))
        self.opponent = self.opponent_fn(rng)
        self.opponent.reset()
        self.decisions = 0
        self._skip_pause()
        return self._obs(), {"opponent": self.opponent.name, "side": self.side}

    def step(self, action: int):
        assert self.state is not None and self.opponent is not None
        s = self.state
        me = self.side
        agent_input = mirror_input(action_to_input(int(action)), me)
        reward = 0.0
        point = 0

        for _ in range(self.frame_skip):
            opp_input = self.opponent.act(s, 1 - me)
            inputs = (agent_input, opp_input) if me == 0 else (opp_input, agent_input)
            before = (s.score[0], s.score[1])
            events = step(s, inputs[0], inputs[1])
            # A fault's touch is excluded by the event flag, not by the cooldown: the
            # rally reset clears cooldowns, but only when the point does not end the game.
            legal_hit = events & C.EV_HIT and not events & C.EV_FAULT
            if legal_hit and s.players[me].hit_cooldown == C.HIT_COOLDOWN:
                reward += self.touch_reward
            if events & C.EV_SCORE:
                point = 1 if s.score[me] > before[me] else -1
                reward += point
                break

        self._skip_pause()
        self.decisions += 1
        terminated = is_terminal(s)
        truncated = not terminated and self.decisions >= self.max_decisions
        info = {"point": point, "score": (s.score[me], s.score[1 - me]), "opponent": self.opponent.name}
        return self._obs(), reward, terminated, truncated, info
