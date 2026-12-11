// Volley Cat physics constants.
// All values are integers in "centi-pixels" (1 px = 100 units) and frames (60 fps).
// Keep this file identical in meaning to game_core_py/src/volley_core/constants.py.

export const RULES_VERSION = 2;

export const SCALE = 100;

// Court
export const COURT_W = 80000; // 800 px
export const GROUND_Y = 40000; // y grows downward
export const NET_X = 40000;
export const NET_HALF_W = 500;
export const NET_TOP = 30000;

// Players
export const PLAYER_R = 3200;
export const PLAYER_GROUND_Y = GROUND_Y - PLAYER_R;
export const PLAYER_SPEED = 600;
export const PLAYER_JUMP_VY = -1600;
export const PLAYER_GRAVITY = 80;
export const DIVE_SPEED = 1100;
export const DIVE_MOVE_FRAMES = 16;
export const DIVE_RECOVER_FRAMES = 10;
export const HIT_COOLDOWN = 12;
export const START_X: readonly [number, number] = [10000, 70000];

// Ball
export const BALL_R = 2000;
export const BALL_GRAVITY = 45;
export const BALL_MAX_V = 2600;
export const BALL_SERVE_Y = 10000;
export const BALL_SERVE_VX_RANGE = 150;
export const NET_BOUNCE_NUM = 3; // top-of-net bounce keeps 3/4 of speed
export const NET_BOUNCE_DEN = 4;

// Hits
export const HIT_DIST = BALL_R + PLAYER_R;
export const HIT_MAX_VX = 900;
export const HIT_VY = -1400;
export const SPIKE_FWD_VX = 2200;
export const SPIKE_FWD_VY = 400;
export const SPIKE_NEUTRAL_VX = 1800;
export const SPIKE_NEUTRAL_VY = 900;
export const SPIKE_BACK_VX = 1300;
export const SPIKE_BACK_VY = -900;

// Match flow
export const WIN_SCORE = 15;
export const MAX_TOUCHES = 3; // a 4th consecutive touch by the same player is a fault
export const POINT_PAUSE_FRAMES = 60;

// Input bits (absolute screen directions)
export const IN_LEFT = 1;
export const IN_RIGHT = 2;
export const IN_JUMP = 4;
export const IN_SPIKE = 8;

// Phases
export const PHASE_PLAYING = 0;
export const PHASE_PAUSE = 1;
export const PHASE_OVER = 2;

// Player states
export const PS_GROUND = 0;
export const PS_AIR = 1;
export const PS_DIVE = 2;

// Events returned by step()
export const EV_HIT = 1;
export const EV_SPIKE = 2;
export const EV_SCORE = 4;
export const EV_NET = 8;
export const EV_WALL = 16;
export const EV_JUMP = 32;
export const EV_DIVE = 64;
export const EV_FAULT = 128;
