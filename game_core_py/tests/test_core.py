from volley_core import (
    BOT_STRONG,
    BOT_WEAK,
    action_to_input,
    constants as C,
    decode_inputs,
    div,
    encode_inputs,
    hash_state,
    init,
    mirror_input,
    observe,
    OBS_SIZE,
    step,
)


def test_div_truncates_toward_zero():
    assert div(7, 2) == 3
    assert div(-7, 2) == -3
    assert div(7, -2) == -3
    assert div(-1, 5) == 0


def test_copy_is_independent():
    s = init(1)
    while s.phase != C.PHASE_PLAYING:
        step(s, 0, 0)
    c = s.copy()
    step(s, C.IN_RIGHT, C.IN_LEFT)
    assert c.players[0].x != s.players[0].x
    assert hash_state(c) != hash_state(s)


def test_observation_size_and_mirror_input():
    assert len(observe(init(1), 0)) == OBS_SIZE
    assert mirror_input(C.IN_LEFT | C.IN_JUMP, 1) == C.IN_RIGHT | C.IN_JUMP
    assert len({action_to_input(a) for a in range(9)}) == 9


def test_encode_decode_inputs():
    data = [0, 1, 255, 0x4A]
    assert list(decode_inputs(encode_inputs(data))) == data


def test_bot_levels_are_ordered():
    # Strong bot must beat the weak bot from the left side too.
    from volley_core import bot_input, is_terminal, winner

    s = init(7)
    while not is_terminal(s) and s.frame < 30000:
        step(s, bot_input(s, 0, BOT_STRONG), bot_input(s, 1, BOT_WEAK))
    assert winner(s) == 0


def _playing(seed: int = 1):
    s = init(seed)
    while s.phase != C.PHASE_PLAYING:
        step(s, 0, 0)
    return s


def test_hit_and_ground_same_frame_is_not_a_point():
    from volley_core import Ball

    s = _playing()
    s.ball = Ball(s.players[0].x + 4000, 36300, 0, 2155)
    ev = step(s, 0, 0)
    assert ev & C.EV_HIT
    assert not ev & C.EV_SCORE
    assert s.score == [0, 0]
    assert s.ball.vy < 0


def test_ball_falling_on_player_during_cooldown_is_hit():
    from volley_core import Ball

    s = _playing()
    s.players[0].hit_cooldown = 10
    s.ball = Ball(s.players[0].x + 1000, 33000, 0, 900)
    events = 0
    for _ in range(30):
        if s.score[1]:
            break
        events |= step(s, 0, 0)
    assert events & C.EV_HIT
    assert s.score == [0, 0]
