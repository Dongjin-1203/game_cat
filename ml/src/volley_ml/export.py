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

The champion (the manifest entry with difficulty "champion", docs/design.md 4-2)
is written only through champion_guard(): every write of a champion entry, or
of the id or file of the current one, needs the ChampionPermit it returns. The
guard is fail-closed: a current champion it cannot read and verify blocks the
write; it replaces a champion only for the checked incumbent of a passed
volley-calibrate --champion-match gate, and writes a first champion only when
asked to (--first-champion) and the web app has none.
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
CHAMPION = "champion"  # the difficulty the web app plays as its strongest opponent
CHAMPION_ID = "volley-champion"  # the id volley-calibrate gives it
WEB_FILE_PREFIX = "/models/"  # manifest "file" values are URLs under apps/web/public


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
    champion_permit: ChampionPermit | None = None,
) -> Path:
    """Writes the model's weights for the web app and upserts its manifest entry.

    `algo` (dqn or ppo) says what the scores are (Q-values or logits); the web
    app treats an entry without it as dqn.

    The ONNX file is the source of truth: weights are read from it and the
    extracted MLP must match onnxruntime's output before anything is written.

    Writing a champion entry, or over the id or file of `web_dir`'s current
    champion, needs `champion_permit` from champion_guard(), which is checked
    again here (fail-closed, see the module docstring).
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

    current = read_champion(web_dir) if web_dir.exists() else None
    touches_current = current is not None and (
        model_id == current[1]["id"] or f"{WEB_FILE_PREFIX}{model_id}.bin" == current[1]["file"])
    if difficulty == CHAMPION or model_id == CHAMPION_ID or touches_current:
        if champion_permit is None:
            raise ChampionGuardError(
                f"{model_id} ({difficulty}) would write the champion: only volley-calibrate --deploy may, after "
                "its --champion-match gate (or --first-champion when there is none)")
        champion_guard(champion_permit.web_dir, first=champion_permit.first,
                       incumbent_sha256=champion_permit.incumbent_sha256)
    web_dir.mkdir(parents=True, exist_ok=True)
    target = web_dir / f"{model_id}.bin"
    # Little-endian float32: per layer, weights [out][in] row-major, then bias.
    with target.open("wb") as f:
        for w, b in layers:
            f.write(w.astype("<f4").tobytes(order="C"))
            f.write(b.astype("<f4").tobytes())

    manifest_path = web_dir / "manifest.json"
    manifest = read_manifest(web_dir)
    entry = {
        "id": model_id,
        "name": name,
        "difficulty": difficulty,
        "algo": algo,
        "file": f"{WEB_FILE_PREFIX}{model_id}.bin",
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


def read_manifest(web_dir: Path = WEB_MODELS_DIR) -> dict:
    """manifest.json of `web_dir` ({"models": []} when there is none). Raises
    ValueError when it exists but cannot be read as a list of model entries."""
    path = web_dir / "manifest.json"
    if not path.exists():
        return {"models": []}
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"{path}: cannot read: {e}") from e
    if not isinstance(manifest, dict) or not isinstance(manifest.get("models"), list) or not all(
            isinstance(m, dict) and isinstance(m.get("id"), str) for m in manifest["models"]):
        raise ValueError(f"{path}: not a manifest ({{'models': [{{'id': ...}}, ...]}})")
    return manifest


def web_file(entry: dict, web_dir: Path = WEB_MODELS_DIR) -> Path:
    """The file the web app downloads for `entry`: its "file" URL /models/<name>
    is apps/web/public/models/<name>, i.e. web_dir / <name>."""
    url = entry.get("file")
    name = url[len(WEB_FILE_PREFIX):] if isinstance(url, str) and url.startswith(WEB_FILE_PREFIX) else ""
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise ValueError(f"{entry.get('id')}: file {url!r} is not a {WEB_FILE_PREFIX}<name> URL")
    return web_dir / name


def _read_entry(entry: dict, web_dir: Path) -> list[tuple[np.ndarray, np.ndarray]]:
    path = web_file(entry, web_dir)
    try:
        shapes = [(int(n_in), int(n_out)) for n_in, n_out in entry["layers"]]
        raw = np.fromfile(path, dtype="<f4")
    except (KeyError, TypeError, ValueError, OSError) as e:
        raise ValueError(f"{entry['id']}: cannot read {path}: {e}") from e
    layers, offset = [], 0
    for n_in, n_out in shapes:
        if offset + n_in * n_out + n_out > raw.size:
            raise ValueError(f"{path.name} has {raw.size} floats, fewer than the manifest's layers need")
        w = raw[offset:offset + n_in * n_out].reshape(n_out, n_in)
        offset += n_in * n_out
        b = raw[offset:offset + n_out]
        offset += n_out
        layers.append((w.astype(np.float32), b.astype(np.float32)))
    if offset != raw.size:
        raise ValueError(f"{path.name} has {raw.size} floats, the manifest's layers need {offset}")
    if not layers or layers[0][0].shape[1] != OBS_SIZE or layers[-1][0].shape[0] != NUM_ACTIONS:
        raise ValueError(f"{entry['id']}: layers {shapes} are not an {OBS_SIZE}->{NUM_ACTIONS} network")
    if not all(np.isfinite(w).all() and np.isfinite(b).all() for w, b in layers):
        raise ValueError(f"{path.name}: weights are not all finite")
    return layers


def read_web_model(model_id: str, web_dir: Path = WEB_MODELS_DIR) -> tuple[list[tuple[np.ndarray, np.ndarray]], dict]:
    """The layers and manifest entry of a model the web app lists, read from the
    file its entry names (the inverse of deploy_to_web()'s .bin layout), e.g. the
    deployed champion to play a challenger against."""
    entries = [m for m in read_manifest(web_dir)["models"] if m["id"] == model_id]
    if len(entries) != 1:
        raise ValueError(f"{model_id}: {len(entries)} entries in {web_dir / 'manifest.json'}, expected 1")
    return _read_entry(entries[0], web_dir), entries[0]


def read_champion(web_dir: Path = WEB_MODELS_DIR) -> tuple[list[tuple[np.ndarray, np.ndarray]], dict] | None:
    """(layers, entry) of the champion the web app plays from `web_dir`, None
    only when its manifest is absent or lists no champion. Fail-closed: a
    manifest that cannot be read, more than one champion, or a champion whose
    file cannot be read and checked raises ChampionGuardError."""
    try:
        manifest = read_manifest(web_dir)
        champions = [m for m in manifest["models"] if m.get("difficulty") == CHAMPION or m["id"] == CHAMPION_ID]
        if not champions:
            return None
        if len(champions) > 1:
            raise ValueError(f"{len(champions)} champion entries: {[m['id'] for m in champions]}")
        return _read_entry(champions[0], web_dir), champions[0]
    except ValueError as e:
        raise ChampionGuardError(f"cannot verify the current champion in {web_dir}: {e}") from e


class ChampionGuardError(ValueError):
    """A champion write champion_guard() does not allow."""


@dataclass(frozen=True)
class ChampionPermit:
    """champion_guard()'s leave to write the champion of `web_dir`: a first one
    (`first`), or in place of the incumbent with weights `incumbent_sha256`."""

    web_dir: Path
    first: bool
    incumbent_sha256: str | None


def champion_guard(web_dir: Path, *, first: bool = False, incumbent_sha256: str | None = None) -> ChampionPermit:
    """The one check every champion write passes (fail-closed). `first`: the web
    app must have no champion at all. Otherwise its current champion must be
    readable and be the very model (`incumbent_sha256`, layers_sha256()) the
    replacement gate (Elo and match) was passed against. Raises
    ChampionGuardError for anything else, e.g. a champion that cannot be read."""
    if first == (incumbent_sha256 is not None):
        raise ChampionGuardError("a champion write is either a first champion or replaces a checked incumbent")
    current = read_champion(web_dir)
    if first:
        if current is not None:
            raise ChampionGuardError(f"{web_dir} already has a champion ({current[1]['id']}): a first "
                                     "champion is only for a web app without one")
    elif current is None:
        raise ChampionGuardError(f"{web_dir} has no champion to replace (a first one needs --first-champion)")
    elif layers_sha256(current[0]) != incumbent_sha256:
        raise ChampionGuardError(f"the champion in {web_dir} is not the one the replacement gate was passed against")
    return ChampionPermit(web_dir, first, incumbent_sha256)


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
    parser.add_argument("--first-champion", action="store_true",
                        help="write the champion of a web app that has none (replacing one goes through "
                        "volley-calibrate --deploy --champion-match)")
    args = parser.parse_args(argv)
    if args.first_champion and args.difficulty != CHAMPION:
        parser.error("--first-champion writes a champion: give --difficulty champion")
    try:
        permit = champion_guard(args.web_dir, first=True) if args.first_champion else None
    except ChampionGuardError as e:
        parser.error(str(e))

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

    try:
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
            champion_permit=permit,
        )
    except ChampionGuardError as e:
        parser.error(str(e))
    print(f"deployed {args.model_uri} ({algo}, temperature {temperature:g}) -> {target}")


if __name__ == "__main__":
    main()
