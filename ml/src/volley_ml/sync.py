"""Copy the offline MLflow store (ml/mlflow.db) to the shared MLflow server.

    # MLFLOW_TRACKING_URI=https://... and MLFLOW_CLIENT_SA set (tracking.connect_tracking)
    uv run volley-mlflow-sync
    # Rehearsal against a local store standing in for the server
    uv run volley-mlflow-sync --to sqlite:///C:/tmp/stand-in/mlflow.db

What is copied, each step skipping what an earlier sync already copied:
1. runs (params, metric history, tags, run artifacts such as sb3/*.zip, status). The copy
   carries the tag offline_source_run_id once complete. This is sync_runs(), not
   mlops.tracking.sync_offline(): that one deletes a run it failed to finish, and every
   failed attempt then leaves a soft-deleted run (rows and artifacts) on the server until
   `mlflow gc`. Here a failed copy is closed as FAILED and keeps the tag
   offline_sync_pending=<offline run id>; the next sync resumes that same run (params
   and metric points already there are skipped, artifacts are overwritten), so retries
   never pile up runs.
2. logged models of those runs (MLflow 3 keeps mlflow.onnx.log_model outputs, the
   `onnx*` models, outside the run's artifacts, so step 1 does not move them):
   same name, params, tags and files, under the copied run. Tag offline_source_model_id.
   A model whose upload failed stays PENDING (not deleted) and is resumed the same way.
3. the registered model volley-agent: every version, pointing at the copied model
   (or run artifact), with its tags (knobs.<tier>, checkpoint, source with the run id
   rewritten) and tag offline_source_version; then its aliases (easy, normal, hard,
   champion, ...). Version numbers on the server can differ from the offline ones.
   An alias the server already points at another version is refused unless
   --move-aliases.
Output is counts only: no server address, account or token is printed (main() calls
tracking.prepare_process(): MLflow's "View run ... at <address>" line is suppressed and
stdout is utf-8, so a cp949 pipe cannot break a run half-way).
"""

from __future__ import annotations

import argparse
import tempfile
from collections.abc import Sequence
from pathlib import Path

SOURCE_RUN_TAG = "offline_source_run_id"  # mlops.tracking.SOURCE_RUN_TAG
SOURCE_MODEL_TAG = "offline_source_model_id"
SOURCE_VERSION_TAG = "offline_source_version"
PENDING_RUN_TAG = "offline_sync_pending"  # on a copy until it is complete
PENDING_MODEL_TAG = "offline_sync_pending_model"


def _all_logged_models(client, experiment_id: str) -> list:
    models, token = [], None
    while True:
        page = client.search_logged_models([experiment_id], page_token=token)
        models.extend(page)
        token = page.token
        if not token:
            return models


def _copy_run(src, dst, run, dst_run_id: str) -> None:
    """Copies one run into dst_run_id, skipping params and metric points already there."""
    from mlflow.entities import Metric, Param, RunStatus, RunTag

    from .mlops.tracking import MAX_METRICS_PER_BATCH, MAX_PARAMS_TAGS_PER_BATCH, SKIP_TAGS, _chunks

    info = run.info
    have = dst.get_run(dst_run_id).data
    tags = [RunTag(k, v) for k, v in run.data.tags.items() if k not in SKIP_TAGS]
    for chunk in _chunks(tags, MAX_PARAMS_TAGS_PER_BATCH):
        dst.log_batch(dst_run_id, tags=chunk)
    params = [Param(k, v) for k, v in run.data.params.items() if k not in have.params]
    for chunk in _chunks(params, MAX_PARAMS_TAGS_PER_BATCH):
        dst.log_batch(dst_run_id, params=chunk)
    metrics: list[Metric] = []
    for key in run.data.metrics:
        seen = {(m.step, m.timestamp, m.value) for m in dst.get_metric_history(dst_run_id, key)} \
            if key in have.metrics else set()
        metrics += [m for m in src.get_metric_history(info.run_id, key) if (m.step, m.timestamp, m.value) not in seen]
    for chunk in _chunks(metrics, MAX_METRICS_PER_BATCH):
        dst.log_batch(dst_run_id, metrics=chunk)
    with tempfile.TemporaryDirectory() as tmp:
        local = Path(src.download_artifacts(info.run_id, "", tmp))
        if any(local.iterdir()):
            dst.log_artifacts(dst_run_id, str(local))  # same paths overwrite on a resume
    if info.status != RunStatus.to_string(RunStatus.RUNNING):
        dst.set_terminated(dst_run_id, status=info.status, end_time=info.end_time)


