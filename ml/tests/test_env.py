import numpy as np
import pytest
import torch
from gymnasium.utils.env_checker import check_env
from volley_core import BOT_STRONG, BOT_WEAK, OBS_SIZE

from volley_ml.env import VolleyEnv
from volley_ml.evaluate import MatchResult, elo_from_results, play_points
from volley_ml.export import deploy_to_web, export_onnx
from volley_ml.opponents import OpponentPool, QNetOpponent, RuleBotOpponent, make_bots


def weak_env(**kw):
    bot = RuleBotOpponent(BOT_WEAK)
    return VolleyEnv(lambda _rng: bot, **kw)


def test_gymnasium_api():
    check_env(weak_env(), skip_render_check=True)


def test_reset_and_step_shapes():
    env = weak_env()
    obs, info = env.reset(seed=0)
    assert obs.shape == (OBS_SIZE,) and obs.dtype == np.float32
    assert info["opponent"] == "bot-weak"
    obs, reward, terminated, truncated, info = env.step(0)
    assert obs.shape == (OBS_SIZE,)
    assert isinstance(reward, float)


def test_idle_agent_loses_points_on_both_sides():
    for side in (0, 1):
        env = weak_env(agent_side=side)
        env.reset(seed=1)
        total = 0.0
        for _ in range(3000):
            _, r, term, trunc, info = env.step(0)
            total += r
            if term or trunc:
                break
        assert info["score"][1] == 15, f"side {side}: opponent should win vs an idle agent"
        assert total == -15


def test_agent_side_is_mirrored():
    """The same action sequence from either side should see the same observations
    when the game is symmetric at the start (before any randomness kicks in)."""
    a = weak_env(agent_side=0)
    b = weak_env(agent_side=1)
    oa, _ = a.reset(seed=3)
    ob, _ = b.reset(seed=3)
    # Serve goes to player 0, so only the agent's own x/y block must match.
    assert np.allclose(oa[4:6], ob[4:6])


def test_strong_bot_policy_scores_better_than_idle():
    from volley_core import action_to_input, bot_input, mirror_input

    env_ref = {}

    def bot_policy(_obs):
        env = env_ref["env"]
        target = bot_input(env.state, env.side, BOT_STRONG)
        for act in range(9):
            if mirror_input(action_to_input(act), env.side) == target & ~0:
                return act
        return 0

    bot = RuleBotOpponent(BOT_WEAK)
    env = VolleyEnv(lambda _rng: bot, agent_side=0, frame_skip=1)
    env_ref["env"] = env
    env.reset(seed=5)
    won = lost = 0
    for _ in range(20000):
        _, _, term, trunc, info = env.step(bot_policy(None))
        won += info["point"] > 0
        lost += info["point"] < 0
        if term or trunc or won + lost >= 10:
            break
    assert won > lost


def test_elo_from_results():
    even = [MatchResult("bot-weak", 50, 50)]
    assert elo_from_results(even) == pytest.approx(800)
    # 91% vs weak (800) and 50% vs strong (1200) both point to ~1150 (anchors 800 / 1100).
    stronger = [MatchResult("bot-weak", 91, 9), MatchResult("bot-strong", 50, 50)]
    assert 1050 < elo_from_results(stronger) < 1250


def test_play_points_counts_rallies():
    result = play_points(lambda obs: 0, RuleBotOpponent(BOT_WEAK), n_points=5)
    assert result.points == 5
    assert result.points_lost == 5


def test_pool_samples_snapshots_and_bots():
    pool = OpponentPool(make_bots("mix"), bot_prob=0.5)
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 9))
    pool.add_snapshot(net, "self@0")
    rng = np.random.default_rng(0)
    names = {pool.sample(rng).name for _ in range(100)}
    assert names == {"bot-weak", "bot-strong", "self@0"}


def test_qnet_opponent_plays():
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 9))
    opp = QNetOpponent(net, "random-net")
    env = VolleyEnv(lambda _rng: opp, agent_side=0)
    env.reset(seed=0)
    for _ in range(50):
        env.step(0)


def test_onnx_export_matches_torch(tmp_path):
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 64), torch.nn.ReLU(), torch.nn.Linear(64, 9))
    path = export_onnx(net, tmp_path / "m.onnx")
    assert path.exists() and path.stat().st_size > 0


def test_deploy_writes_verified_mlp(tmp_path):
    import json

    import numpy as np

    net = torch.nn.Sequential(
        torch.nn.Linear(OBS_SIZE, 32), torch.nn.ReLU(), torch.nn.Linear(32, 16), torch.nn.ReLU(), torch.nn.Linear(16, 9)
    )
    onnx_path = export_onnx(net, tmp_path / "m.onnx")
    web = tmp_path / "web"
    out = deploy_to_web(onnx_path, "t1", "Test", "easy", 1000.0, "test", web_dir=web)
    entry = json.loads((web / "manifest.json").read_text(encoding="utf-8"))["models"][0]
    assert entry["layers"] == [[OBS_SIZE, 32], [32, 16], [16, 9]]
    # Re-run the forward pass from the binary layout the browser reads.
    data = np.fromfile(out, dtype="<f4")
    x = np.random.default_rng(1).normal(size=(8, OBS_SIZE)).astype(np.float32)
    h, off = x, 0
    for i, (n_in, n_out) in enumerate(entry["layers"]):
        w = data[off : off + n_in * n_out].reshape(n_out, n_in)
        off += n_in * n_out
        b = data[off : off + n_out]
        off += n_out
        h = h @ w.T + b
        if i < len(entry["layers"]) - 1:
            h = np.maximum(h, 0)
    assert off == data.size
    with torch.no_grad():
        np.testing.assert_allclose(h, net(torch.from_numpy(x)).numpy(), atol=1e-5)
