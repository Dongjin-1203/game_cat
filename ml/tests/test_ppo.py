"""PPO training path (docs/ppo-integration-plan.md 3-3): ReLU actor, export to
the web MLP, sampling evaluations that leave training untouched, continued
training, and the algo recorded in the web manifest."""

import argparse
import json
from pathlib import Path

import mlflow
import numpy as np
import onnx
import pytest
import torch
from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback, CallbackList
from stable_baselines3.common.vec_env import DummyVecEnv
from volley_core import BOT_WEAK, OBS_SIZE

from volley_ml import export, train
from volley_ml.dqn import DoubleDQN
from volley_ml.env import VolleyEnv
from volley_ml.export import deploy_to_web, export_onnx, onnx_to_mlp, resolve_algo
from volley_ml.opponents import RuleBotOpponent
from volley_ml.policies import check_relu, score_net
from volley_ml.train import MlflowCallback, build_model, checkpoint_algo


def weak_venv(seed=0):
    bot = RuleBotOpponent(BOT_WEAK)

    def make():
        env = VolleyEnv(lambda _rng: bot, touch_reward=0.05)
        env.reset(seed=seed)
        return env

    return DummyVecEnv([make])


def tiny_ppo(activation=torch.nn.ReLU, seed=0, n_steps=64):
    return PPO(
        "MlpPolicy",
        weak_venv(seed),
        n_steps=n_steps,
        batch_size=32,
        n_epochs=2,
        policy_kwargs={"net_arch": [16, 16], "activation_fn": activation},
        seed=seed,
        device="cpu",
    )


def read_web_mlp(bin_path, layers):
    data = np.fromfile(bin_path, dtype="<f4")
    out, off = [], 0
    for n_in, n_out in layers:
        w = data[off : off + n_in * n_out].reshape(n_out, n_in)
        off += n_in * n_out
        out.append((w, data[off : off + n_out]))
        off += n_out
    assert off == data.size
    return out


def web_forward(layers, x):
    for i, (w, b) in enumerate(layers):
        x = x @ w.T + b
        if i < len(layers) - 1:
            x = np.maximum(x, 0)
    return x


# --- export -----------------------------------------------------------------------


def test_trained_ppo_round_trips_to_the_web_mlp(tmp_path):
    model = tiny_ppo()
    model.learn(128)
    net = score_net(model)
    web = tmp_path / "web"
    out = deploy_to_web(export_onnx(net, tmp_path / "m.onnx"), "ppo-t", "PPO", "normal", None, "test",
                        web_dir=web, algo="ppo")
    entry = json.loads((web / "manifest.json").read_text(encoding="utf-8"))["models"][0]
    assert entry["algo"] == "ppo"
    assert entry["layers"] == [[OBS_SIZE, 16], [16, 16], [16, 9]]
    x = np.random.default_rng(1).uniform(-1.5, 1.5, size=(64, OBS_SIZE)).astype(np.float32)
    with torch.no_grad():
        logits = net(torch.from_numpy(x)).numpy()
        probs = model.policy.get_distribution(torch.from_numpy(x)).distribution.probs.numpy()
    got = web_forward(read_web_mlp(out, entry["layers"]), x)
    np.testing.assert_allclose(got, logits, atol=1e-5)
    # The browser's softmax(scores / 1) is the trained policy itself.
    np.testing.assert_allclose(np.exp(got) / np.exp(got).sum(1, keepdims=True), probs, atol=1e-5)


def test_tanh_policy_is_rejected(tmp_path):
    model = tiny_ppo(activation=torch.nn.Tanh)
    with pytest.raises(ValueError, match="Tanh"):
        check_relu(model)
    onnx_path = export_onnx(score_net(model), tmp_path / "tanh.onnx")
    with pytest.raises(ValueError, match="expected Relu"):
        deploy_to_web(onnx_path, "x", "x", "easy", None, "test", web_dir=tmp_path / "web", algo="ppo")
    assert not (tmp_path / "web").exists()


def test_relu_ppo_and_dqn_pass_the_check():
    check_relu(tiny_ppo())
    check_relu(DoubleDQN("MlpPolicy", weak_venv(), policy_kwargs={"net_arch": [16]}, device="cpu"))


