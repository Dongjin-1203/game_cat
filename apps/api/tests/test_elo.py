"""유저 Elo 계산이 ai-plan.md 2-4절 합성 예시와 같은지 확인한다(DB 없음)."""

from __future__ import annotations

import pytest

from game_cat_api.elo import RatedMatch, display, rally_counts, replay_history, updated_elo


# ai-plan.md 2-4 표의 상대 Elo(#45 교체 전 배포 값 918/1076/1261/2201)와 ΔR, 화면 증감을 그대로 옮긴다.
@pytest.mark.parametrize(
    ("start", "ai", "user_score", "ai_score", "k", "forfeit", "delta", "shown"),
    [
        (1000, 918, 15, 12, 8, False, -13.03, -13),  # A: 이겨도 내려간다
        (1000, 918, 15, 6, 8, False, 16.53, 17),  # A2
        (1000, 1076, 9, 15, 8, False, -3.33, -3),  # B
        (1100, 1261, 7, 5, 4, True, 3.05, 3),  # C: 7:5에서 포기 → 7:15로 센다
        (1100, 2201, 2, 15, 4, False, 7.88, 8),  # D
    ],
)
def test_examples_from_ai_plan(start, ai, user_score, ai_score, k, forfeit, delta, shown):
    won, lost = rally_counts(user_score, ai_score, forfeit=forfeit)
    after = updated_elo(start, ai, won, lost, k)
    assert round(after - start, 2) == delta
    assert display(after) - display(start) == shown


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


def test_issue_101_feel_test_sequence_matches_screens():
    """#101: #59 체감 시험 화면 4판(시작 1000, 배포 Elo 936·1093·1255·2119)을 그대로 재현한다.

    첫 판 15:13 승리에서 −12가 나오는 것은 부호 오류가 아니라 랠리 단위 Elo의 성질이다
    (ai-plan.md 2-4 예시 A): 약한 상대(936)에게 기대 득점률은 0.59인데 실제 15/28=0.54만 땄다.
    """
    matches = [
        RatedMatch(ai_elo=936, user_score=15, ai_score=13, forfeit=False),  # 아기 고양이, 승
        RatedMatch(ai_elo=1093, user_score=6, ai_score=15, forfeit=False),  # 훈련생 고양이
        RatedMatch(ai_elo=1255, user_score=2, ai_score=15, forfeit=False),  # 베테랑 고양이
        RatedMatch(ai_elo=2119, user_score=2, ai_score=15, forfeit=False),  # 챔피언 고양이
    ]
    steps, _, _ = replay_history(matches)

    shown = [(display(s.before), display(s.after)) for s in steps]
    assert shown == [(1000, 988), (988, 976), (976, 970), (970, 985)]


@pytest.mark.parametrize(("user_score", "ai_score"), [(15, 13), (6, 15), (15, 0)])
def test_elo_sign_direction(user_score, ai_score):
    """같은 점수면 강한 상대일수록 더 오르고, 같은 Elo 상대에게 이기면 오른다."""
    won, lost = rally_counts(user_score, ai_score, forfeit=False)
    deltas = [updated_elo(1000, ai, won, lost, 8) - 1000 for ai in (800, 936, 1000, 1093, 2119)]
    assert deltas == sorted(deltas)
    if user_score > ai_score:
        assert updated_elo(1000, 1000, won, lost, 8) > 1000
