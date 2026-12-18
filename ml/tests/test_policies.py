import random

import numpy as np
import pytest
import torch
from stable_baselines3 import PPO
from stable_baselines3.common.vec_env import DummyVecEnv
from volley_core import BOT_WEAK, OBS_SIZE, action_to_input, init, step
from volley_core import constants as C

from volley_ml.dqn import DoubleDQN
from volley_ml.env import VolleyEnv
from volley_ml.opponents import NetOpponent, OpponentPool, RuleBotOpponent, make_bots
from volley_ml.policies import choose_action, load_model, make_policy, score_net
from volley_ml.tracking import experiment_name


def weak_venv():
    bot = RuleBotOpponent(BOT_WEAK)
    return DummyVecEnv([lambda: VolleyEnv(lambda _rng: bot)])


def constant_net(scores):
    """A network that outputs `scores` for every observation."""
    net = torch.nn.Linear(OBS_SIZE, len(scores))
    with torch.no_grad():
        net.weight.zero_()
        net.bias.copy_(torch.tensor(scores, dtype=torch.float32))
    return net


def obs_batch(n=16, seed=0):
    return torch.from_numpy(np.random.default_rng(seed).uniform(-1, 1, size=(n, OBS_SIZE)).astype(np.float32))


def test_score_net_of_dqn_is_its_q_net():
    model = DoubleDQN("MlpPolicy", weak_venv(), policy_kwargs={"net_arch": [16]}, learning_starts=10, device="cpu")
    assert score_net(model) is model.q_net


def test_score_net_of_ppo_gives_the_policy_logits():
    model = PPO(
        "MlpPolicy",
        weak_venv(),
        n_steps=32,
        batch_size=32,
        policy_kwargs={"net_arch": [16, 16], "activation_fn": torch.nn.ReLU},
        device="cpu",
        seed=0,
    )
    x = obs_batch()
    with torch.no_grad():
        scores = score_net(model)(x)
        logits = model.policy.get_distribution(x).distribution.logits
    assert scores.shape == (16, 9)
    # Categorical normalises its logits; the softmax is what matters.
    torch.testing.assert_close(scores.softmax(-1), logits.softmax(-1))


@pytest.mark.parametrize("algo", ["dqn", "ppo"])
def test_load_model_round_trip(tmp_path, algo):
    if algo == "dqn":
        model = DoubleDQN("MlpPolicy", weak_venv(), policy_kwargs={"net_arch": [16]}, device="cpu")
    else:
        model = PPO("MlpPolicy", weak_venv(), n_steps=32, batch_size=32, policy_kwargs={"net_arch": [16]}, device="cpu")
    model.save(tmp_path / "m.zip")
    loaded = load_model(tmp_path / "m.zip", algo, device="cpu")
    x = obs_batch()
    with torch.no_grad():
        torch.testing.assert_close(score_net(loaded)(x), score_net(model)(x))


def test_load_model_rejects_unknown_algo(tmp_path):
    with pytest.raises(ValueError):
        load_model(tmp_path / "m.zip", "a2c")


def test_make_policy_argmax_at_zero_temperature():
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 32), torch.nn.ReLU(), torch.nn.Linear(32, 9))
    policy = make_policy(net, 0.0, seed=0)
    x = obs_batch(50)
    with torch.no_grad():
        expected = net(x).argmax(1).tolist()
    assert [policy(o.numpy()) for o in x] == expected


def test_sampling_uses_only_its_own_generator():
    """Evaluating with temperature > 0 must not move the global random states the
    learner samples from (numpy, random, torch)."""
    net = constant_net([0.0] * 9)
    np.random.seed(1)
    random.seed(1)
    torch.manual_seed(1)
    before = (np.random.get_state(legacy=False), random.getstate(), torch.get_rng_state().clone())
    policy = make_policy(net, 1.0, seed=5)
    actions = [policy(np.zeros(OBS_SIZE, dtype=np.float32)) for _ in range(200)]
    assert len(set(actions)) > 1
    # The whole state (key, position, cached gaussian), not only the key vector.
    np.testing.assert_equal(np.random.get_state(legacy=False), before[0])
    assert random.getstate() == before[1]
    assert torch.equal(torch.get_rng_state(), before[2])
    again = make_policy(net, 1.0, seed=5)
    assert [again(np.zeros(OBS_SIZE, dtype=np.float32)) for _ in range(200)] == actions


