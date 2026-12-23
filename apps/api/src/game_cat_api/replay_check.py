"""리플레이 재시뮬레이션 연결점.

판정은 Python 게임 코어(`volley_core.verify.simulate`)로 한다(back-model.md 4절 검증 2·3·5번).
`CoreSimulator`가 코어의 결과(P1 = 유저)를 API가 쓰는 `SimulationResult`로 옮긴다.
등록되지 않은 게임은 `SimulatorUnavailable`이고 결과 저장이 500 INTERNAL_ERROR로 끝난다(경기는 `started`로 남는다).

AI 입력 대조는 Python MLP 이슈 뒤에 붙인다. 지금은 물리 재시뮬레이션만 한다
(`opponent_model`은 받아 두기만 한다).

API 테스트는 `app.dependency_overrides`로 합성 시뮬레이터를 넣고, 이 어댑터는 `tests/test_replay_check.py`가 실제 코어로 확인한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from volley_core import ReplayRejected
from volley_core.replay import GAME_ID as VOLLEY_GAME_ID
from volley_core.verify import simulate as core_simulate


@dataclass(frozen=True)
class SimulationInput:
    game_id: str
    rules_version: int
    seed: int
    inputs: bytes
    # 상대 배포의 브라우저 실행값(AI 입력 대조용)
    opponent_model: dict[str, Any]


@dataclass(frozen=True)
class SimulationResult:
    user_score: int
    ai_score: int
    # 리플레이 전체 틱 수
    total_ticks: int
    # 마지막 프레임에서 한쪽이 15점으로 끝났는지
    finished: bool
    # 랠리 순서별 득점자(유저 True)
    rally_winners: list[bool] = field(default_factory=list)
    point_frames: list[int] = field(default_factory=list)
    # 일시정지를 뺀 플레이 틱(서브 대기 포함). 지금 규칙에서는 total_ticks와 같다.
    survived_ticks: int = 0


class ReplayMismatch(Exception):
    """재현 실패, 경기 끝 뒤 프레임, AI 입력 불일치 등. 공개 응답은 MISMATCH 하나다."""


class SimulatorUnavailable(Exception):
    """이 게임의 코어가 없다."""


class ReplaySimulator(Protocol):
    def simulate(self, data: SimulationInput) -> SimulationResult: ...


class CoreSimulator:
    """Python 게임 코어로 다시 돌린다. 유저는 늘 P1(왼쪽)이라 코어의 점수[0]이 유저 점수다."""

    def simulate(self, data: SimulationInput) -> SimulationResult:
        # AI 입력 대조는 Python MLP 이슈 뒤에 붙인다(data.opponent_model로 같은 정책을 돌려 비교).
        if data.game_id != VOLLEY_GAME_ID:
            raise SimulatorUnavailable(data.game_id)
        try:
            summary = core_simulate(data.seed, data.inputs)
        except ReplayRejected as exc:
            # 코어의 사유(경기 끝 뒤 입력 등)는 서버 로그용이다. 공개 응답은 MISMATCH 하나다.
            raise ReplayMismatch(exc.reason) from None
        finished_rallies = [r for r in summary.rallies if r.winner is not None]
        return SimulationResult(
            user_score=summary.score[0],
            ai_score=summary.score[1],
            total_ticks=summary.total_ticks,
            finished=summary.completed,
            rally_winners=[r.winner == 0 for r in finished_rallies],
            point_frames=[r.end_tick for r in finished_rallies if r.end_tick is not None],
            # 브라우저의 일시정지는 틱을 만들지 않으므로 버틴 틱은 전체 틱과 같다.
            survived_ticks=summary.total_ticks,
        )


def get_simulator() -> ReplaySimulator:
    return CoreSimulator()
