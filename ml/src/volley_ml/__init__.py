"""Volley Cat agent training (Gymnasium env, Double DQN, evaluation, ONNX export).

Set before any module here imports mlflow (tracking.prepare_process() sets them again in
every entry point): MLflow must not print the tracking server address when a run ends,
and its agent hint is noise in training logs.
"""

from __future__ import annotations

import os

os.environ["MLFLOW_SUPPRESS_PRINTING_URL_TO_STDOUT"] = "true"
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
