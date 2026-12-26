# 출처: github.com/Dongjin-1203/code-snippet python/mlops/tracking.py @ 318b1d3d632ba5b456144f34c5279ad8d4e96325
#       (PR #6, 머지 전). 원본 그대로이고 `from __future__ import annotations` 한 줄만 더했다.
#       고칠 때는 원본을 먼저 고치고 다시 복사한다.
"""
용도: MLflow 실험을 같은 규칙으로 기록한다.
    - 실험 이름 `<프로젝트>/<과제>-<모델>`, 실행 이름 `YYYYMMDD-<설명>`
    - 표준 태그 git_commit, env(local/kaggle/ci), data_id
    - 서버에 못 닿는 곳(Kaggle 등)에서는 로컬 SQLite에 기록했다가 나중에 옮긴다
    서버 연결(IAP 토큰)은 mlflow_auth.connect()가 맡는다. 이 파일은 그것에
    의존하지 않는다.
의존성: Python>=3.11 (mlflow 3.19 요구), mlflow==3.19.0 (서버와 같은 버전)
설정(환경 변수, 모두 선택):
    MLFLOW_RUN_ENV  env 태그 값. 없으면 Kaggle → kaggle, CI → ci, 그 외 local
    MLFLOW_DATA_ID  data_id 태그 값 (데이터 ID·해시만. 원본 경로·개인정보 금지)
사용 예:
    # 서버에 바로 기록 (로컬·개발자 계정)
    from mlflow_auth import connect
    connect()
    setup("game_cat", "dqn", "volleyball")      # 실험 game_cat/dqn-volleyball
    with start_run("baseline", tags={"seed": "0"}):
        mlflow.log_metric("reward", 1.0)

    # Kaggle: 파일에 기록 → 출력 내려받기 → 내 PC에서 connect() 후 옮기기
    offline_store("/kaggle/working/mlflow_offline")
    setup("my-project", "offline", "baseline")
    ...
    connect(); sync_offline("/path/to/mlflow_offline")
출처: https://mlflow.org/docs/latest/ml/tracking/
"""

from __future__ import annotations

import datetime
import os
import re
import subprocess
import tempfile
from pathlib import Path

import mlflow
from mlflow.entities import Metric, Param, RunStatus, RunTag, ViewType
from mlflow.tracking import MlflowClient

OFFLINE_DB_NAME = "mlflow.db"
OFFLINE_ARTIFACT_DIR = "artifacts"
SOURCE_RUN_TAG = "offline_source_run_id"  # 옮긴 실행에 원래 run_id를 남겨 중복을 막는다
MAX_METRICS_PER_BATCH = 1000  # MLflow log_batch 한도
MAX_PARAMS_TAGS_PER_BATCH = 100
SKIP_TAGS = {"mlflow.runName"}  # run_name 인자로 따로 넘긴다
RUN_NAME_DATE = re.compile(r"^\d{8}-")
TOKEN_ENV = "MLFLOW_TRACKING_TOKEN"  # mlflow_auth.connect()가 채우는 토큰


def experiment_name(project: str, task: str, model: str) -> str:
    """실험 이름 `<프로젝트>/<과제>-<모델>`을 만든다.

    Args:
        project: 프로젝트 이름. 예: "game_cat".
        task: 과제 이름. 예: "dqn".
        model: 모델·대상 이름. 예: "volleyball".

    Returns:
        실험 이름. 예: "game_cat/dqn-volleyball".

    Raises:
        ValueError: 빈 값이거나 "/"가 들어 있을 때.
    """
    for label, value in (("project", project), ("task", task), ("model", model)):
        if not value or not value.strip() or "/" in value:
            raise ValueError(f"{label}는 비어 있지 않고 '/'가 없어야 한다: {value!r}")
    return f"{project}/{task}-{model}"


def _offline_paths(path: str | Path) -> tuple[str, Path]:
    """오프라인 저장소 폴더의 (SQLite URI, 산출물 폴더)."""
    root = Path(path).expanduser().resolve()
    return (
        f"sqlite:///{(root / OFFLINE_DB_NAME).as_posix()}",
        root / OFFLINE_ARTIFACT_DIR,
    )


def _local_artifact_location(tracking_uri: str, name: str) -> str | None:
    """추적 URI가 로컬 SQLite면 그 옆 산출물 폴더 안의 실험 위치, 아니면 None."""
    if not tracking_uri.startswith("sqlite:///"):
        return None
    db = Path(tracking_uri.removeprefix("sqlite:///"))
    return (db.parent / OFFLINE_ARTIFACT_DIR / name.replace("/", "__")).as_uri()