def test_untrained_ppo_with_zero_biases_exports(tmp_path):
    """SB3 initialises PPO biases to 0 and the exporter drops them from the Gemm nodes."""
    model = tiny_ppo()
    net = score_net(model)
    onnx_path = export_onnx(net, tmp_path / "m.onnx")
    gemms = [n for n in onnx.load(str(onnx_path)).graph.node if n.op_type == "Gemm"]
    assert any(len(n.input) < 3 for n in gemms)  # the case this test is about
    layers = onnx_to_mlp(onnx.load(str(onnx_path)))
    assert all(not b.any() for _, b in layers)
    out = deploy_to_web(onnx_path, "zero", "Z", "easy", None, "test", web_dir=tmp_path / "web", algo="ppo")
    x = np.random.default_rng(2).normal(size=(8, OBS_SIZE)).astype(np.float32)
    with torch.no_grad():
        expected = net(torch.from_numpy(x)).numpy()
    shape = [[OBS_SIZE, 16], [16, 16], [16, 9]]
    np.testing.assert_allclose(web_forward(read_web_mlp(out, shape), x), expected, atol=1e-5)


# --- sampling evaluation is separate from training randomness -----------------------


class RolloutRecorder(BaseCallback):
    def __init__(self):
        super().__init__()
        self.actions, self.observations = [], []

    def _on_step(self):
        return True

    def _on_rollout_end(self):
        buf = self.model.rollout_buffer
        self.actions.append(buf.actions.copy())
        self.observations.append(buf.observations.copy())


def train_recording(out_dir, eval_freq):
    model = tiny_ppo(seed=3, n_steps=64)
    recorder = RolloutRecorder()
    cb = MlflowCallback(out_dir, 320, 0.05, 0.5, eval_freq, 2, 0, log_freq=32,
                        eval_temperatures=(0.0, 1.0), select_temperatures=(0.0, 1.0), eval_max_decisions=400)
    with mlflow.start_run() as run:
        # The callback evaluates once more when training ends, after the last rollout.
        model.learn(320, callback=CallbackList([cb, recorder]))
    return recorder, run.info.run_id


def test_sampling_evaluation_leaves_the_next_rollouts_unchanged(mlflow_tmp):
    """Same seed, two runs: one evaluates (argmax and T=1 sampling) in the middle of
    rollouts, the other never does. Every rollout must be identical."""
    a_dir, b_dir = mlflow_tmp / "a", mlflow_tmp / "b"
    a_dir.mkdir()
    b_dir.mkdir()
    evaluated, run_id = train_recording(a_dir, eval_freq=40)  # steps 40, 80, ...: mid-rollout
    plain, _ = train_recording(b_dir, eval_freq=10**9)
    assert len(evaluated.actions) == len(plain.actions) == 5
    for a, b in zip(evaluated.actions, plain.actions):
        np.testing.assert_array_equal(a, b)
    for a, b in zip(evaluated.observations, plain.observations):
        np.testing.assert_array_equal(a, b)

    history = mlflow.MlflowClient().get_metric_history(run_id, "eval_t1/bot_weak/points")
    assert len(history) >= 7  # the sampling evaluation really ran mid-training
    metrics = mlflow.get_run(run_id).data.metrics
    for key in ("train/approx_kl", "train/clip_fraction", "train/entropy_loss", "train/explained_variance",
                "train/value_loss"):
        assert key in metrics, key
    assert "train/exploration_rate" not in metrics


# --- training CLI -----------------------------------------------------------------


def ppo_args(*extra):
    return [
        "--algo", "ppo", "--n-envs", "1", "--steps", "128", "--n-steps", "64", "--batch-size", "32",
        "--n-epochs", "2", "--net", "16", "--eval-freq", "64", "--eval-points", "4", *extra,
    ]  # fmt: skip


def test_ppo_training_keeps_a_best_checkpoint_per_temperature(mlflow_tmp):
    train.main(ppo_args("--run-name", "ppo", "--tag", "comparison=unit"))
    run = mlflow.search_runs(experiment_names=["volley-ppo"], output_format="list")[0]
    tags = run.data.tags
    assert tags["algo"] == "ppo" and "algo_variant" not in tags
    assert (tags["seed"], tags["steps"], tags["opponent"], tags["touch_reward"]) == ("0", "128", "weak", "0.05")
    assert tags["comparison"] == "unit"
    client = mlflow.MlflowClient()
    sb3 = {a.path for a in client.list_artifacts(run.info.run_id, "sb3")}
    metrics = run.data.metrics
    for name in ("best_t0", "best_t1"):
        if tags.get(name) == "none":
            assert f"sb3/{name}.zip" not in sb3
            continue
        assert f"sb3/{name}.zip" in sb3
        onnx_dir = Path(mlflow.artifacts.download_artifacts(f"runs:/{run.info.run_id}/onnx{name[4:]}"))
        assert list(onnx_dir.rglob("*.onnx"))
        assert metrics[f"{name}/valid"] == 1
    assert {"best_t0", "best_t1"} - {k for k, v in tags.items() if v == "none"}, "no valid evaluation at all"
    assert "eval/elo" not in metrics and "best/elo" not in metrics
    assert {"eval_t0/valid", "eval_t1/valid"} <= set(metrics)


