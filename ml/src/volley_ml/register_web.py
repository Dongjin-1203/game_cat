"""Register the web app's current AI weights as volley-agent versions, without a training run.

    uv run volley-register-web            # into the offline store ml/mlflow.db (never the server)
    uv run volley-register-web --check    # only re-export the aliases and compare with the web files

Why: the MLflow records that produced the deployed weights (the #29 runs and the #45
score-blind transform) are not kept anywhere, so the registry is rebuilt from the
deployed files themselves. Each distinct .bin becomes one ONNX model logged in a run
of game_cat/dqn-volleyball (run name web-weights, tag algo=dqn) and one version of
volley-agent, with tags that say where it came from:
    training_run_origin=none, transform=score-blind, transform_issue=#45,
    weights_sha256=<sha256 of the .bin bytes>, web_file.<tier>=<file name>,
    knobs.<tier>={"algo", "reaction_delay", "temperature", "elo"} (volley-calibrate's format)
and each manifest tier (easy, normal, hard, champion) becomes an alias of the version
holding its weights, as volley-calibrate --deploy sets them. Tiers sharing weights share
a version. Running it again reuses versions with the same weights_sha256 and refuses to
move an alias that points elsewhere.

After registering, every alias is exported again with volley-export (into a temporary
folder) and the result must equal the web folder: file names, file sha256 and manifest
entries. The shared server gets these versions later through volley-mlflow-sync.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from .export import CHAMPION, WEB_MODELS_DIR, export_onnx, read_manifest, web_file
from .tracking import EXPERIMENT, REGISTERED_MODEL, is_server, setup_mlflow, start_run

ORIGIN_TAGS = {"training_run_origin": "none", "transform": "score-blind", "transform_issue": "#45"}
RUN_NAME = "web-weights"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _net(layers):
    import torch

    mods: list = []
    for i, (w, b) in enumerate(layers):
        lin = torch.nn.Linear(w.shape[1], w.shape[0])
        lin.weight.data = torch.from_numpy(np.array(w, dtype=np.float32))
        lin.bias.data = torch.from_numpy(np.array(b, dtype=np.float32))
        mods.append(lin)
        if i < len(layers) - 1:
            mods.append(torch.nn.ReLU())
    return torch.nn.Sequential(*mods)


def knobs(entry: dict) -> dict:
    return {"algo": entry["algo"], "reaction_delay": entry["reaction_delay"],
            "temperature": entry["temperature"], "elo": entry["elo"]}


def web_groups(web_dir: Path) -> dict[str, list[dict]]:
    """Manifest entries grouped by the sha256 of their .bin file."""
    groups: dict[str, list[dict]] = {}
    for entry in read_manifest(web_dir)["models"]:
        groups.setdefault(_sha256(web_file(entry, web_dir)), []).append(entry)
    return groups


def register(web_dir: Path = WEB_MODELS_DIR, move_aliases: bool = False) -> dict[str, str]:
    """Registers the web weights and sets the tier aliases. Returns {tier: version}."""
    import mlflow
    import onnx

    from .export import read_web_model

    client = mlflow.MlflowClient()
    try:
        current = dict(client.get_registered_model(REGISTERED_MODEL).aliases or {})
    except mlflow.exceptions.MlflowException:
        current = {}
    existing = {v.tags.get("weights_sha256"): str(v.version)
                for v in client.search_model_versions(f"name='{REGISTERED_MODEL}'") if "weights_sha256" in v.tags}
    plan: dict[str, str] = {}
    groups = web_groups(web_dir)
    for sha, entries in groups.items():
        version = existing.get(sha)
        if version is None:
            layers, _ = read_web_model(entries[0]["id"], web_dir)
            with tempfile.TemporaryDirectory() as tmp, start_run(RUN_NAME, tags={"algo": entries[0]["algo"],
                                                                                 **ORIGIN_TAGS}):
                path = export_onnx(_net(layers), Path(tmp) / "model.onnx")
                info = mlflow.onnx.log_model(onnx.load(str(path)), name="onnx",
                                             input_example=np.zeros((1, layers[0][0].shape[1]), dtype=np.float32),
                                             save_as_external_data=False)
            version = str(mlflow.register_model(f"models:/{info.model_id}", REGISTERED_MODEL).version)
        tags = {**ORIGIN_TAGS, "weights_sha256": sha}
        for e in entries:
            tags[f"web_file.{e['difficulty']}"] = Path(e["file"]).name
            tags[f"knobs.{e['difficulty']}"] = json.dumps(knobs(e))
            plan[e["difficulty"]] = version
        for k, v in tags.items():
            client.set_model_version_tag(REGISTERED_MODEL, version, k, v)
    clash = sorted(t for t, v in plan.items() if t in current and str(current[t]) != v)
    if clash and not move_aliases:
        raise ValueError(f"alias(es) {', '.join(clash)} already point at other versions; pass --move-aliases")
    for tier, version in plan.items():
        client.set_registered_model_alias(REGISTERED_MODEL, tier, version)
    return plan


def check(web_dir: Path = WEB_MODELS_DIR) -> list[str]:
    """Exports every tier alias with volley-export into a new folder and compares it with
    `web_dir`. Returns the differences (empty when files, sha256 and entries all match)."""
    import mlflow

    from . import export

    client = mlflow.MlflowClient()
    entries = sorted(read_manifest(web_dir)["models"], key=lambda e: e["difficulty"] != CHAMPION)
    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "web"
        for e in entries:
            tier = e["difficulty"]
            mv = client.get_model_version_by_alias(REGISTERED_MODEL, tier)
            k = json.loads(mv.tags[f"knobs.{tier}"])
            args = [f"models:/{REGISTERED_MODEL}@{tier}", "--id", e["id"], "--name", e["name"],
                    "--tagline", e["tagline"], "--difficulty", tier, "--temperature", str(k["temperature"]),
                    "--reaction-delay", str(k["reaction_delay"]), "--elo", str(k["elo"]), "--web-dir", str(out)]
            export.main(args + (["--first-champion"] if tier == CHAMPION else []))
        made = {x["id"]: x for x in read_manifest(out)["models"]}
        for e in entries:
            got = made.get(e["id"])
            if got != e:
                problems.append(f"{e['id']}: manifest entry differs")
                continue
            a, b = web_file(e, web_dir), web_file(got, out)
            if a.name != b.name or _sha256(a) != _sha256(b):
                problems.append(f"{e['id']}: file differs")
            else:
                print(f"{e['difficulty']}: v{client.get_model_version_by_alias(REGISTERED_MODEL, e['difficulty']).version}"
                      f" -> {b.name} sha256 {_sha256(b)} (same as web)")
    return problems


def main(argv: Sequence[str] | None = None) -> None:
    import os

    from .tracking import prepare_process

    prepare_process()

    parser = argparse.ArgumentParser(description="Register the web app's current weights as volley-agent versions")
    parser.add_argument("--web-dir", type=Path, default=WEB_MODELS_DIR)
    parser.add_argument("--check", action="store_true", help="only re-export the aliases and compare")
    parser.add_argument("--move-aliases", action="store_true", help="move aliases that point at other versions")
    args = parser.parse_args(argv)
    if is_server(os.environ.get("MLFLOW_TRACKING_URI")):
        parser.error("registers into the offline store only: unset MLFLOW_TRACKING_URI "
                     "(the server gets the versions through volley-mlflow-sync)")
    setup_mlflow(EXPERIMENT)
    if not args.check:
        try:
            plan = register(args.web_dir, args.move_aliases)
        except ValueError as e:
            parser.error(str(e))
        print("aliases: " + ", ".join(f"{t}=v{v}" for t, v in plan.items()))
    problems = check(args.web_dir)
    if problems:
        parser.exit(1, "\n".join(problems) + "\n")


if __name__ == "__main__":
    main()
