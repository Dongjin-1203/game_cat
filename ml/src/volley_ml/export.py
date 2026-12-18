"""ONNX export of the score network, and local "deploy" of a model to the web app.

- export_onnx(): policies.score_net(model) (DQN Q-values or PPO logits) -> ONNX
  (input "obs" [N,20] float32, output "q" [N,9]), checked against PyTorch with onnxruntime.
- `volley-export`: pulls an ONNX model from MLflow (a run artifact or a registry
  URI such as models:/volley-agent@champion), extracts its MLP weights into
  apps/web/public/models/<id>.bin (verified against onnxruntime) and updates
  manifest.json, which the web app reads to list AI opponents. The browser runs
  the MLP synchronously in TS. In M4 this becomes an automated job writing to GCS.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from volley_core import NUM_ACTIONS, OBS_SIZE
from volley_core import constants as C

from .env import FRAME_SKIP

REPO_ROOT = Path(__file__).resolve().parents[3]
WEB_MODELS_DIR = REPO_ROOT / "apps" / "web" / "public" / "models"


class _QNetWrapper(torch.nn.Module):
    def __init__(self, q_net: torch.nn.Module) -> None:
        super().__init__()
        self.q_net = q_net

    def forward(self, obs: torch.Tensor) -> torch.Tensor:
        return self.q_net(obs)


def export_onnx(net: torch.nn.Module, path: Path) -> Path:
    """Writes the score network as ONNX and verifies it matches PyTorch."""
    import onnxruntime as ort

    path.parent.mkdir(parents=True, exist_ok=True)
    module = _QNetWrapper(net).cpu().eval()
    dummy = torch.zeros(1, OBS_SIZE, dtype=torch.float32)
    torch.onnx.export(
        module,
        (dummy,),
        str(path),
        input_names=["obs"],
        output_names=["q"],
        dynamic_shapes=({0: torch.export.Dim("batch")},),
        dynamo=True,
        external_data=False,
        verbose=False,
    )

    sample = np.random.default_rng(0).uniform(-1, 1, size=(64, OBS_SIZE)).astype(np.float32)
    with torch.no_grad():
        expected = module(torch.from_numpy(sample)).numpy()
    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    actual = session.run(["q"], {"obs": sample})[0]
    if actual.shape != (64, NUM_ACTIONS) or not np.allclose(actual, expected, atol=1e-4):
        raise RuntimeError("ONNX output does not match PyTorch")
    if not (actual.argmax(1) == expected.argmax(1)).all():
        raise RuntimeError("ONNX greedy actions differ from PyTorch")
    return path


def onnx_to_mlp(model) -> list[tuple[np.ndarray, np.ndarray]]:
    """Reads the (W, b) layers of a Gemm/Relu chain exported from the Q-network.

    The browser evaluates this MLP itself: synchronous and exact, without a
    14 MB WASM runtime. Anything other than the expected chain is rejected.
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
            w, b = inits[node.input[1]], inits[node.input[2]]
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
) -> Path:
    """Writes the model's weights for the web app and upserts its manifest entry.

    The ONNX file is the source of truth: weights are read from it and the
    extracted MLP must match onnxruntime's output before anything is written.
    """
    import onnx
    import onnxruntime as ort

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


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish an ONNX model from MLflow to the web app")
    parser.add_argument("model_uri", help="e.g. models:/volley-agent@champion or runs:/<run_id>/onnx")
    parser.add_argument("--id", required=True, help="model id used in the web app, e.g. dqn-v1")
    parser.add_argument("--name", required=True, help="display name, e.g. '훈련생 고양이'")
    parser.add_argument("--difficulty", default="normal", choices=["easy", "normal", "hard", "champion"])
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--reaction-delay", type=int, default=0)
    parser.add_argument("--elo", type=float, help="override the Elo shown in the web app (e.g. a re-evaluation)")
    parser.add_argument("--web-dir", type=Path, default=WEB_MODELS_DIR)
    args = parser.parse_args()

    import mlflow

    from .tracking import setup_mlflow

    setup_mlflow()
    local = Path(mlflow.artifacts.download_artifacts(args.model_uri))
    onnx_file = local if local.is_file() else next(local.rglob("*.onnx"))

    elo = args.elo
    try:
        info = mlflow.models.get_model_info(args.model_uri)
        if elo is None and info.run_id:
            elo = mlflow.get_run(info.run_id).data.metrics.get("best/elo")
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
        args.temperature,
        args.reaction_delay,
    )
    print(f"deployed {args.model_uri} -> {target}")


if __name__ == "__main__":
    main()
