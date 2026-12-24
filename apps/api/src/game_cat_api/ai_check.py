"""AI 입력 대조: 리플레이의 AI(P2) 입력이 배포 모델이 고르는 입력과 매 틱 같은지 확인한다(SEC-33-03).

numpy로 계산하며 30분 경기는 2.5~3.2초가 걸린다(CPU 1개, 메모리 512MiB 컨테이너에서 잰 값). 그동안
CPU를 계속 쓰므로 요청 안에서 기다리되 계산은 별도 프로세스 하나에서 한다(다른 요청이 느려지지 않는다).
서버 프로세스마다 계산 프로세스가 하나다.

- 한도: 차례 기다리기 20초 + 계산 90초. 웹 프록시 한도(120초)보다 서버가 먼저 끝나야 한다.
- 계산이 한도를 넘으면 그 프로세스를 실제로 종료하고 새로 띄운다. 멈추지 않으면 다음 요청까지 막힌다.
- 기다리는 자리는 8개다. 자리가 없거나 차례가 오지 않으면 `CheckBusy`(429)다.
- 모델을 쓸 수 없으면(파일 없음, 해시 불일치, ModelError) `CheckUnavailable`(500)이다.
  조용히 건너뛰면 꾸민 리플레이가 저장되므로 통과시키지 않는다.

가중치는 `Settings.model_weights_dir`에서 읽는다. 기대 SHA-256은 상대를 등록할 때
`ai_models.model`에 넣은 값(`WEIGHTS_SHA256_KEY`)이고, 처음 읽을 때 대조한 뒤 메모리에 둔다.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import multiprocessing
import signal
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from multiprocessing.connection import Connection
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

from volley_core import Model, ModelError, ReplayRejected, load_model, verify_ai_inputs

from game_cat_api.config import get_settings
from game_cat_api.replay_check import ReplayMismatch

# ai_models.model 안의 서버 전용 칸. 공개 응답(OpponentModel)에는 나가지 않는다.
WEIGHTS_SHA256_KEY = "weights_sha256"
# 가중치가 점수를 보지 않는 것을 등록 때 확인했으면 true. 확인하지 못했으면 칸이 없다(training_copy.py).
SCORE_BLIND_KEY = "score_blind"
# 유저는 늘 P1(왼쪽)이라 AI는 P2다.
AI_SIDE = 1

QUEUE_SECONDS = 20.0
COMPUTE_SECONDS = 90.0
MAX_WAITING = 8


@dataclass(frozen=True)
class AiCheckInput:
    game_id: str
    opponent_id: str
    seed: int
    inputs: bytes
    # 경기 행의 배포(ai_models.model)
    model: dict[str, Any]


class CheckUnavailable(Exception):
    """서버 쪽 문제로 대조하지 못했다. 메시지는 서버 로그용이다."""


class CheckBusy(Exception):
    """차례가 오지 않았다. `retry_after`초 뒤에 다시 보내면 된다."""

    def __init__(self, retry_after: int) -> None:
        super().__init__("ai check queue is full")
        self.retry_after = retry_after


class AiChecker(Protocol):
    def check(self, data: AiCheckInput) -> None:
        """같으면 그냥 끝난다. 다르면 ReplayMismatch, 못 하면 CheckUnavailable·CheckBusy."""


def weights_path(weights_dir: Path, url: str) -> Path:
    """웹 주소(`/models/x.bin`)의 파일 이름만 쓴다. 폴더 밖은 가리킬 수 없다."""
    name = PurePosixPath(url).name
    if not name.endswith(".bin") or "\\" in name or ":" in name:
        raise CheckUnavailable("weights file name is not usable")
    return weights_dir / name


# --- 계산 프로세스 안에서 도는 코드 ---------------------------------------------------------


@lru_cache(maxsize=16)
def _load(weights_dir: str, entry_json: str) -> Model:
    """처음 한 번만 읽고 해시를 대조한다. 실패는 캐시하지 않는다(파일을 고치면 바로 된다)."""
    entry = json.loads(entry_json)
    path = weights_path(Path(weights_dir), str(entry.get("url")))
    try:
        weights = path.read_bytes()
    except OSError as exc:
        raise CheckUnavailable(f"weights file cannot be read ({type(exc).__name__})") from None
    if hashlib.sha256(weights).hexdigest() != entry.get(WEIGHTS_SHA256_KEY):
        raise CheckUnavailable("weights sha256 does not match the registered value")
    return load_model(entry, weights)


def _run(weights_dir: str, data: AiCheckInput) -> tuple[str, str]:
    entry = {**data.model, "game_id": data.game_id, "id": data.opponent_id}
    try:
        model = _load(weights_dir, json.dumps(entry, sort_keys=True))
        verify_ai_inputs(data.inputs, seed=data.seed, model=model, ai_side=AI_SIDE)
    except ReplayRejected as exc:
        return "mismatch", exc.detail
    except (CheckUnavailable, ModelError) as exc:
        return "unavailable", str(exc)
    except Exception as exc:
        return "unavailable", f"unexpected {type(exc).__name__}"
    return "ok", ""


def _worker(conn: Connection, weights_dir: str) -> None:
    # Ctrl+C는 서버가 처리한다. 서버가 사라지면 연결이 끊겨 끝난다.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    with contextlib.suppress(EOFError, OSError):
        conn.send("ready")
        while True:
            conn.send(_run(weights_dir, conn.recv()))


# --- 서버 프로세스 ---------------------------------------------------------------------------


class ProcessAiChecker:
    """계산 프로세스 하나를 요청들이 차례로 쓴다. 프로세스는 첫 요청 때 띄운다."""

    def __init__(
        self,
        weights_dir: Path,
        *,
        queue_seconds: float = QUEUE_SECONDS,
        compute_seconds: float = COMPUTE_SECONDS,
        max_waiting: int = MAX_WAITING,
    ) -> None:
        self.weights_dir = weights_dir
        self.queue_seconds = queue_seconds
        self.compute_seconds = compute_seconds
        self.max_waiting = max_waiting
        # 이 잠금을 가진 요청만 프로세스와 연결을 만진다.
        self._turn = threading.Lock()
        self._waiting = 0
        self._waiting_lock = threading.Lock()
        self._process: Any = None
        self._conn: Connection | None = None
        self._ready = False

    def check(self, data: AiCheckInput) -> None:
        self._take_turn()
        try:
            verdict, detail = self._compute(data)
        finally:
            self._turn.release()
        if verdict == "mismatch":
            raise ReplayMismatch(detail)
        if verdict != "ok":
            raise CheckUnavailable(detail)

    def close(self) -> None:
        with self._turn:
            self._stop()

    def _take_turn(self) -> None:
        if self._turn.acquire(blocking=False):
            return
        with self._waiting_lock:
            if self._waiting >= self.max_waiting:
                raise CheckBusy(int(QUEUE_SECONDS))
            self._waiting += 1
        try:
            if not self._turn.acquire(timeout=self.queue_seconds):
                raise CheckBusy(int(QUEUE_SECONDS))
        finally:
            with self._waiting_lock:
                self._waiting -= 1

    def _compute(self, data: AiCheckInput) -> tuple[str, str]:
        deadline = time.monotonic() + self.compute_seconds
        if self._process is None or not self._process.is_alive():
            self._stop()
            self._start()
        conn = self._conn
        assert conn is not None
        try:
            if not self._ready:
                if not conn.poll(max(0.0, deadline - time.monotonic())):
                    return self._restart("check process did not start in time")
                conn.recv()
                self._ready = True
            conn.send(data)
            if not conn.poll(max(0.0, deadline - time.monotonic())):
                return self._restart("compute time limit exceeded")
            return conn.recv()
        except (EOFError, OSError):
            return self._restart("check process ended unexpectedly")

    def _restart(self, reason: str) -> tuple[str, str]:
        self._stop()
        # 다음 요청이 시작 시간을 기다리지 않게 바로 띄운다.
        self._start()
        return "unavailable", reason

    def _start(self) -> None:
        # 스레드가 있는 서버에서 fork는 안전하지 않아 spawn을 쓴다.
        context = multiprocessing.get_context("spawn")
        parent, child = context.Pipe()
        process = context.Process(
            target=_worker, args=(child, str(self.weights_dir)), name="ai-check", daemon=True
        )
        process.start()
        # 자식 쪽 끝을 닫아야 자식이 죽었을 때 바로 안다.
        child.close()
        self._process, self._conn, self._ready = process, parent, False

    def _stop(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._process.join()
            self._process.close()
        if self._conn is not None:
            self._conn.close()
        self._process, self._conn, self._ready = None, None, False


@lru_cache
def get_ai_checker() -> AiChecker:
    return ProcessAiChecker(Path(get_settings().model_weights_dir))