def _fail_quietly(dst, run_id: str) -> None:
    """Closes a half-copied run as FAILED (MLflow's own output dropped)."""
    import contextlib
    import io

    from mlflow.entities import RunStatus

    with contextlib.redirect_stdout(io.StringIO()):
        dst.set_terminated(run_id, status=RunStatus.to_string(RunStatus.FAILED))


def sync_runs(src, dst, src_exp, dst_uri: str) -> list[str]:
    """Copies the active runs of experiment `src_exp` (resuming half-copied ones).
    Returns the destination run ids completed by this call."""
    from mlflow.entities import RunTag

    from .mlops.tracking import _all_runs, _local_artifact_location

    runs = _all_runs(src, src_exp.experiment_id)
    if not runs:
        return []
    dst_exp = dst.get_experiment_by_name(src_exp.name)
    if dst_exp is None:
        dst_exp_id = dst.create_experiment(src_exp.name,
                                           artifact_location=_local_artifact_location(dst_uri, src_exp.name))
    elif dst_exp.lifecycle_stage != "active":
        raise ValueError(f"the destination experiment is deleted: {src_exp.name}")
    else:
        dst_exp_id = dst_exp.experiment_id
    existing = _all_runs(dst, dst_exp_id)
    done = {r.data.tags[SOURCE_RUN_TAG] for r in existing if SOURCE_RUN_TAG in r.data.tags}
    pending = {r.data.tags[PENDING_RUN_TAG]: r.info.run_id for r in existing
               if PENDING_RUN_TAG in r.data.tags and SOURCE_RUN_TAG not in r.data.tags}
    completed = []
    for run in runs:
        src_id = run.info.run_id
        if src_id in done:
            continue
        dst_id = pending.get(src_id)
        if dst_id is None:
            dst_id = dst.create_run(dst_exp_id, start_time=run.info.start_time, run_name=run.info.run_name,
                                    tags={PENDING_RUN_TAG: src_id}).info.run_id
        try:
            _copy_run(src, dst, run, dst_id)
            dst.log_batch(dst_id, tags=[RunTag(SOURCE_RUN_TAG, src_id)])  # marked complete last
            dst.delete_tag(dst_id, PENDING_RUN_TAG)
        except BaseException:
            _fail_quietly(dst, dst_id)  # kept, not deleted: the next sync resumes it
            raise
        completed.append(dst_id)
    return completed


def run_map(dst, experiment_id: str) -> dict[str, str]:
    """{offline run id: copied run id} of the runs already copied into the experiment."""
    from .mlops.tracking import _all_runs

    return {r.data.tags[SOURCE_RUN_TAG]: r.info.run_id for r in _all_runs(dst, experiment_id)
            if SOURCE_RUN_TAG in r.data.tags}


