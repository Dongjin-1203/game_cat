"""expected() 식과 포기 처리를 손 계산 값으로 고정한다(#146, DB 없음).

기준은 ai-plan.md 2-1(E = 1 / (1 + 10^((R_AI − R_U) / 400)))과 2-5(포기는 AI가 15점이 될 때까지의
남은 랠리를 AI 득점으로 더한다)다. 기대값은 구현을 부르지 않고 손으로 계산했다.

- 실력 차가 400의 배수면 10의 거듭제곱이 정수라서 E가 분수로 딱 떨어진다.
  AI가 400 높음: 1 / (1 + 10) = 1/11, 800 높음: 1 / (1 + 100) = 1/101, 400 낮음: 1 / (1 + 1/10) = 10/11.
- AI가 200 높으면 10^(1/2) = √10 ≈ 3.16227766이라 E = 1 / 4.16227766 ≈ 0.24025307.
- 상대 Elo가 유저 Elo와 같으면 E = 0.5라서 ΔR = K × (w − n/2)다.
"""

from __future__ import annotations

import pytest

from game_cat_api.elo import RatedMatch, expected, rally_counts, replay_history, updated_elo


@pytest.mark.parametrize(
    ("user_elo", "ai_elo", "e"),
    [
        (1000, 1000, 0.5),
        (1000, 1400, 1 / 11),  # 0.090909…
        (1400, 1000, 10 / 11),  # 0.909090…
        (1000, 1800, 1 / 101),  # 0.009900…
        (1000, 1200, 0.24025307),
        (1500, 1700, 0.24025307),  # 차이만 본다
    ],
)
def test_expected_hand_calculated(user_elo, ai_elo, e):
    assert expected(user_elo, ai_elo) == pytest.approx(e, abs=1e-8)


def test_expected_is_higher_against_weaker_ai_and_sums_to_one():
    # 부호를 뒤집으면 강한 상대에게 기대 득점률이 더 높아진다.
    assert expected(1000, 1400) < 0.5 < expected(1400, 1000)
    assert expected(1000, 1400) + expected(1400, 1000) == pytest.approx(1.0)


def test_updated_elo_hand_calculated_with_e_one_eleventh():
    # 1000 vs 1400, 15:10, K=8: ΔR = 8 × (15 − 25/11) = 8 × 140/11 = 1120/11 ≈ 101.8182
    assert updated_elo(1000, 1400, 15, 10, 8) == pytest.approx(1000 + 1120 / 11)


@pytest.mark.parametrize(
    ("user_score", "ai_score", "forfeit", "counted"),
    [
        (7, 5, True, (7, 15)),  # ai-plan 2-5 예시: AI에게 10을 더한다
        (0, 0, True, (0, 15)),  # 24시간 기한 초과: 0:0에서 포기
        (3, 14, True, (3, 15)),  # 남은 1점
        (14, 14, True, (14, 15)),  # 듀스 중 포기도 AI 15점까지만
        (11, 13, True, (11, 15)),  # 30분 상한
        (7, 5, False, (7, 5)),  # 포기가 아니면 그대로
        (15, 12, False, (15, 12)),
        (9, 15, False, (9, 15)),
    ],
)
def test_rally_counts_hand_calculated(user_score, ai_score, forfeit, counted):
    assert rally_counts(user_score, ai_score, forfeit=forfeit) == counted


@pytest.mark.parametrize(
    ("start", "ai", "user_score", "ai_score", "k", "after"),
    [
        # E = 0.5: 7:15로 세면 n = 22, ΔR = 8 × (7 − 11) = −32
        (1000, 1000, 7, 5, 8, 968.0),
        # E = 0.5, 0:15: ΔR = 8 × (0 − 7.5) = −60
        (1000, 1000, 0, 0, 8, 940.0),
        # E = 0.5, 11:15: ΔR = 8 × (11 − 13) = −16
        (1000, 1000, 11, 13, 8, 984.0),
        # E = 1/11, 3:15: n = 18, ΔR = 4 × (3 − 18/11) = 4 × 15/11 = 60/11 ≈ +5.4545(져도 오른다)
        (1000, 1400, 3, 4, 4, 1000 + 60 / 11),
    ],
)
def test_forfeit_elo_hand_calculated(start, ai, user_score, ai_score, k, after):
    won, lost = rally_counts(user_score, ai_score, forfeit=True)
    assert updated_elo(start, ai, won, lost, k) == pytest.approx(after)


def test_history_forfeit_uses_remaining_rallies():
    steps, final, rated = replay_history(
        [RatedMatch(ai_elo=1000.0, user_score=7, ai_score=5, forfeit=True)]
    )
    # 포기 아닌 7:5로 세면 8 × (7 − 6) = +8 → 1008이 된다.
    assert (steps[0].before, steps[0].after) == (1000.0, pytest.approx(968.0))
    assert final == pytest.approx(968.0) and rated == 1


def test_history_counts_forfeits_as_rated_matches():
    # 0:0 포기 5판(상대 Elo = 그때 유저 Elo, E = 0.5): 판마다 −60(K=8).
    # 그래서 6번째 반영 경기는 K=4: 700 vs 700, 15:5 → 4 × (15 − 10) = +20.
    ai_elos = [1000.0, 940.0, 880.0, 820.0, 760.0]
    matches = [RatedMatch(ai_elo=ai, user_score=0, ai_score=0, forfeit=True) for ai in ai_elos]
    matches.append(RatedMatch(ai_elo=700.0, user_score=15, ai_score=5, forfeit=False))

    steps, final, rated = replay_history(matches)

    assert [s.after for s in steps] == pytest.approx([940, 880, 820, 760, 700, 720])
    assert final == pytest.approx(720) and rated == 6


def test_history_does_not_count_forfeit_without_ai_elo():
    # AI Elo가 없는 경기는 포기여도 Elo와 경기 수에 넣지 않는다(ai-plan 2-6 4번).
    # 그래서 뒤의 15:5 다섯 판(E = 0.5)은 모두 K=8: 판마다 8 × (15 − 10) = +40.
    matches = [RatedMatch(ai_elo=None, user_score=3, ai_score=9, forfeit=True)]
    matches += [
        RatedMatch(ai_elo=ai, user_score=15, ai_score=5, forfeit=False)
        for ai in (1000.0, 1040.0, 1080.0, 1120.0, 1160.0)
    ]

    steps, final, rated = replay_history(matches)

    assert (steps[0].before, steps[0].after) == (None, None)
    assert [s.after for s in steps[1:]] == pytest.approx([1040, 1080, 1120, 1160, 1200])
    assert final == pytest.approx(1200) and rated == 5
