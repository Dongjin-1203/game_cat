"""실제 가중치와 계산 프로세스로 AI 입력을 대조한다(DB 없이). 경기는 합성이다."""

from __future__ import annotations

import hashlib
import threading
import time

import pytest

from game_cat_api.ai_check import (
    COMPUTE_SECONDS,
    MAX_WAITING,
    QUEUE_SECONDS,
    WEIGHTS_SHA256_KEY,
    AiCheckInput,
    CheckBusy,
    CheckUnavailable,
    ProcessAiChecker,
    weights_path,
)
from game_cat_api.replay_check import ReplayMismatch
from tests.ai_matches import (
    MODELS_DIR,
    OPPONENT,
    SEED,
    flip_ai_input,
    manifest_entry,
    model_frames,
    weights_file,
)


def registered_model(**overrides) -> dict:
    """등록 뒤 ai_models.model의 모양. game_id와 id는 들어 있지 않다."""
    entry = manifest_entry()
    weights = weights_file().read_bytes()
    model = {k: v for k, v in entry.items() if k not in ("game_id", "id", "file")}
    model.update(url=entry["file"], **{WEIGHTS_SHA256_KEY: hashlib.sha256(weights).hexdigest()})
    return {**model, **overrides}


def job(frames: bytes | None = None, **model) -> AiCheckInput:
    return AiCheckInput(
        game_id="volleyball",
        opponent_id=OPPONENT,
        seed=SEED,
        inputs=model_frames() if frames is None else frames,
        model=registered_model(**model),
    )


# 계산이 거의 없는 요청(첫 10틱)
def short_job() -> AiCheckInput:
    return job(model_frames()[:10])


@pytest.fixture(scope="module")
def checker():
    value = ProcessAiChecker(MODELS_DIR)
    yield value
    value.close()


@pytest.fixture
def own_checker():
    """한도나 프로세스를 바꾸는 테스트용."""
    value = ProcessAiChecker(MODELS_DIR)
    value.check(short_job())
    yield value
    value.close()


def test_limits_end_before_the_web_proxy():
    assert (QUEUE_SECONDS, COMPUTE_SECONDS, MAX_WAITING) == (20, 90, 8)


def test_the_deployed_model_passes(checker):
    checker.check(job())


def test_one_changed_ai_input_is_a_mismatch(checker):
    with pytest.raises(ReplayMismatch):
        checker.check(job(flip_ai_input(model_frames())))


def test_user_input_is_not_compared_with_the_model(checker):
    """AI가 P2라는 것을 고정한다. P1과 P2를 바꾸면 거부된다."""
    swapped = bytes(((b & 0xF) << 4) | (b >> 4) for b in model_frames())
    with pytest.raises(ReplayMismatch):
        checker.check(job(swapped))


@pytest.mark.parametrize(
    "model",
    [
        pytest.param({"url": "/models/no-such-file.bin"}, id="missing-file"),
        pytest.param({WEIGHTS_SHA256_KEY: "0" * 64}, id="wrong-hash"),
        pytest.param({WEIGHTS_SHA256_KEY: None}, id="no-hash"),
        pytest.param({"temperature": 0.05}, id="model-error"),
        pytest.param({"layers": [[20, 9]]}, id="wrong-shape"),
    ],
)
def test_unusable_model_is_unavailable_not_a_pass(checker, model):
    with pytest.raises(CheckUnavailable):
        checker.check(job(**model))
    # 실패한 뒤에도 같은 프로세스가 다음 요청을 받는다
    checker.check(short_job())


def test_weights_changed_on_disk_are_rejected(tmp_path):
    weights = bytearray(weights_file().read_bytes())
    weights[0] ^= 1
    (tmp_path / weights_file().name).write_bytes(weights)
    value = ProcessAiChecker(tmp_path)
    try:
        with pytest.raises(CheckUnavailable, match="sha256"):
            value.check(short_job())
    finally:
        value.close()


@pytest.mark.parametrize("url", ["/models/../../secret.txt", "", "/models/a\\b.bin", "C:x.bin"])
def test_weights_path_refuses_other_files(tmp_path, url):
    with pytest.raises(CheckUnavailable):
        weights_path(tmp_path, url)


def test_weights_path_stays_in_the_folder(tmp_path):
    assert weights_path(tmp_path, "/models/../../x.bin") == tmp_path / "x.bin"


def test_time_limit_kills_the_process_and_the_next_request_runs(own_checker):
    stuck = own_checker._process
    pid = stuck.pid
    own_checker.compute_seconds = 0.01
    # 정상 경기 하나의 계산은 0.01초를 넘는다
    with pytest.raises(CheckUnavailable, match="time limit"):
        own_checker.check(job())
    assert own_checker._process.pid != pid
    with pytest.raises(ValueError):
        stuck.is_alive()  # 종료를 확인하고 닫았다

    own_checker.compute_seconds = 30
    began = time.monotonic()
    own_checker.check(short_job())
    assert time.monotonic() - began < 15


def test_dead_process_is_replaced(own_checker):
    own_checker._process.kill()
    own_checker._process.join()
    own_checker.check(short_job())


def _hold(checker: ProcessAiChecker) -> None:
    assert checker._turn.acquire(timeout=5)


def test_waiting_too_long_is_busy(own_checker):
    own_checker.queue_seconds = 0.05
    _hold(own_checker)
    try:
        with pytest.raises(CheckBusy) as busy:
            own_checker.check(short_job())
    finally:
        own_checker._turn.release()
    assert busy.value.retry_after == 20
    own_checker.check(short_job())


def test_only_eight_requests_wait(own_checker):
    done: list[str] = []

    def request():
        own_checker.check(short_job())
        done.append("ok")

    _hold(own_checker)
    threads = [threading.Thread(target=request) for _ in range(MAX_WAITING)]
    try:
        for thread in threads:
            thread.start()
        until = time.monotonic() + 5
        while own_checker._waiting < MAX_WAITING and time.monotonic() < until:
            time.sleep(0.01)
        assert own_checker._waiting == MAX_WAITING
        began = time.monotonic()
        with pytest.raises(CheckBusy):
            own_checker.check(short_job())
        assert time.monotonic() - began < 1  # 자리가 없으면 기다리지 않는다
    finally:
        own_checker._turn.release()
    for thread in threads:
        thread.join(timeout=20)
    assert done == ["ok"] * MAX_WAITING and own_checker._waiting == 0
