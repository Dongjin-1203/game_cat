"""Volley Cat physics constants (integers, centi-pixels, 60 fps).

Mirror of packages/game-core-ts/src/constants.ts. Keep both in sync.
"""

RULES_VERSION = 1

SCALE = 100

# Court
COURT_W = 80000  # 800 px
GROUND_Y = 40000  # y grows downward
NET_X = 40000
NET_HALF_W = 500
NET_TOP = 30000

# Players
PLAYER_R = 3200
PLAYER_GROUND_Y = GROUND_Y - PLAYER_R
PLAYER_SPEED = 600
PLAYER_JUMP_VY = -1600
PLAYER_GRAVITY = 80
DIVE_SPEED = 1100
DIVE_MOVE_FRAMES = 16
DIVE_RECOVER_FRAMES = 10
HIT_COOLDOWN = 12
START_X = (10000, 70000)

# Ball
BALL_R = 2000
BALL_GRAVITY = 45
BALL_MAX_V = 2600
BALL_SERVE_Y = 10000
BALL_SERVE_VX_RANGE = 150
NET_BOUNCE_NUM = 3  # top-of-net bounce keeps 3/4 of speed
NET_BOUNCE_DEN = 4

# Hits
HIT_DIST = BALL_R + PLAYER_R
HIT_MAX_VX = 900
HIT_VY = -1400
SPIKE_FWD_VX = 2200
SPIKE_FWD_VY = 400
SPIKE_NEUTRAL_VX = 1800
SPIKE_NEUTRAL_VY = 900
SPIKE_BACK_VX = 1300
SPIKE_BACK_VY = -900

# Match flow
WIN_SCORE = 15
MAX_TOUCHES = 3  # a 4th consecutive touch by the same player is a fault
POINT_PAUSE_FRAMES = 60

# Input bits (absolute screen directions)
IN_LEFT = 1
IN_RIGHT = 2
IN_JUMP = 4
IN_SPIKE = 8

# Phases
PHASE_PLAYING = 0
PHASE_PAUSE = 1
PHASE_OVER = 2

# Player states
PS_GROUND = 0
PS_AIR = 1
PS_DIVE = 2

# Events returned by step()
EV_HIT = 1
EV_SPIKE = 2
EV_SCORE = 4
EV_NET = 8
EV_WALL = 16
EV_JUMP = 32
EV_DIVE = 64
EV_FAULT = 128