def build_args(algo, init_from, **kw):
    base = dict(algo=algo, init_from=None if init_from is None else str(init_from), net="16,16", seed=0,
                lr=2.5e-4, gamma=0.99, batch_size=32, n_envs=1)
    base.update(train.ALGO_DEFAULTS[algo])
    base.update(kw)
    return argparse.Namespace(**base)


def test_ppo_continues_from_its_checkpoint_with_new_rollout_settings(tmp_path):
    model = tiny_ppo()
    model.learn(64)
    path = tmp_path / "ppo.zip"
    model.save(path)
    assert checkpoint_algo(path) == "ppo"
    resumed = build_model(build_args("ppo", path, n_steps=32, clip_range=0.1), weak_venv())
    assert isinstance(resumed, PPO)
    assert resumed.n_steps == 32 and resumed.rollout_buffer.buffer_size == 32
    assert resumed.clip_range(1.0) == pytest.approx(0.1)
    x = torch.from_numpy(np.random.default_rng(0).normal(size=(4, OBS_SIZE)).astype(np.float32))
    with torch.no_grad():
        torch.testing.assert_close(score_net(resumed)(x), score_net(model)(x))
    resumed.learn(64)


def test_continued_training_refuses_another_algorithm_or_tanh(tmp_path):
    dqn = DoubleDQN("MlpPolicy", weak_venv(), policy_kwargs={"net_arch": [16]}, device="cpu")
    dqn.save(tmp_path / "dqn.zip")
    assert checkpoint_algo(tmp_path / "dqn.zip") == "dqn"
    with pytest.raises(ValueError, match="dqn checkpoint"):
        build_model(build_args("ppo", tmp_path / "dqn.zip"), weak_venv())
    tiny_ppo().save(tmp_path / "ppo.zip")
    with pytest.raises(ValueError, match="ppo checkpoint"):
        build_model(build_args("dqn", tmp_path / "ppo.zip"), weak_venv())
    tiny_ppo(activation=torch.nn.Tanh).save(tmp_path / "tanh.zip")
    with pytest.raises(ValueError, match="Tanh"):
        build_model(build_args("ppo", tmp_path / "tanh.zip"), weak_venv())


def test_new_ppo_model_uses_relu():
    args = build_args("ppo", None)
    model = build_model(args, weak_venv())
    check_relu(model)
    assert model.n_steps == train.PPO_DEFAULTS["n_steps"]


# --- algo in the web manifest -------------------------------------------------------


@pytest.mark.parametrize(
    "arg, tag, expected",
    [("ppo", None, "ppo"), (None, "ppo", "ppo"), (None, "dqn", "dqn"), (None, "double-dqn", "dqn"),
     ("dqn", "double-dqn", "dqn"), ("ppo", "ppo", "ppo")],
)
def test_resolve_algo(arg, tag, expected):
    assert resolve_algo(arg, tag) == expected


@pytest.mark.parametrize("arg, tag", [("dqn", "ppo"), ("ppo", "double-dqn"), (None, None), (None, "a2c")])
def test_resolve_algo_refuses(arg, tag):
    with pytest.raises(ValueError):
        resolve_algo(arg, tag)


def log_onnx_run(tmp_path, tags):
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    path = export_onnx(net, tmp_path / f"m{len(tags)}.onnx")
    with mlflow.start_run() as run:
        mlflow.set_tags(tags)
        mlflow.onnx.log_model(onnx.load(str(path)), name="onnx", save_as_external_data=False)
    return f"runs:/{run.info.run_id}/onnx"


