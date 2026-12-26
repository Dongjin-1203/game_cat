"""K값 구간(ai-plan.md 2-2: Elo 반영 첫 5경기 K=8, 6경기부터 K=4)을 손 계산 값으로 고정한다(#121).

상대 Elo를 그 경기 시작 Elo와 같게 두면 E = 0.5라서 15:5(n = 20) 경기의 ΔR은 K × (15 − 10) = 5K다.
그래서 K=8이면 +40, K=4이면 +20으로 딱 떨어진다.
"""

from __future__ import annotations

import pytest

from game_cat_api.elo import RatedMatch, k_factor, replay_history


@pytest.mark.parametrize(
    ("rated_match_count", "k"),
    [(0, 8.0), (1, 8.0), (4, 8.0), (5, 4.0), (6, 4.0), (100, 4.0)],
)
def test_k_factor_switches_after_five_rated_matches(rated_match_count, k):
    # rated_match_count는 이번 경기 전까지 반영된 경기 수다. 4 → 5번째 경기(K=8), 5 → 6번째 경기(K=4).
    assert k_factor(rated_match_count) == k


def test_history_k_boundary_hand_calculated():
    # 3번째 줄은 AI Elo가 없는 경기라 경기 수에 넣지 않는다. 그래서 K=4는 8번째 줄(6번째 반영 경기)부터다.
    ai_elos = [1000, 1040, None, 1080, 1120, 1160, 1200, 1220]
    matches = [RatedMatch(ai_elo=ai, user_score=15, ai_score=5, forfeit=False) for ai in ai_elos]

    steps, final, rated = replay_history(matches)

    befores = [s.before for s in steps]
    afters = [s.after for s in steps]
    # 반영 경기 1~5: +40(K=8), 6~7: +20(K=4)
    assert befores == [1000, 1040, None, 1080, 1120, 1160, 1200, 1220]
    assert afters == [1040, 1080, None, 1120, 1160, 1200, 1220, 1240]
    assert final == 1240 and rated == 7
