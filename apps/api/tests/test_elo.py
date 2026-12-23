"""유저 Elo 계산이 ai-plan.md 2-4절 합성 예시와 같은지 확인한다(DB 없음)."""

from __future__ import annotations

import pytest

from game_cat_api.elo import RatedMatch, display, rally_counts, replay_history, updated_elo


@pytest.mark.parametrize(
    ("start", "ai", "user_score", "ai_score", "k", "forfeit", "delta"),
    [
        (1000, 919, 15, 12, 8, False, -12.73),  # A: 이겨도 내려간다
        (1000, 919, 15, 6, 8, False, 16.76),  # A2
        (1000, 1085, 9, 15, 8, False, -0.97),  # B
        (1100, 1258, 7, 5, 4, True, 2.74),  # C: 7:5에서 포기 → 7:15로 센다
        (1100, 1746, 2, 15, 4, False, 6.39),  # D
    ],
)
def test_examples_from_ai_plan(start, ai, user_score, ai_score, k, forfeit, delta):
    won, lost = rally_counts(user_score, ai_score, forfeit=forfeit)
    assert round(updated_elo(start, ai, won, lost, k) - start, 2) == delta


def test_deadline_forfeit_counts_fifteen_ai_rallies():
    assert rally_counts(0, 0, forfeit=True) == (0, 15)


def test_history_uses_k8_for_first_five_rated_matches_and_skips_unrated():
    matches = [RatedMatch(ai_elo=1000.0, user_score=15, ai_score=0, forfeit=False)] * 5
    matches.insert(2, RatedMatch(ai_elo=None, user_score=15, ai_score=0, forfeit=False))
    matches.append(RatedMatch(ai_elo=1000.0, user_score=15, ai_score=0, forfeit=False))
    steps, final, rated = replay_history(matches)

    assert rated == 6
    assert steps[2].before is None and steps[2].after is None
    first_gain = steps[0].after - steps[0].before
    last_gain = steps[-1].after - steps[-1].before
    assert first_gain == pytest.approx(8 * (15 - 15 * 0.5))
    # 6번째 Elo 반영 경기부터 K=4
    assert last_gain < first_gain / 2 + 1
    assert final == steps[-1].after


def test_display_rounds_half_up():
    assert display(1195.5) == 1196
    assert display(1195.49) == 1195
