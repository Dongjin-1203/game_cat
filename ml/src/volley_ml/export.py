"""ONNX export of the score network, and local "deploy" of a model to the web app.

- export_onnx(): policies.score_net(model) (DQN Q-values or PPO logits) -> ONNX
  (input "obs" [N,20] float32, output "scores" [N,9]), checked against PyTorch with onnxruntime.
- `volley-export`: pulls an ONNX model from MLflow (a run artifact or a registry
  URI such as models:/volley-agent@champion), extracts its MLP weights into
  apps/web/public/models/<id>.bin (verified against onnxruntime) and updates
  manifest.json, which the web app reads to list AI opponents. The browser runs
  the MLP synchronously in TS. In M4 this becomes an automated job writing to GCS.

The manifest records each model's `algo` (dqn or ppo): the same temperature
means different things for Q-values and logits. volley-export takes it from
--algo or from the training run's MLflow tag `algo`, and refuses to guess.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from volley_core import NUM_ACTIONS, OBS_SIZE
from volley_core import constants as C

from .env import FRAME_SKIP
from .policies import ALGOS, check_algo, check_temperature

REPO_ROOT = Path(__file__).resolve().parents[3]
WEB_MODELS_DIR = REPO_ROOT / "apps" / "web" / "public" / "models"


class _ScoreNetWrapper(torch.nn.Module):
    def __init__(self, net: torch.nn.Module) -> None:
        super().__init__()
        self.net = net

    def forward(self, obs: torch.Tensor) -> torch.Tensor:
        return self.net(obs)


def export_onnx(net: torch.nn.Module, path: Path) -> Path:
    """Writes the score network as ONNX and verifies it matches PyTorch."""
    import onnxruntime as ort

    path.parent.mkdir(parents=True, exist_ok=True)
    module = _ScoreNetWrapper(net).cpu().eval()
    dummy = torch.zeros(1, OBS_SIZE, dtype=torch.float32)
    torch.onnx.export(
        module,
        (dummy,),
        str(path),
        input_names=["obs"],
        output_names=["scores"],
        dynamic_shapes=({0: torch.export.Dim("batch")},),
        dynamo=True,
        external_data=False,
        verbose=False,
    )

    sample = np.random.default_rng(0).uniform(-1, 1, size=(64, OBS_SIZE)).astype(np.float32)
    with torch.no_grad():
        expected = module(torch.from_numpy(sample)).numpy()
    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    actual = session.run(["scores"], {"obs": sample})[0]
    if actual.shape != (64, NUM_ACTIONS) or not np.allclose(actual, expected, atol=1e-4):
        raise RuntimeError("ONNX output does not match PyTorch")
    if not (actual.argmax(1) == expected.argmax(1)).all():
        raise RuntimeError("ONNX greedy actions differ from PyTorch")
    return path


def onnx_to_mlp(model) -> list[tuple[np.ndarray, np.ndarray]]:
    """Reads the (W, b) layers of a Gemm/Relu chain exported from the score network.

    The browser evaluates this MLP itself: synchronous and exact, without a
    14 MB WASM runtime. Anything other than the expected chain is rejected.
    A Gemm without a bias input (the exporter drops an all-zero bias, as in an
    untrained SB3 PPO) gets a zero bias.
    """
    from onnx import helper, numpy_helper

    inits = {i.name: numpy_helper.to_array(i) for i in model.graph.initializer}
    layers: list[tuple[np.ndarray, np.ndarray]] = []
    nodes = list(model.graph.node)
    for i, node in enumerate(nodes):
        if node.op_type == "Gemm":
            attrs = {a.name: helper.get_attribute_value(a) for a in node.attribute}
            if attrs.get("transA", 0) != 0 or attrs.get("transB", 0) != 1 or attrs.get("alpha", 1.0) != 1.0 or attrs.get("beta", 1.0) != 1.0:
                raise ValueError(f"unsupported Gemm attributes: {attrs}")
            w = inits[node.input[1]]
            has_bias = len(node.input) > 2 and node.input[2]
            b = inits[node.input[2]] if has_bias else np.zeros(w.shape[0], dtype=np.float32)
            layers.append((w.astype(np.float32), b.astype(np.float32)))
            is_last = i == len(nodes) - 1
            if not is_last and nodes[i + 1].op_type != "Relu":
                raise ValueError("expected Relu after each hidden Gemm")
        elif node.op_type != "Relu":
            raise ValueError(f"unsupported op {node.op_type}: the web MLP expects Gemm/Relu only")
    return layers


def mlp_forward(layers: list[tuple[np.ndarray, np.ndarray]], x: np.ndarray) -> np.ndarray:
    for i, (w, b) in enumerate(layers):
        x = x @ w.T + b
        if i < len(layers) - 1:
            x = np.maximum(x, 0)
    return x


def deploy_to_web(
    onnx_path: Path,
    model_id: str,
    name: str,
    difficulty: str,
    elo: float | None,
    source: str,
    web_dir: Path = WEB_MODELS_DIR,
    temperature: float = 0.0,
    reaction_delay: int = 0,
    *,
    algo: str,
) -> Path:
    """Writes the model's weights for the web app and upserts its manifest entry.

    `algo` (dqn or ppo) says what the scores are (Q-values or logits); the web
    app treats an entry without it as dqn.

    The ONNX file is the source of truth: weights are read from it and the
    extracted MLP must match onnxruntime's output before anything is written.
    """
    import onnx
    import onnxruntime as ort

    check_algo(algo)
    temperature = check_temperature(temperature)  # also keeps Infinity/NaN out of the JSON
    if reaction_delay < 0:
        raise ValueError(f"reaction_delay must be >= 0, got {reaction_delay}")
    # MLflow may store weights as external data next to the .onnx file.
    model = onnx.load(str(onnx_path), load_external_data=True)
    onnx.checker.check_model(model)
    layers = onnx_to_mlp(model)
    if layers[0][0].shape[1] != OBS_SIZE or layers[-1][0].shape[0] != NUM_ACTIONS:
        raise ValueError(f"model shape {layers[0][0].shape[1]}->{layers[-1][0].shape[0]} != {OBS_SIZE}->{NUM_ACTIONS}")

    session = ort.InferenceSession(model.SerializeToString(), providers=["CPUExecutionProvider"])
    x = np.random.default_rng(0).uniform(-1.5, 1.5, size=(512, OBS_SIZE)).astype(np.float32)
    expected = session.run(None, {session.get_inputs()[0].name: x})[0]
    got = mlp_forward(layers, x)
    if not np.allclose(expected, got, atol=1e-4) or not (expected.argmax(1) == got.argmax(1)).all():
        raise ValueError("extracted MLP does not match onnxruntime")

    web_dir.mkdir(parents=True, exist_ok=True)
    target = web_dir / f"{model_id}.bin"
    # Little-endian float32: per layer, weights [out][in] row-major, then bias.
    with target.open("wb") as f:
        for w, b in layers:
            f.write(w.astype("<f4").tobytes(order="C"))
            f.write(b.astype("<f4").tobytes())

    manifest_path = web_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {"models": []}
    entry = {
        "id": model_id,
        "name": name,
        "difficulty": difficulty,
        "algo": algo,
        "file": f"/models/{model_id}.bin",
        # [in, out] per layer; ReLU between layers, none after the last
        "layers": [[int(w.shape[1]), int(w.shape[0])] for w, _ in layers],
        "elo": None if elo is None else round(elo),
        "rulesVersion": C.RULES_VERSION,
        "obsSize": OBS_SIZE,
        "numActions": NUM_ACTIONS,
        "frameSkip": FRAME_SKIP,
        # Difficulty knobs applied in the browser (docs/design.md 4-2)
        "temperature": temperature,
        "reactionDelay": reaction_delay,
        "source": source,
    }
    manifest["models"] = [m for m in manifest["models"] if m["id"] != model_id] + [entry]
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def read_web_model(model_id: str, web_dir: Path = WEB_MODELS_DIR) -> tuple[list[tuple[np.ndarray, np.ndarray]], dict]:
    """The layers and manifest entry of a model deploy_to_web() wrote (the inverse
    of its .bin layout), e.g. the deployed champion to play a challenger against."""
    manifest = json.loads((web_dir / "manifest.json").read_text(encoding="utf-8"))
    entries = [m for m in manifest["models"] if m["id"] == model_id]
    if not entries:
        raise ValueError(f"{model_id}: not in {web_dir / 'manifest.json'}")
    entry = entries[0]
    raw = np.fromfile(web_dir / f"{model_id}.bin", dtype="<f4")
    layers, offset = [], 0
    for n_in, n_out in entry["layers"]:
        w = raw[offset:offset + n_in * n_out].reshape(n_out, n_in)
        offset += n_in * n_out
        b = raw[offset:offset + n_out]
        offset += n_out
        layers.append((w.astype(np.float32), b.astype(np.float32)))
    if offset != raw.size:
        raise ValueError(f"{model_id}.bin has {raw.size} floats, the manifest's layers need {offset}")
    return layers, entry


def layers_sha256(layers: list[tuple[np.ndarray, np.ndarray]]) -> str:
    """Fingerprint of a model's weights in the web .bin layout (the sha256 of the
    .bin file deploy_to_web() writes), to tell which model a match was played by."""
    import hashlib

    h = hashlib.sha256()
    for w, b in layers:
        h.update(np.asarray(w, dtype="<f4").tobytes(order="C"))
        h.update(np.asarray(b, dtype="<f4").tobytes())
    return h.hexdigest()


# Values the training run's `algo` tag has had. Runs before PPO tagged Double DQN as "double-dqn".
TAG_ALGO = {"dqn": "dqn", "double-dqn": "dqn", "ppo": "ppo"}


def resolve_algo(arg: str | None, tag: str | None) -> str:
    """The algorithm to record: --algo, checked against the run's tag. Fails when
    they disagree, when the tag is unknown, or when neither is there."""
    from_tag = None
    if tag is not None:
        if tag not in TAG_ALGO:
            raise ValueError(f"unknown algo tag {tag!r} on the training run")
        from_tag = TAG_ALGO[tag]
    if arg is not None and from_tag is not None and arg != from_tag:
        raise ValueError(f"algo {arg} (--algo) disagrees with the training run's algo tag {tag!r}")
    algo = arg or from_tag
    if algo is None:
        raise ValueError("no algo: the training run has no algo tag; pass --algo dqn or --algo ppo")
    return algo


@dataclass(frozen=True)
class ModelSource:
    """Where a model to publish comes from: its training run (None for a local
    file) and the algorithm to record for it."""

    uri: str
    run_id: str | None
    algo: str
    # For a models:/ URI naming a registered model: that model and the numeric
    # version an alias or stage pointed to when the source was resolved.
    registry_name: str | None = None
    registry_version: str | None = None

    @property
    def download_uri(self) -> str:
        """The URI to fetch the files from. A registry reference is pinned to the
        version that was checked, so a moved alias or stage cannot swap the file."""
        if self.registry_version is not None:
            return f"models:/{self.registry_name}/{self.registry_version}"
        return self.uri


def _registry_ref(model_uri: str) -> tuple[str | None, str | None, str | None]:
    """(run id, registered model name, numeric version) of a models:/ URI, resolved
    the way MLflow resolves it to download it: a version number, @alias or stage
    (Production, latest, ...) all end at one model version. A logged-model id has
    a run but no registry version."""
    import mlflow
    from mlflow.store.artifact.utils.models import get_model_name_and_version

    client = mlflow.MlflowClient()
    ref = get_model_name_and_version(client, model_uri)
    if len(ref) == 1:  # models:/<logged model id>
        return client.get_logged_model(ref[0]).source_run_id, None, None
    name, version = ref
    mv = client.get_model_version(name, version)
    return mv.run_id, name, str(int(mv.version))


def _local_path(model_uri: str) -> Path | None:
    if model_uri.startswith("file:"):
        from urllib.parse import unquote, urlparse

        parsed = urlparse(model_uri)
        path = unquote(parsed.path)
        if len(path) > 2 and path[0] == "/" and path[2] == ":":  # file:///C:/...
            path = path[1:]
        return Path(path)
    if "://" in model_uri or model_uri.startswith(("runs:", "models:")):
        return None
    return Path(model_uri)


def resolve_model_source(model_uri: str, algo: str | None) -> ModelSource:
    """The one place a model URI is tied to its training run and algorithm.

    - runs:/<run_id>/... : the run in the URI
    - models:/<name>/<version>, models:/<name>@<alias>, models:/<name>/<stage>,
      models:/<logged model id> : the run of the model version MLflow resolves,
      and for a registered model its numeric version (ModelSource.download_uri)
    - a local path or file: URI : no run, so --algo must say what it is
    Any other scheme is refused. A run's `algo` tag must agree with `algo` when
    both exist (resolve_algo). Anything that cannot be settled raises ValueError,
    before a file is downloaded or written.
    """
    from mlflow.exceptions import MlflowException

    if algo is not None:
        check_algo(algo)
    local = _local_path(model_uri)
    if local is not None:
        if not local.exists():
            raise ValueError(f"{model_uri}: no such file")
        if algo is None:
            raise ValueError(f"{model_uri} is a local file with no training run: pass --algo dqn or --algo ppo")
        return ModelSource(model_uri, None, algo)

    import mlflow

    name = version = None
    try:
        if model_uri.startswith("runs:/"):
            run_id = model_uri[len("runs:/"):].split("/", 1)[0]
        elif model_uri.startswith("models:/"):
            run_id, name, version = _registry_ref(model_uri)
        else:
            raise ValueError(f"{model_uri}: unsupported URI; use runs:/, models:/ or a local path")
        if not run_id:
            raise ValueError(f"{model_uri}: no training run recorded for it")
        tag = mlflow.get_run(run_id).data.tags.get("algo")
    except MlflowException as e:
        raise ValueError(f"{model_uri}: cannot resolve its training run ({e.message})") from None
    return ModelSource(model_uri, run_id, resolve_algo(algo, tag), name, version)


def resolve_temperature(algo: str, temperature: float | None) -> float:
    """DQN keeps the old default (0 = argmax). Whether a deployed PPO acts by
    argmax (T=0) or by its trained distribution (T=1) is not decided yet, so a
    PPO export must name the temperature."""
    if temperature is not None:
        return check_temperature(temperature)
    if algo == "dqn":
        return 0.0
    raise ValueError("--temperature is required for a ppo model (0 = argmax, 1 = the trained distribution)")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Publish an ONNX model from MLflow to the web app")
    parser.add_argument("model_uri", help="e.g. models:/volley-agent@champion or runs:/<run_id>/onnx")
    parser.add_argument("--id", required=True, help="model id used in the web app, e.g. dqn-v1")
    parser.add_argument("--name", required=True, help="display name, e.g. '훈련생 고양이'")
    parser.add_argument("--difficulty", default="normal", choices=["easy", "normal", "hard", "champion"])
    parser.add_argument(
        "--temperature", type=float, help="softmax temperature used in the browser. dqn default: 0; required for ppo"
    )
    parser.add_argument("--reaction-delay", type=int, default=0)
    parser.add_argument("--elo", type=float, help="override the Elo shown in the web app (e.g. a re-evaluation)")
    parser.add_argument(
        "--algo", choices=ALGOS, help="dqn or ppo. Default: the training run's algo tag (it must agree if both are given)"
    )
    parser.add_argument("--web-dir", type=Path, default=WEB_MODELS_DIR)
    args = parser.parse_args(argv)

    import mlflow

    from .tracking import setup_mlflow

    setup_mlflow()
    try:
        source = resolve_model_source(args.model_uri, args.algo)
        algo = source.algo
        temperature = resolve_temperature(algo, args.temperature)
    except ValueError as e:
        parser.error(str(e))
    local = Path(mlflow.artifacts.download_artifacts(source.download_uri))
    onnx_file = local if local.is_file() else next(local.rglob("*.onnx"))

    elo = args.elo
    try:
        run_id = source.run_id
        if elo is None and run_id:
            # runs:/<id>/onnx_t1 is the export of best_t1.zip, so its Elo is best_t1/elo.
            leaf = args.model_uri.rstrip("/").rsplit("/", 1)[-1]
            best = "best" + leaf[len("onnx"):] if leaf.startswith("onnx") else "best"
            elo = mlflow.get_run(run_id).data.metrics.get(f"{best}/elo")
    except Exception:  # noqa: BLE001 - Elo is optional metadata
        pass

    target = deploy_to_web(
        onnx_file,
        args.id,
        args.name,
        args.difficulty,
        elo,
        args.model_uri,
        args.web_dir,
        temperature,
        args.reaction_delay,
        algo=algo,
    )
    print(f"deployed {args.model_uri} ({algo}, temperature {temperature:g}) -> {target}")


if __name__ == "__main__":
    main()
