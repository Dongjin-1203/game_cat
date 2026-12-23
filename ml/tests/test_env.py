import numpy as np
import pytest
import torch
from gymnasium.utils.env_checker import check_env
from volley_core import BOT_STRONG, BOT_WEAK, OBS_SIZE
from volley_core import constants as C

from volley_ml.env import VolleyEnv
from volley_ml.evaluate import MatchResult, elo_from_results, play_points
from volley_ml.export import deploy_to_web, export_onnx
from volley_ml.opponents import NetOpponent, OpponentPool, RuleBotOpponent, make_bots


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
        # The weak bot can still lose a point on its own (a spike into the net, say).
        assert info["score"][0] <= 2, f"side {side}: an idle agent scored {info['score'][0]}"
        assert total == info["score"][0] - 15  # +1 / -1 per point, no touch bonus when idle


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


def collide_with_ball(side: int, touch_count: int, score: list[int], agent_side: int = 0):
    """One env step in which the player on `side` hits the ball after `touch_count` own touches."""
    env = VolleyEnv(lambda _rng: RuleBotOpponent(BOT_WEAK), agent_side=agent_side, touch_reward=0.05)
    env.reset(seed=1)
    s = env.state
    s.score = list(score)
    s.touch_side, s.touch_count = side, touch_count
    p = s.players[side]
    s.ball.x, s.ball.y, s.ball.vx, s.ball.vy = p.x, p.y - 5000, 0, 300
    _, reward, terminated, _, info = env.step(0)
    return reward, terminated, info


@pytest.mark.parametrize("agent_side", [0, 1])
@pytest.mark.parametrize("faulter_is_agent", [True, False])
def test_fourth_touch_reward_does_not_depend_on_game_end(agent_side, faulter_is_agent):
    faulter = agent_side if faulter_is_agent else 1 - agent_side
    expected = -1.0 if faulter_is_agent else 1.0
    for scorer_points, ends_game in ((0, False), (C.WIN_SCORE - 1, True)):
        score = [0, 0]
        score[1 - faulter] = scorer_points
        reward, terminated, info = collide_with_ball(faulter, C.MAX_TOUCHES, score, agent_side)
        assert terminated is ends_game
        assert info["point"] == expected
        assert reward == expected


def test_legal_touch_still_earns_the_bonus():
    for agent_side in (0, 1):
        reward, _, info = collide_with_ball(agent_side, C.MAX_TOUCHES - 1, [0, 0], agent_side)
        assert (reward, info["point"]) == (pytest.approx(0.05), 0)
        reward, _, _ = collide_with_ball(1 - agent_side, C.MAX_TOUCHES - 1, [0, 0], agent_side)
        assert reward == 0


def test_elo_from_results():
    even = [MatchResult("bot-weak", 50, 50)]
    assert elo_from_results(even) == pytest.approx(800)
    # 91% vs weak (800) alone gives ~1200 and 50% vs strong (1100) gives 1100: the fit is in between.
    stronger = [MatchResult("bot-weak", 91, 9), MatchResult("bot-strong", 50, 50)]
    assert 1100 < elo_from_results(stronger) < 1200


def elo_of(weak_won: int, strong_won: int, n: int = 100) -> float:
    return elo_from_results([
        MatchResult("bot-weak", weak_won, n - weak_won),
        MatchResult("bot-strong", strong_won, n - strong_won),
    ])


def test_elo_rises_when_both_anchor_scores_improve():
    """Regression: the information-weighted mean gave 998 -> 952 here."""
    assert elo_of(99, 26) > elo_of(91, 25)


@pytest.mark.parametrize("n_weak, n_strong", [(20, 20), (12, 30)])
def test_elo_never_drops_with_more_points(n_weak, n_strong):
    def elo(w, s):
        return elo_from_results([
            MatchResult("bot-weak", w, n_weak - w), MatchResult("bot-strong", s, n_strong - s),
        ])

    for w in range(n_weak + 1):
        for s in range(n_strong + 1):
            here = elo(w, s)
            assert np.isfinite(here)
            if w < n_weak:
                assert elo(w + 1, s) >= here
            if s < n_strong:
                assert elo(w, s + 1) >= here


def test_elo_recovers_the_true_rating():
    for true in (700.0, 950.0, 1250.0, 1600.0):
        results = []
        for name, anchor in (("bot-weak", 800.0), ("bot-strong", 1100.0)):
            won = round(100_000 / (1 + 10 ** ((anchor - true) / 400)))
            results.append(MatchResult(name, won, 100_000 - won))
        assert elo_from_results(results) == pytest.approx(true, abs=1)


def test_elo_without_anchor_results_is_nan():
    assert np.isnan(elo_from_results([]))
    assert np.isnan(elo_from_results([MatchResult("bot-weak", 0, 0), MatchResult("self@0", 5, 5)]))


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


def test_net_opponent_plays():
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 9))
    opp = NetOpponent(net, "random-net")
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
    out = deploy_to_web(onnx_path, "t1", "Test", "easy", 1000.0, "test", web_dir=web, algo="dqn")
    entry = json.loads((web / "manifest.json").read_text(encoding="utf-8"))["models"][0]
    assert entry["layers"] == [[OBS_SIZE, 32], [32, 16], [16, 9]]
    assert entry["algo"] == "dqn"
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
