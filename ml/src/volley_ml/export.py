"""ONNX export of the Q-network, and local "deploy" of a model to the web app.

- export_onnx(): SB3 DQN q_net -> ONNX (input "obs" [N,18] float32, output "q" [N,9]),
  checked against PyTorch with onnxruntime.
- `volley-export`: pulls an ONNX model from MLflow (a run artifact or a registry
  URI such as models:/volley-agent@champion), copies it into
  apps/web/public/models/ and updates manifest.json, which the web app reads
  to list AI opponents. In M4 this becomes an automated job writing to GCS.
"""

from __future__ import annotations

import argparse
import json
import shutil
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


def export_onnx(q_net: torch.nn.Module, path: Path) -> Path:
    """Writes the Q-network as ONNX and verifies it matches PyTorch."""
    import onnxruntime as ort

    path.parent.mkdir(parents=True, exist_ok=True)
    module = _QNetWrapper(q_net).cpu().eval()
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
    """Copies the ONNX file into the web app and upserts its manifest entry."""
    web_dir.mkdir(parents=True, exist_ok=True)
    target = web_dir / f"{model_id}.onnx"
    shutil.copyfile(onnx_path, target)

    manifest_path = web_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {"models": []}
    entry = {
        "id": model_id,
        "name": name,
        "difficulty": difficulty,
        "file": f"/models/{model_id}.onnx",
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
    parser = argparse.ArgumentParser(description="Copy an ONNX model from MLflow into the web app")
    parser.add_argument("model_uri", help="e.g. models:/volley-agent@champion or runs:/<run_id>/onnx")
    parser.add_argument("--id", required=True, help="model id used in the web app, e.g. dqn-v1")
    parser.add_argument("--name", required=True, help="display name, e.g. '훈련생 고양이'")
    parser.add_argument("--difficulty", default="normal", choices=["easy", "normal", "hard", "champion"])
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--reaction-delay", type=int, default=0)
    parser.add_argument("--web-dir", type=Path, default=WEB_MODELS_DIR)
    args = parser.parse_args()

    import mlflow

    from .tracking import setup_mlflow

    setup_mlflow()
    local = Path(mlflow.artifacts.download_artifacts(args.model_uri))
    onnx_file = local if local.is_file() else next(local.rglob("*.onnx"))

    elo = None
    try:
        info = mlflow.models.get_model_info(args.model_uri)
        if info.run_id:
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