def test_export_writes_the_run_algo_and_keeps_other_entries(mlflow_tmp):
    web = mlflow_tmp / "web"
    web.mkdir()
    old = {"id": "volley-easy", "name": "쉬움", "difficulty": "easy", "temperature": 0.1}
    (web / "manifest.json").write_text(json.dumps({"models": [old]}), encoding="utf-8")
    (web / "volley-easy.bin").write_bytes(b"old")
    uri = log_onnx_run(mlflow_tmp, {"algo": "ppo"})
    export.main([uri, "--id", "ppo-test", "--name", "PPO", "--temperature", "1", "--web-dir", str(web)])
    models = json.loads((web / "manifest.json").read_text(encoding="utf-8"))["models"]
    assert models[0] == old and (web / "volley-easy.bin").read_bytes() == b"old"
    assert models[1]["id"] == "ppo-test" and models[1]["algo"] == "ppo"
    assert models[1]["temperature"] == 1.0 and models[1]["source"] == uri


@pytest.mark.parametrize(
    "tags, argv, message",
    [
        ({"algo": "ppo"}, ["--algo", "dqn"], "disagrees"),
        ({}, [], "no algo"),
        # Until the deployed PPO temperature is decided, a PPO export must name it.
        ({"algo": "ppo"}, [], "--temperature is required"),
        ({}, ["--algo", "ppo"], "--temperature is required"),
    ],
)
def test_export_refuses_a_wrong_or_missing_algo(mlflow_tmp, capsys, tags, argv, message):
    web = mlflow_tmp / "web"
    uri = log_onnx_run(mlflow_tmp, tags)
    with pytest.raises(SystemExit):
        export.main([uri, "--id", "x", "--name", "x", "--web-dir", str(web), *argv])
    assert message in capsys.readouterr().err
    assert not web.exists()


def test_export_reads_legacy_double_dqn_tag(mlflow_tmp):
    web = mlflow_tmp / "web"
    uri = log_onnx_run(mlflow_tmp, {"algo": "double-dqn"})
    export.main([uri, "--id", "old-dqn", "--name", "x", "--web-dir", str(web)])
    assert json.loads((web / "manifest.json").read_text(encoding="utf-8"))["models"][0]["algo"] == "dqn"


def test_dqn_export_keeps_the_argmax_default(mlflow_tmp):
    web = mlflow_tmp / "web"
    uri = log_onnx_run(mlflow_tmp, {"algo": "dqn"})
    export.main([uri, "--id", "d", "--name", "x", "--web-dir", str(web)])
    assert json.loads((web / "manifest.json").read_text(encoding="utf-8"))["models"][0]["temperature"] == 0.0


def test_export_checks_the_run_tag_of_a_raw_onnx_artifact(mlflow_tmp, capsys):
    """A plain artifact has no model metadata, but runs:/<id>/... still names its run."""
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    path = export_onnx(net, mlflow_tmp / "raw.onnx")
    with mlflow.start_run() as run:
        mlflow.set_tag("algo", "ppo")
        mlflow.log_artifact(str(path))
    uri = f"runs:/{run.info.run_id}/raw.onnx"
    assert export.run_algo_tag(uri) == "ppo"
    web = mlflow_tmp / "web"
    with pytest.raises(SystemExit):
        export.main([uri, "--id", "x", "--name", "x", "--algo", "dqn", "--web-dir", str(web)])
    assert "disagrees" in capsys.readouterr().err and not web.exists()
    export.main([uri, "--id", "x", "--name", "x", "--temperature", "0", "--web-dir", str(web)])
    assert json.loads((web / "manifest.json").read_text(encoding="utf-8"))["models"][0]["algo"] == "ppo"


@pytest.mark.parametrize("ref", ["version", "alias"])
def test_export_checks_the_run_tag_of_a_registered_model(mlflow_tmp, capsys, ref):
    uri = log_onnx_run(mlflow_tmp, {"algo": "ppo"})
    version = mlflow.register_model(uri, "volley-agent").version
    client = mlflow.MlflowClient()
    client.set_registered_model_alias("volley-agent", "candidate", version)
    model_uri = f"models:/volley-agent/{version}" if ref == "version" else "models:/volley-agent@candidate"
    assert export.run_algo_tag(model_uri) == "ppo"
    with pytest.raises(SystemExit):
        export.main([model_uri, "--id", "x", "--name", "x", "--algo", "dqn", "--web-dir", str(mlflow_tmp / "web")])
    assert "disagrees" in capsys.readouterr().err


@pytest.mark.parametrize("key", ["algo", "seed", "steps", "opponent", "touch_reward", "best", "best_t1", "mlflow.user"])
def test_user_tags_cannot_overwrite_run_conditions(key, capsys):
    with pytest.raises(SystemExit):
        train.main(ppo_args("--tag", f"{key}=x"))
    assert "reserved" in capsys.readouterr().err


