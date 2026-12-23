"""유저 Elo(랠리 단위). 정의는 docs/api/ai-plan.md 2절(AI #17 확정)을 따른다.

    E  = 1 / (1 + 10^((R_AI − R_U) / 400))
    ΔR = K × (w − n × E),  n = w + l
    K  = 8 (Elo에 반영된 경기 수가 5 미만일 때), 그 뒤 4

- 한 경기의 랠리는 경기 시작 Elo로 한꺼번에 계산한다(2-3). 그래서 결과는 최종 점수로만 정해진다.
- 포기(스스로 포기, 30분 상한, 24시간 기한)는 AI가 15점이 될 때까지의 남은 랠리를 AI 득점으로 더한다(2-5).
"""

from __future__ import annotations

from dataclasses import dataclass

START_ELO = 1000.0
WIN_POINTS = 15
K_EARLY = 8.0
K_LATE = 4.0
EARLY_MATCHES = 5


def expected(user_elo: float, ai_elo: float) -> float:
    return 1.0 / (1.0 + 10.0 ** ((ai_elo - user_elo) / 400.0))


def k_factor(rated_match_count: int) -> float:
    return K_EARLY if rated_match_count < EARLY_MATCHES else K_LATE


def rally_counts(user_score: int, ai_score: int, *, forfeit: bool) -> tuple[int, int]:
    """Elo 계산용 (딴 랠리, 잃은 랠리). 포기는 AI 남은 점수를 잃은 랠리로 더한다."""
    lost = ai_score + (max(0, WIN_POINTS - ai_score) if forfeit else 0)
    return user_score, lost


def updated_elo(user_elo: float, ai_elo: float, won: int, lost: int, k: float) -> float:
    n = won + lost
    return user_elo + k * (won - n * expected(user_elo, ai_elo))


@dataclass(frozen=True)
class RatedMatch:
    """다시 계산의 입력 한 줄(started_at 순서로 정렬해 넘긴다)."""

    ai_elo: float | None
    user_score: int
    ai_score: int
    forfeit: bool


@dataclass(frozen=True)
class EloStep:
    before: float | None
    after: float | None


def replay_history(matches: list[RatedMatch]) -> tuple[list[EloStep], float, int]:
    """1000부터 순서대로 다시 계산한다. (경기별 전후, 마지막 Elo, Elo 반영 경기 수).

    AI Elo가 없는 경기는 Elo에 반영하지 않고 경기 수에도 넣지 않는다(back-model.md Q5).
    """
    elo = START_ELO
    rated = 0
    steps: list[EloStep] = []
    for m in matches:
        if m.ai_elo is None:
            steps.append(EloStep(None, None))
            continue
        won, lost = rally_counts(m.user_score, m.ai_score, forfeit=m.forfeit)
        after = updated_elo(elo, m.ai_elo, won, lost, k_factor(rated))
        steps.append(EloStep(elo, after))
        elo = after
        rated += 1
    return steps, elo, rated


def display(value: float) -> int:
    """API의 정수 Elo(반올림, .5는 위로)."""
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)