def sync_logged_models(src, dst, src_exp_id: str, dst_exp_id: str, runs: dict[str, str]) -> tuple[dict, int]:
    """Copies the logged models of copied runs. Returns ({offline model id: copied id}, new count)."""
    import mlflow
    from mlflow.entities import LoggedModelStatus

    dst_models = _all_logged_models(dst, dst_exp_id)
    done = {m.tags[SOURCE_MODEL_TAG]: m.model_id for m in dst_models
            if SOURCE_MODEL_TAG in m.tags and m.status == LoggedModelStatus.READY}
    pending = {m.tags[PENDING_MODEL_TAG]: m.model_id for m in dst_models
               if PENDING_MODEL_TAG in m.tags and SOURCE_MODEL_TAG not in m.tags}
    models, created = dict(done), 0
    for lm in _all_logged_models(src, src_exp_id):
        if lm.model_id in done or lm.status != LoggedModelStatus.READY or lm.source_run_id not in runs:
            continue
        model_id = pending.get(lm.model_id)
        if model_id is None:
            model_id = dst.create_logged_model(
                dst_exp_id, name=lm.name, source_run_id=runs[lm.source_run_id],
                tags={**lm.tags, PENDING_MODEL_TAG: lm.model_id}, params=dict(lm.params),
                model_type=lm.model_type).model_id
        # On failure the model stays PENDING with its pending tag: the next sync resumes it.
        with tempfile.TemporaryDirectory() as tmp:
            local = mlflow.artifacts.download_artifacts(artifact_uri=lm.artifact_location, dst_path=tmp)
            dst.log_model_artifacts(model_id, local)
        dst.finalize_logged_model(model_id, LoggedModelStatus.READY)
        dst.set_logged_model_tags(model_id, {SOURCE_MODEL_TAG: lm.model_id})  # marked complete last
        dst.delete_logged_model_tag(model_id, PENDING_MODEL_TAG)
        models[lm.model_id] = model_id
        created += 1
    return models, created


def _version_source(mv, models: dict[str, str], runs: dict[str, str]) -> tuple[str, str | None]:
    """(source, model id) of the copy of model version `mv` on the destination."""
    model_id = getattr(mv, "model_id", None) or (mv.source[len("models:/"):] if mv.source.startswith("models:/")
                                                 else None)
    if model_id:
        if model_id not in models:
            raise ValueError(f"version {mv.version}: its logged model was not copied (is its run in the offline store?)")
        return f"models:/{models[model_id]}", models[model_id]
    if mv.source.startswith("runs:/"):
        run_id, _, path = mv.source[len("runs:/"):].partition("/")
        if run_id not in runs:
            raise ValueError(f"version {mv.version}: its run was not copied")
        return f"runs:/{runs[run_id]}/{path}", None
    raise ValueError(f"version {mv.version}: unsupported source (neither models:/ nor runs:/)")


def _rewrite_runs(value: str, runs: dict[str, str]) -> str:
    """runs:/<offline id>/... -> runs:/<copied id>/... in a tag value (the `source` tag)."""
    for old, new in runs.items():
        value = value.replace(f"runs:/{old}/", f"runs:/{new}/")
    return value


def sync_registry(src, dst, name: str, models: dict[str, str], runs: dict[str, str],
                  move_aliases: bool = False) -> tuple[dict[str, str], int, int]:
    """Copies the versions and aliases of registered model `name`.
    Returns ({offline version: destination version}, new versions, aliases set)."""
    from mlflow.exceptions import MlflowException

    try:
        src_model = src.get_registered_model(name)
    except MlflowException:
        return {}, 0, 0
    try:
        dst_model = dst.get_registered_model(name)
    except MlflowException:
        dst_model = dst.create_registered_model(name, tags=dict(src_model.tags), description=src_model.description)
    # Version numbers come back as int or str depending on the call: compare them as str.
    done = {v.tags[SOURCE_VERSION_TAG]: str(v.version) for v in dst.search_model_versions(f"name='{name}'")
            if SOURCE_VERSION_TAG in v.tags}
    versions, created = dict(done), 0
    for mv in sorted(src.search_model_versions(f"name='{name}'"), key=lambda v: int(v.version)):
        if str(mv.version) in done:
            continue
        source, model_id = _version_source(mv, models, runs)
        tags = {k: _rewrite_runs(v, runs) for k, v in mv.tags.items()}
        tags[SOURCE_VERSION_TAG] = str(mv.version)
        new = dst.create_model_version(name, source, run_id=runs.get(mv.run_id), tags=tags,
                                       description=mv.description, model_id=model_id)
        versions[str(mv.version)] = str(new.version)
        created += 1

    current = dict(dst_model.aliases or {})
    plan = {alias: versions[str(version)] for alias, version in (src_model.aliases or {}).items()}
    clash = sorted(a for a, v in plan.items() if a in current and str(current[a]) != str(v))
    if clash and not move_aliases:
        raise ValueError(f"{name}: the destination already points alias(es) {', '.join(clash)} at other "
                         "versions; check them, then pass --move-aliases to move them")
    for alias, version in plan.items():
        dst.set_registered_model_alias(name, alias, version)
    return versions, created, len(plan)