def test_run_tags_win_over_user_tags(mlflow_tmp, monkeypatch):
    """Even if a reserved key got past parse_tags, the recorded value is the real one."""
    monkeypatch.setattr(train, "parse_tags", lambda items: {"algo": "dqn", "seed": "999"})
    train.main(ppo_args("--run-name", "forced", "--eval-freq", "1000000"))
    tags = mlflow.search_runs(experiment_names=["volley-ppo"], output_format="list")[0].data.tags
    assert (tags["algo"], tags["seed"]) == ("ppo", "0")


# --- temperature names -------------------------------------------------------------


def test_temperature_labels_are_distinct_and_mlflow_safe():
    from volley_ml.train import temperature_label

    assert [temperature_label(t) for t in (0.0, 1.0, 2.0, 0.5)] == ["0", "1", "2", "0p5"]
    a, b = temperature_label(0.12345671), temperature_label(0.12345672)
    assert a != b and a.replace("p", "").isdigit() and b.replace("p", "").isdigit()
    for bad in (-1.0, float("nan"), float("inf"), 1e-7):
        with pytest.raises(ValueError):
            temperature_label(bad)


@pytest.mark.parametrize("value", ["-1", "nan", "1e-7", "0,0"])
def test_train_rejects_unusable_temperatures(value, capsys):
    with pytest.raises(SystemExit):
        train.main(ppo_args("--eval-temperatures", value, "--select-temperatures", value.split(",")[0]))
    assert "temperature" in capsys.readouterr().err


def test_close_fractional_temperatures_keep_separate_metrics_and_exports(mlflow_tmp):
    temps = "0.12345671,0.12345672"
    train.main(ppo_args("--run-name", "frac", "--eval-temperatures", temps, "--select-temperatures", temps))
    run = mlflow.search_runs(experiment_names=["volley-ppo"], output_format="list")[0]
    names = ["t0p12345671", "t0p12345672"]
    for n in names:
        assert f"eval_{n}/valid" in run.data.metrics
    client = mlflow.MlflowClient()
    sb3 = {a.path for a in client.list_artifacts(run.info.run_id, "sb3")}
    exported = [n for n in names if run.data.tags.get(f"best_{n}") != "none"]
    assert exported, "no valid evaluation at all"
    for n in exported:
        assert f"sb3/best_{n}.zip" in sb3
        assert list(Path(mlflow.artifacts.download_artifacts(f"runs:/{run.info.run_id}/onnx_{n}")).rglob("*.onnx"))


# --- continued training seed -----------------------------------------------------------


def test_continued_training_uses_the_requested_seed(tmp_path):
    """SB3 reseeds a loaded model with the checkpoint's seed; --seed must win."""
    model = tiny_ppo(seed=3)
    model.save(tmp_path / "ppo.zip")

    def rollout(seed):
        resumed = build_model(build_args("ppo", tmp_path / "ppo.zip", seed=seed, n_steps=64), weak_venv(0))
        assert resumed.seed == seed
        resumed.learn(64)
        return resumed.rollout_buffer.actions.copy()

    np.testing.assert_array_equal(rollout(29), rollout(29))
    assert not np.array_equal(rollout(29), rollout(3))


def test_export_checks_a_registered_raw_onnx_artifact(mlflow_tmp, capsys):
    """A registry version whose source is a plain artifact has no model metadata;
    models:/ URIs are resolved through the registry, not the metadata."""
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    path = export_onnx(net, mlflow_tmp / "raw.onnx")
    with mlflow.start_run() as run:
        mlflow.set_tag("algo", "ppo")
        mlflow.log_artifact(str(path), artifact_path="raw")
    # register_model() wants a logged model; the client API takes any source, as older registries did.
    client = mlflow.MlflowClient()
    client.create_registered_model("volley-raw")
    source = f"{run.info.artifact_uri}/raw"
    version = client.create_model_version("volley-raw", source, run_id=run.info.run_id).version
    model_uri = f"models:/volley-raw/{version}"
    assert export.run_algo_tag(model_uri) == "ppo"
    with pytest.raises(SystemExit):
        export.main([model_uri, "--id", "x", "--name", "x", "--algo", "dqn", "--web-dir", str(mlflow_tmp / "web")])
    assert "disagrees" in capsys.readouterr().err