def setup(project: str, task: str, model: str) -> str:
    """규칙대로 이름 지은 실험을 활성화한다 (없으면 만든다).

    지금 추적 URI가 로컬 SQLite(offline_store)면 산출물도 같은 폴더 아래에 두어
    폴더 하나만 옮기면 되게 한다. 서버면 서버 기본 산출물 위치를 쓴다.

    Args:
        project: 프로젝트 이름.
        task: 과제 이름.
        model: 모델·대상 이름.

    Returns:
        실험 ID.
    """
    name = experiment_name(project, task, model)
    location = _local_artifact_location(mlflow.get_tracking_uri(), name)
    if location is not None and mlflow.get_experiment_by_name(name) is None:
        mlflow.create_experiment(name, artifact_location=location)
    return mlflow.set_experiment(name).experiment_id


def _env_without_token() -> dict[str, str]:
    """자식 프로세스용 환경 변수. connect()가 넣은 서버 토큰은 넘기지 않는다."""
    return {k: v for k, v in os.environ.items() if k != TOKEN_ENV}


def _git_commit() -> str:
    """현재 폴더의 git HEAD 커밋. git이 없거나 저장소가 아니면 "unknown"."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
            env=_env_without_token(),
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return out.stdout.strip() or "unknown"


def _detect_env() -> str:
    """실행 환경을 추정한다."""
    if "KAGGLE_KERNEL_RUN_TYPE" in os.environ:
        return "kaggle"
    if os.environ.get("CI"):
        return "ci"
    return "local"


def standard_tags(env: str | None = None, data_id: str | None = None) -> dict[str, str]:
    """모든 실행에 붙이는 표준 태그를 만든다.

    Args:
        env: 실행 환경. 없으면 MLFLOW_RUN_ENV 환경 변수, 그것도 없으면 자동 추정.
        data_id: 데이터 ID·해시. 없으면 MLFLOW_DATA_ID 환경 변수. 둘 다 없으면 생략.

    Returns:
        {"git_commit": ..., "env": ..., "data_id": ...(있을 때만)}.
    """
    tags = {
        "git_commit": _git_commit(),
        "env": env or os.environ.get("MLFLOW_RUN_ENV") or _detect_env(),
    }
    data_id = data_id or os.environ.get("MLFLOW_DATA_ID")
    if data_id:
        tags["data_id"] = data_id
    return tags


def start_run(
    name: str,
    tags: dict[str, str] | None = None,
    date_prefix: bool = True,
    **kwargs: object,
) -> mlflow.ActiveRun:
    """표준 태그를 붙여 실행을 시작한다. `with start_run(...):`으로 쓴다.

    Args:
        name: 실행 설명. 예: "baseline".
        tags: 추가 태그. 표준 태그와 겹치면 이 값이 이긴다.
        date_prefix: True이고 name이 `YYYYMMDD-`로 시작하지 않으면 오늘 날짜를 붙인다.
        **kwargs: mlflow.start_run에 그대로 넘길 인자 (예: nested=True).

    Returns:
        mlflow.ActiveRun.
    """
    if date_prefix and not RUN_NAME_DATE.match(name):
        name = f"{datetime.date.today():%Y%m%d}-{name}"
    merged = {**standard_tags(), **(tags or {})}
    return mlflow.start_run(run_name=name, tags=merged, **kwargs)


def offline_store(path: str | Path) -> str:
    """서버 대신 로컬 폴더(SQLite + 산출물)에 기록하도록 바꾼다.

    MLflow 3.19는 파일(./mlruns) 저장소를 기본으로 막으므로 SQLite를 쓴다.
    이후 setup()으로 만든 실험의 산출물은 `<path>/artifacts/` 아래에 쌓인다.

    Args:
        path: 기록할 폴더. 없으면 만든다.

    Returns:
        설정한 추적 URI (sqlite:///...).
    """
    uri, artifact_root = _offline_paths(path)
    artifact_root.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(uri)
    return uri


def _all_runs(client: MlflowClient, experiment_id: str) -> list:
    """실험의 활성 실행을 페이지를 넘기며 모두 모은다."""
    runs, token = [], None
    while True:
        page = client.search_runs(
            [experiment_id], run_view_type=ViewType.ACTIVE_ONLY, page_token=token
        )
        runs.extend(page)
        token = page.token
        if not token:
            return runs


def _chunks(items: list, size: int) -> list[list]:
    """리스트를 size 크기로 자른다."""
    return [items[i : i + size] for i in range(0, len(items), size)]


def _copy_run(src: MlflowClient, dst: MlflowClient, run, dst_exp_id: str) -> str:
    """실행 하나(파라미터·지표 이력·태그·산출물·상태)를 옮기고 새 run_id를 반환한다."""
    info = run.info
    tags = {k: v for k, v in run.data.tags.items() if k not in SKIP_TAGS}
    new_id = dst.create_run(
        dst_exp_id, start_time=info.start_time, tags=tags, run_name=info.run_name
    ).info.run_id
    try:
        params = [Param(k, v) for k, v in run.data.params.items()]
        for chunk in _chunks(params, MAX_PARAMS_TAGS_PER_BATCH):
            dst.log_batch(new_id, params=chunk)
        metrics: list[Metric] = []
        for key in run.data.metrics:
            metrics.extend(src.get_metric_history(info.run_id, key))
        for chunk in _chunks(metrics, MAX_METRICS_PER_BATCH):
            dst.log_batch(new_id, metrics=chunk)
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(src.download_artifacts(info.run_id, "", tmp))
            if any(local.iterdir()):
                dst.log_artifacts(new_id, str(local))
        if info.status != RunStatus.to_string(RunStatus.RUNNING):
            dst.set_terminated(new_id, status=info.status, end_time=info.end_time)
        # 원래 run_id 태그는 마지막에 붙인다. 중간에 실패한 실행은 다음에 다시 옮긴다.
        dst.log_batch(new_id, tags=[RunTag(SOURCE_RUN_TAG, info.run_id)])
    except Exception:
        dst.delete_run(new_id)  # 반쯤 옮긴 실행을 남기지 않는다
        raise
    return new_id


def sync_offline(path: str | Path, experiments: list[str] | None = None) -> list[str]:
    """offline_store 폴더의 실행을 지금 추적 URI(보통 connect() 후의 서버)로 옮긴다.

    옮기는 것: 실험(이름 기준), 실행 이름·시작/종료 시각·상태, 파라미터, 지표 이력
    (step·timestamp 포함), 태그, 산출물. 옮기지 않는 것: 모델 레지스트리, LoggedModel,
    trace, 데이터셋 입력. 이미 옮긴 실행(SOURCE_RUN_TAG로 확인)은 건너뛴다.

    Args:
        path: offline_store에 준 폴더.
        experiments: 옮길 실험 이름 목록. 없으면 실행이 있는 실험 전부.

    Returns:
        이번에 새로 만든 대상 쪽 run_id 목록.

    Raises:
        FileNotFoundError: 폴더에 mlflow.db가 없을 때.
        ValueError: 대상이 원본과 같을 때 (먼저 connect() 등으로 대상을 정한다).
    """
    src_uri, _ = _offline_paths(path)
    if not (Path(path).expanduser().resolve() / OFFLINE_DB_NAME).is_file():
        raise FileNotFoundError(f"{OFFLINE_DB_NAME}가 없다: {path}")
    dst_uri = mlflow.get_tracking_uri()
    if dst_uri == src_uri:
        raise ValueError(
            "대상 추적 URI가 원본과 같다. 먼저 connect()로 서버에 연결한다"
        )

    src = MlflowClient(tracking_uri=src_uri)
    dst = MlflowClient(tracking_uri=dst_uri)
    created: list[str] = []
    for exp in src.search_experiments(view_type=ViewType.ACTIVE_ONLY):
        if experiments is not None and exp.name not in experiments:
            continue
        runs = _all_runs(src, exp.experiment_id)
        if not runs:
            continue
        dst_exp = dst.get_experiment_by_name(exp.name)
        if dst_exp is None:
            location = _local_artifact_location(dst_uri, exp.name)
            dst_exp_id = dst.create_experiment(exp.name, artifact_location=location)
        elif dst_exp.lifecycle_stage != "active":
            raise ValueError(f"대상 실험이 삭제 상태다: {exp.name}")
        else:
            dst_exp_id = dst_exp.experiment_id
        for run in runs:
            done = dst.search_runs(
                [dst_exp_id],
                filter_string=f"tags.{SOURCE_RUN_TAG} = '{run.info.run_id}'",
                run_view_type=ViewType.ALL,
                max_results=1,
            )
            if not done:
                created.append(_copy_run(src, dst, run, dst_exp_id))
    return created


if __name__ == "__main__":
    # 서버 없이 로컬 폴더 두 개로 기록 → 옮기기를 해 본다 (합성 데이터).
    # "server"는 공유 서버 대신 쓰는 임시 SQLite다.
    import math

    work = Path(tempfile.mkdtemp())
    offline_store(work / "offline")
    setup("demo", "synthetic", "tanh")
    with start_run("smoke", tags={"seed": "0"}) as active:
        mlflow.log_params({"lr": 0.001, "gamma": 0.99})
        for step in range(20):
            mlflow.log_metric("reward", math.tanh(step / 5), step=step)
        note = work / "note.txt"
        note.write_text("synthetic artifact\n", encoding="utf-8")
        mlflow.log_artifact(str(note))
    print("offline run:", active.info.run_id, active.info.run_name)

    offline_store(work / "server")
    first = sync_offline(work / "offline")
    second = sync_offline(work / "offline")
    copied = MlflowClient().get_run(first[0])
    print("synced:", len(first), "again:", len(second))
    print("tags:", {k: v for k, v in copied.data.tags.items() if "." not in k})
    print("reward steps:", len(MlflowClient().get_metric_history(first[0], "reward")))
    print("artifacts:", [a.path for a in MlflowClient().list_artifacts(first[0])])