def play_state(seed=3):
    s = init(seed)
    while s.phase == C.PHASE_PAUSE:
        step(s, 0, 0)
    return s


def test_net_opponent_samples_softmax_at_temperature_one():
    scores = np.array([2.0, 1.0, 0.0, -1.0, 0.5, 0.0, 0.0, 1.5, -2.0])
    opp = NetOpponent(constant_net(scores), "t1", frame_skip=1, temperature=1.0, rng=np.random.default_rng(0))
    s = play_state()
    to_action = {action_to_input(a): a for a in range(9)}
    n = 20_000
    counts = np.bincount([to_action[opp.act(s, 0)] for _ in range(n)], minlength=9)
    expected = np.exp(scores) / np.exp(scores).sum()
    np.testing.assert_allclose(counts / n, expected, atol=0.015)


def test_net_opponent_same_seed_same_actions():
    net = constant_net([0.0] * 9)
    s = play_state()

    def run(seed):
        opp = NetOpponent(net, "t1", frame_skip=1, temperature=1.0, rng=np.random.default_rng(seed))
        return [opp.act(s, 0) for _ in range(100)]

    assert run(7) == run(7)
    assert run(7) != run(8)


def test_net_opponent_argmax_at_zero_temperature():
    opp = NetOpponent(constant_net([0, 0, 0, 3, 0, 0, 0, 0, 0]), "t0", frame_skip=1)
    s = play_state()
    assert {opp.act(s, 0) for _ in range(20)} == {action_to_input(3)}


def test_net_opponent_restarts_its_decision_cycle_every_rally():
    """The first frame of every rally is a decision (counter 0 -> 1), like the web
    controller. Before the fix the counter carried over from the last rally."""
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 9))
    torch.manual_seed(0)
    opp = NetOpponent(net, "snap", frame_skip=4)
    env = VolleyEnv(lambda _rng: opp, agent_side=0)
    env.reset(seed=0)
    rng = np.random.default_rng(0)
    act = opp.act
    rally_starts = []
    last = None

    def recording_act(state, side):
        nonlocal last
        out = act(state, side)
        score = tuple(state.score)
        if score != last:
            rally_starts.append(opp._counter)
            last = score
        return out

    opp.act = recording_act
    for _ in range(3000):
        _, _, term, trunc, _ = env.step(int(rng.integers(9)))
        if term or trunc:
            env.reset()
            last = None
    assert len(rally_starts) > 50
    assert set(rally_starts) == {1}


def test_pool_snapshot_takes_temperature_and_seeded_generator():
    def sampled_actions(seed):
        pool = OpponentPool(make_bots("weak"), seed=seed)
        pool.add_snapshot(constant_net([0.0] * 9), "self@0", temperature=1.0)
        snap = pool.snapshots[0]
        assert isinstance(snap, NetOpponent) and snap.temperature == 1.0
        s = play_state()
        snap.frame_skip = 1
        return [snap.act(s, 0) for _ in range(50)]

    assert sampled_actions(0) == sampled_actions(0)
    assert sampled_actions(0) != sampled_actions(1)


def test_choose_action_matches_softmax_rule():
    rng = np.random.default_rng(0)
    q = np.array([0.0, 1.0, 0.5], dtype=np.float32)
    assert choose_action(q, 0.0, rng) == 1


def test_experiment_names():
    assert experiment_name("dqn") == "volley-dqn"
    assert experiment_name("ppo") == "volley-ppo"
    assert experiment_name("ppo", "volley-compare") == "volley-compare"
    with pytest.raises(ValueError):
        experiment_name("a2c")
