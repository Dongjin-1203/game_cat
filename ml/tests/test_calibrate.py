import numpy as np
from volley_core import OBS_SIZE, init, step
from volley_core import constants as C

from volley_ml.calibrate import Trial, WebAgent, calibrate, choose_action, pick, play_vs_bot


def random_layers(seed=0, hidden=16):
    rng = np.random.default_rng(seed)
    return [
        (rng.normal(size=(hidden, OBS_SIZE)).astype(np.float32), rng.normal(size=hidden).astype(np.float32)),
        (rng.normal(size=(9, hidden)).astype(np.float32), rng.normal(size=9).astype(np.float32)),
    ]


def test_choose_action_greedy_and_softmax():
    rng = np.random.default_rng(0)
    q = np.array([0.0, 1.0, 0.5], dtype=np.float32)
    assert choose_action(q, 0.0, rng) == 1
    # Very high temperature is close to uniform; very low is close to greedy.
    counts = np.bincount([choose_action(q, 100.0, rng) for _ in range(3000)], minlength=3)
    assert counts.min() > 800
    assert all(choose_action(q, 0.001, rng) == 1 for _ in range(50))


def test_web_agent_idles_in_pause_and_restarts_cycle():
    s = init(1)
    assert s.phase == C.PHASE_PAUSE
    agent = WebAgent(random_layers(), 0.0, 0, np.random.default_rng(0))
    while s.phase == C.PHASE_PAUSE:
        assert agent.next(s, 0) == 0
        assert agent.counter == 0
        step(s, 0, 0)
    agent.next(s, 0)
    assert agent.counter == 1


def test_web_agent_uses_delayed_observation():
    s = init(2)
    agent = WebAgent(random_layers(), 0.0, 3, np.random.default_rng(0))
    for _ in range(10):
        agent.next(s, 0)
        step(s, 0, 0)
    assert len(agent.history) == 4


def test_pick_prefers_no_noise_then_small_delay_within_tolerance():
    trials = [
        Trial("m", 4, 0.1, 0, 0, 1100),
        Trial("m", 8, 0.0, 0, 0, 1120),
        Trial("m", 6, 0.0, 0, 0, 1135),
        Trial("m", 2, 0.0, 0, 0, 1300),
    ]
    assert (pick(trials, 1110).reaction_delay, pick(trials, 1110).temperature) == (6, 0.0)
    assert pick(trials, 1400).reaction_delay == 2  # nothing close: nearest wins


def test_play_vs_bot_counts_points():
    r = play_vs_bot(random_layers(), 0.1, 2, 0, 6, seed=3)
    assert r.points == 6


def test_calibrate_returns_all_tiers():
    trials, chosen = calibrate({"a": random_layers(1)}, n_points=4, workers=1, delays=(0, 4), temperatures=(0.0, 0.2))
    assert len(trials) == 4
    assert set(chosen) == {"easy", "normal", "hard", "champion"}
    assert chosen["champion"].reaction_delay == 0 and chosen["champion"].temperature == 0


def test_verify_elo_runs_over_seeds():
    from volley_ml.calibrate import verify_elo

    v = verify_elo(random_layers(2), 2, 0.1, n_points=4, seeds=(1, 2), workers=1)
    assert v.valid and 0 < v.elo < 3000
