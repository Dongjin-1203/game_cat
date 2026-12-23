"""리플레이 재시뮬레이션 연결점.

판정은 Python 게임 코어로 한다(back-model.md 4절 검증 2·3·5번). 코어는 AI #29가 복원하므로,
그 전에는 `UnavailableSimulator`가 들어가 결과 저장이 500 INTERNAL_ERROR로 끝난다(경기는 `started`로 남는다).
테스트는 `app.dependency_overrides`로 합성 시뮬레이터를 넣는다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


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
    """게임 코어가 아직 없다."""


class ReplaySimulator(Protocol):
    def simulate(self, data: SimulationInput) -> SimulationResult: ...


class UnavailableSimulator:
    def simulate(self, data: SimulationInput) -> SimulationResult:
        raise SimulatorUnavailable(data.game_id)


def get_simulator() -> ReplaySimulator:
    return UnavailableSimulator()