def sync(offline_dir: Path, dst_uri: str, experiments: list[str] | None = None, registered_model: str | None = None,
         move_aliases: bool = False) -> dict[str, int]:
    """Copies runs, logged models and the registry from the offline store at `offline_dir`
    to `dst_uri` (already connected). Returns counts of what this call created."""
    import mlflow
    from mlflow.entities import ViewType

    from .mlops.tracking import OFFLINE_DB_NAME
    from .tracking import REGISTERED_MODEL

    registered_model = registered_model or REGISTERED_MODEL
    src_uri = f"sqlite:///{(offline_dir.resolve() / OFFLINE_DB_NAME).as_posix()}"
    if src_uri == dst_uri:
        raise ValueError("the destination is the offline store itself")
    if not (offline_dir.resolve() / OFFLINE_DB_NAME).is_file():
        raise FileNotFoundError(f"no {OFFLINE_DB_NAME} in {offline_dir}")
    mlflow.set_tracking_uri(dst_uri)
    src = mlflow.MlflowClient(tracking_uri=src_uri, registry_uri=src_uri)
    dst = mlflow.MlflowClient(tracking_uri=dst_uri, registry_uri=dst_uri)
    new_runs: list[str] = []
    for exp in src.search_experiments(view_type=ViewType.ACTIVE_ONLY):
        if experiments is None or exp.name in experiments:
            new_runs += sync_runs(src, dst, exp, dst_uri)
    runs: dict[str, str] = {}
    models: dict[str, str] = {}
    new_models = 0
    for exp in src.search_experiments(view_type=ViewType.ACTIVE_ONLY):
        if experiments is not None and exp.name not in experiments:
            continue
        dst_exp = dst.get_experiment_by_name(exp.name)
        if dst_exp is None:  # no runs, so sync_runs made nothing
            continue
        exp_runs = run_map(dst, dst_exp.experiment_id)
        runs.update(exp_runs)
        exp_models, n = sync_logged_models(src, dst, exp.experiment_id, dst_exp.experiment_id, exp_runs)
        models.update(exp_models)
        new_models += n
    _, new_versions, aliases = sync_registry(src, dst, registered_model, models, runs, move_aliases)
    return {"runs": len(new_runs), "logged_models": new_models, "versions": new_versions, "aliases": aliases}


def main(argv: Sequence[str] | None = None) -> None:
    from .tracking import OFFLINE_DIR, connect_tracking, is_server, prepare_process

    prepare_process()  # before any MLflow call, for --to as well as the server

    parser = argparse.ArgumentParser(description="Copy the offline MLflow store to the shared MLflow server")
    parser.add_argument("--offline", type=Path, default=OFFLINE_DIR,
                        help="folder of the offline store (mlflow.db + artifacts/). Default: ml/")
    parser.add_argument("--to", help="destination tracking URI instead of the server (e.g. a sqlite:/// rehearsal)")
    parser.add_argument("--experiment", action="append", help="copy only this experiment (repeatable)")
    parser.add_argument("--move-aliases", action="store_true",
                        help="move registry aliases the destination already points at other versions")
    args = parser.parse_args(argv)
    if not (args.offline / "mlflow.db").is_file():
        parser.error(f"{args.offline}: no mlflow.db")

    import os

    if args.to:
        dst_uri = args.to
    else:
        if not is_server(os.environ.get("MLFLOW_TRACKING_URI")):
            parser.error("MLFLOW_TRACKING_URI is not an https:// server: set the developer connection "
                         "(MLFLOW_TRACKING_URI, MLFLOW_CLIENT_SA) or pass --to")
        from .mlops.mlflow_auth import TokenError

        try:
            dst_uri = connect_tracking()
        except (ValueError, TokenError) as e:  # messages carry no account, address or token
            parser.error(str(e))
    try:
        counts = sync(args.offline, dst_uri, args.experiment, move_aliases=args.move_aliases)
    except ValueError as e:
        parser.error(str(e))
    print("synced: " + ", ".join(f"{k} {v}" for k, v in counts.items()))


if __name__ == "__main__":
    main()
