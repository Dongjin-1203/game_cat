"""Compare trained models the way the web app measures them.

volley-verify: calibrate.verify_elo() for every model at each of its
temperatures (8 seeds x 300 rallies per bot against the rule bots, the
browser controller replayed frame by frame). The Elo the web app shows comes
from the same function, so these numbers are comparable with the manifest.

volley-match: the champion replacement match of docs/design.md 4-2: a
challenger plays N full games (first to 15) against the champion, sides
alternating every game, and must win at least CHAMPION_WIN_RATE of them.
Two deterministic players can rally forever: a game that reaches
MAX_FRAMES_PER_GAME is recorded as capped and left out of the win rate. If
more than MAX_CAPPED_SHARE of the games are capped the match is invalid and
is played again with a shifted seed, at most MAX_EVAL_RETRIES times. Every serve of the match starts
from a varied state (vary_serve, owner decision 2026-12-18): the players and
the ball are moved within START_JITTER of their usual serve positions, drawn
from the match seed. The rules and the players' behaviour stay as they are;
only the states the match samples change. The web game and the training
environment never do this, and --start-jitter 0 turns it off.

A model is NAME=URI with URI one of runs:/..., models:/..., a local .onnx
path, or web:<id> for a model already in the web app (its .bin and manifest
entry, knobs included):

    uv run volley-verify --model dqn-s0=runs:/<id>/onnx_last --model champion=web:volley-champion
    uv run volley-match --challenger runs:/<id>/onnx_last
"""

from __future__ import annotations

import argparse
import contextlib
import math
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
from volley_core import constants as C
from volley_core import init, is_terminal, step, winner

from .calibrate import (
    CHAMPION_GAMES,
    CHAMPION_WIN_RATE,
    MAX_CAPPED_SHARE,
    MAX_FRAMES_PER_GAME,
    Layers,
    WebAgent,
    _load_onnx,
    capped_allowance,
    parse_named,
    verify_elo,
)
from .env import FRAME_SKIP
from .evaluate import MAX_EVAL_RETRIES, RETRY_SEED_STEP
from .export import WEB_MODELS_DIR, champion_identity, layers_sha256, onnx_to_mlp, read_web_model, resolve_model_source
from .policies import ALGOS, check_algo, check_temperature, temperature_label
from .tracking import prepare_process, without_token

# The temperatures a model is measured at when none are given (DQN acts by argmax).
DEFAULT_TEMPERATURES = {"dqn": (0.0,)}
MATCH_SEED = 4_000
EXPERIMENT = "volley-compare"

CAPPED = -1  # outcome of a game stopped by the frame cap

# How far (centi-px) vary_serve moves each player and the served ball from their
# usual serve x: +-60 px. Every value stays a state the real game reaches:
# - players stay on their own half, clear of the wall and the net
#   (START_X +- 6000 = 4000..16000 and 64000..76000, inside the clamp range
#   3600..35900 and 44100..76400 of core._min_x/_max_x);
# - the ball stays above the server's half (4000..16000 / 64000..76000, at
#   least BALL_R from the wall) at the usual serve height, with the serve speed
#   the core already draws (+-BALL_SERVE_VX_RANGE);
# - the server can still reach the serve: the two are at most 120 px apart,
#   18 frames of walking (PLAYER_SPEED 7 px), and the ball takes about 30
#   frames to fall from BALL_SERVE_Y to the server's hit circle.
START_JITTER = 6000


@dataclass
class Model:
    name: str
    uri: str
    algo: str
    layers: Layers = field(repr=False)
    temperatures: tuple[float, ...]
    reaction_delay: int = 0


def load_model_spec(name: str, uri: str, algo: str | None = None, temperatures=None,
                    web_dir: Path = WEB_MODELS_DIR) -> Model:
    """Loads a model from MLflow, a local ONNX file or the web app (web:<id>).
    A web model keeps its manifest knobs unless `temperatures` is given; its
    algo comes from the manifest (dqn when absent) and must agree with `algo`."""
    if temperatures is not None:
        temperatures = tuple(check_temperature(t) for t in temperatures)
        if not temperatures or len(set(temperatures)) != len(temperatures):
            raise ValueError(f"{name}: temperatures must be distinct and not empty")
    if uri.startswith("web:"):
        layers, entry = read_web_model(uri[len("web:"):], web_dir)
        found = check_algo(entry.get("algo", "dqn"))
        if algo is not None and check_algo(algo) != found:
            raise ValueError(f"{name}: algo {algo} disagrees with the manifest's {found}")
        temps = temperatures or (check_temperature(entry["temperature"]),)
        return Model(name, uri, found, layers, temps, int(entry["reaction_delay"]))
    source = resolve_model_source(uri, algo)
    _, onnx_model = _load_onnx(source.download_uri)
    return Model(name, uri, source.algo, onnx_to_mlp(onnx_model), temperatures or DEFAULT_TEMPERATURES[source.algo])


# --- volley-verify ------------------------------------------------------------------


def verify_models(models: list[Model], n_points: int = 300, workers: int | None = None) -> list[dict]:
    rows = []
    for m in models:
        for t in m.temperatures:
            v = verify_elo(m.layers, m.reaction_delay, t, n_points, workers=workers)
            rows.append({"name": m.name, "uri": m.uri, "algo": m.algo, "temperature": t,
                         "reaction_delay": m.reaction_delay, **asdict(v)})
            print(f"{m.name:>16} {m.algo} T={t:g} delay={m.reaction_delay}: "
                  + (f"elo={v.elo:.0f}" if v.valid else "INVALID")
                  + f"  (weak {v.weak_points}/{v.weak_points_requested}, strong {v.strong_points}/"
                    f"{v.strong_points_requested}, {v.excluded_rallies} rallies left out, {v.retries} retries)",
                  flush=True)
    return rows


# --- volley-match -------------------------------------------------------------------


@dataclass
class Player:
    name: str
    layers: Layers = field(repr=False)
    temperature: float = 0.0
    reaction_delay: int = 0


def vary_serve(s, rng: np.random.Generator, jitter: int = START_JITTER) -> None:
    """Moves both players and the ball of a serve that has not started (the
    pause after a point, or a new game) by up to `jitter` from their usual x.
    Only x changes; see START_JITTER for why every result is a reachable state."""
    for side, p in enumerate(s.players):
        p.x = C.START_X[side] + int(rng.integers(-jitter, jitter + 1))
    s.ball.x = C.START_X[s.server] + int(rng.integers(-jitter, jitter + 1))


def play_game(a: Player, b: Player, seed: int, game: int, max_frames: int = MAX_FRAMES_PER_GAME,
              start_jitter: int = 0) -> int:
    """One game to the end, `a` on side game % 2 (sides alternate). 1 if `a`
    wins, 0 if `b` wins, CAPPED if the game reached `max_frames`. Each player
    samples from a generator of its own, derived from (seed, game). With
    `start_jitter` > 0 every serve starts from vary_serve(), drawn from a third
    generator of (seed, game); 0 plays the game exactly as before."""
    side_a = game % 2
    rng_a, rng_b, rng_start = (np.random.default_rng(s) for s in np.random.SeedSequence([seed, game]).spawn(3))
    agent_a = WebAgent(a.layers, a.temperature, a.reaction_delay, rng_a)
    agent_b = WebAgent(b.layers, b.temperature, b.reaction_delay, rng_b)
    s = init(seed * 1000 + game)
    if start_jitter:
        vary_serve(s, rng_start, start_jitter)
    for _ in range(max_frames):
        if is_terminal(s):
            break
        ia = agent_a.next(s, side_a)
        ib = agent_b.next(s, 1 - side_a)
        if side_a == 0:
            events = step(s, ia, ib)
        else:
            events = step(s, ib, ia)
        if start_jitter and events & C.EV_SCORE and not is_terminal(s):
            vary_serve(s, rng_start, start_jitter)  # the next serve was just set up
    if not is_terminal(s):
        return CAPPED
    return int(winner(s) == side_a)


def _play_games(args) -> list[int]:
    a, b, seed, games, max_frames, start_jitter = args
    return [play_game(a, b, seed, g, max_frames, start_jitter) for g in games]


@dataclass
class HeadToHead:
    challenger: str
    champion: str
    games: int
    wins: int  # challenger wins in the last attempt
    losses: int
    capped: int  # games left out of the last attempt
    valid: bool  # capped <= max_capped
    win_rate: float  # wins / (wins + losses); NaN when invalid
    passed: bool  # valid and win_rate >= min_win_rate
    retries: int
    capped_total: int  # over all attempts
    seed: int  # of the last attempt
    max_capped: int
    min_win_rate: float


def head_to_head(challenger: Player, champion: Player, n_games: int = CHAMPION_GAMES, seed: int = MATCH_SEED,
                 workers: int | None = None, max_frames: int = MAX_FRAMES_PER_GAME,
                 max_capped_share: float = MAX_CAPPED_SHARE, min_win_rate: float = CHAMPION_WIN_RATE,
                 max_retries: int = MAX_EVAL_RETRIES, start_jitter: int = 0) -> HeadToHead:
    """Plays `n_games` games (the count bounds the match, so it always ends).
    Capped games are left out of the win rate; more than
    capped_allowance(n_games) of them makes the attempt invalid and the match is
    played again with the seed moved by RETRY_SEED_STEP. `start_jitter` is
    passed to play_game (volley-match uses START_JITTER)."""
    if n_games <= 0:
        raise ValueError(f"games must be positive, got {n_games}")
    max_capped = capped_allowance(n_games, max_capped_share)
    chunks = max(1, min(n_games, 4 * (workers or 8)))
    capped_total = 0
    for attempt in range(max_retries + 1):
        s = seed + attempt * RETRY_SEED_STEP
        tasks = [(challenger, champion, s, range(i, n_games, chunks), max_frames, start_jitter)
                 for i in range(chunks)]
        with without_token(), ProcessPoolExecutor(max_workers=workers) as pool:
            outcomes = [o for part in pool.map(_play_games, tasks) for o in part]
        if len(outcomes) != n_games:
            raise RuntimeError(f"played {len(outcomes)} of {n_games} games")
        wins, losses = outcomes.count(1), outcomes.count(0)
        capped = outcomes.count(CAPPED)
        capped_total += capped
        valid = capped <= max_capped and wins + losses > 0
        if valid:
            break
    rate = wins / (wins + losses) if valid else math.nan
    return HeadToHead(challenger.name, champion.name, n_games, wins, losses, capped, valid, rate,
                      valid and rate >= min_win_rate, attempt, capped_total, s, max_capped, min_win_rate)


def describe(r: HeadToHead) -> str:
    head = f"{r.challenger} vs {r.champion}: "
    if not r.valid:
        return head + (f"INVALID ({r.capped}/{r.games} games capped, allowed {r.max_capped}, "
                       f"{r.retries} retries)")
    return head + (f"{r.wins}-{r.losses} ({r.win_rate:.3f}), {r.capped} capped games left out, "
                   f"{'PASSES' if r.passed else 'fails'} the {r.min_win_rate:.0%} bar")


# --- CLIs ---------------------------------------------------------------------------


def _parse_temperatures(text: str) -> tuple[float, ...]:
    return tuple(float(x) for x in text.split(","))


@contextlib.contextmanager
def _start_run(experiment: str, run_name: str, tags: list[str] | None):
    from .tracking import STANDARD_TAGS, setup_mlflow, start_run

    extra = parse_named(tags, "--tag")
    reserved = sorted(k for k in extra if k in STANDARD_TAGS or k.startswith("mlflow."))
    if reserved:
        raise SystemExit(f"--tag {', '.join(reserved)}: reserved, recorded from the run itself")
    setup_mlflow(experiment)
    with start_run(run_name, extra) as run:
        yield run


def verify_main(argv: list[str] | None = None) -> None:
    prepare_process()
    parser = argparse.ArgumentParser(description="verify_elo() for several models, each at its temperatures")
    parser.add_argument("--model", action="append", required=True, metavar="NAME=URI",
                        help="runs:/..., models:/..., a local .onnx path or web:<id> (repeatable)")
    parser.add_argument("--model-algo", action="append", metavar="NAME=ALGO", help="dqn (see volley-calibrate)")
    parser.add_argument("--temperatures", action="append", metavar="NAME=T[,T...]",
                        help="temperatures for one model. Default: dqn 0, web: its manifest value")
    parser.add_argument("--points", type=int, default=300, help="rallies per bot and seed")
    parser.add_argument("--workers", type=int)
    parser.add_argument("--web-dir", type=Path, default=WEB_MODELS_DIR)
    parser.add_argument("--experiment", default=EXPERIMENT)
    parser.add_argument("--run-name", default="verify")
    parser.add_argument("--tag", action="append", metavar="KEY=VALUE")
    args = parser.parse_args(argv)
    if args.points <= 0:
        parser.error("--points must be positive")
    try:
        specs = parse_named(args.model, "--model")
        algos = parse_named(args.model_algo, "--model-algo")
        temps = {k: _parse_temperatures(v) for k, v in parse_named(args.temperatures, "--temperatures").items()}
        for what, names in (("--model-algo", algos), ("--temperatures", temps)):
            unknown = sorted(set(names) - set(specs))
            if unknown:
                raise ValueError(f"{what} names no --model: {', '.join(unknown)}")
        if any(a not in ALGOS for a in algos.values()):
            raise ValueError(f"--model-algo: expected one of {ALGOS}")
    except ValueError as e:
        parser.error(str(e))

    import mlflow

    with _start_run(args.experiment, args.run_name, args.tag):
        try:
            models = [load_model_spec(n, u, algos.get(n), temps.get(n), args.web_dir) for n, u in specs.items()]
        except ValueError as e:
            parser.error(str(e))
        mlflow.log_params({"points": args.points, **{f"model.{m.name}": m.uri for m in models},
                           **{f"algo.{m.name}": m.algo for m in models}})
        rows = verify_models(models, args.points, args.workers)
        mlflow.log_dict({"results": rows}, "verify/results.json")
        for r in rows:
            key = f"{r['name']}/t{temperature_label(r['temperature'])}"
            metrics = {f"{key}/valid": float(r["valid"]), f"{key}/excluded_rallies": r["excluded_rallies"],
                       f"{key}/capped_games": r["capped_games"], f"{key}/retries": r["retries"]}
            if r["valid"]:
                metrics[f"{key}/elo"] = r["elo"]
            mlflow.log_metrics(metrics)


def match_main(argv: list[str] | None = None) -> None:
    prepare_process()
    parser = argparse.ArgumentParser(description="Champion replacement match (docs/design.md 4-2)")
    parser.add_argument("--challenger", required=True, help="runs:/..., models:/..., a local .onnx path or web:<id>")
    parser.add_argument("--challenger-name", default="challenger")
    parser.add_argument("--challenger-algo", choices=ALGOS)
    parser.add_argument("--challenger-temperature", type=float, action="append",
                        help="repeat to play one match per temperature. Default: dqn 0")
    parser.add_argument("--champion", default="web:volley-champion")
    parser.add_argument("--champion-algo", choices=ALGOS)
    parser.add_argument("--champion-temperature", type=float, help="default: dqn 0, web: its manifest value")
    parser.add_argument("--games", type=int, default=CHAMPION_GAMES)
    parser.add_argument("--seed", type=int, default=MATCH_SEED)
    parser.add_argument("--start-jitter", type=int, default=START_JITTER,
                        help=f"centi-px each serve's players and ball are moved by (default {START_JITTER}, 0: off)")
    parser.add_argument("--workers", type=int)
    parser.add_argument("--web-dir", type=Path, default=WEB_MODELS_DIR)
    parser.add_argument("--experiment", default=EXPERIMENT)
    parser.add_argument("--run-name", default="match")
    parser.add_argument("--tag", action="append", metavar="KEY=VALUE")
    args = parser.parse_args(argv)
    if args.games <= 0:
        parser.error("--games must be positive")
    if not 0 <= args.start_jitter <= START_JITTER:
        parser.error(f"--start-jitter must be within 0..{START_JITTER} (the range that keeps real-game states)")

    import mlflow

    with _start_run(args.experiment, args.run_name, args.tag):
        try:
            challenger = load_model_spec(args.challenger_name, args.challenger, args.challenger_algo,
                                         args.challenger_temperature, args.web_dir)
            champion = load_model_spec("champion", args.champion, args.champion_algo,
                                       None if args.champion_temperature is None else [args.champion_temperature],
                                       args.web_dir)
        except ValueError as e:
            parser.error(str(e))
        if len(champion.temperatures) != 1:
            parser.error("the champion plays at one temperature")
        mlflow.log_params({"games": args.games, "seed": args.seed, "challenger": args.challenger,
                           "challenger_algo": challenger.algo, "champion": args.champion,
                           "champion_algo": champion.algo, "champion_temperature": champion.temperatures[0],
                           "champion_reaction_delay": champion.reaction_delay,
                           "challenger_reaction_delay": challenger.reaction_delay,
                           "start_jitter": args.start_jitter,
                           # Which weights played: volley-calibrate --champion-match checks these.
                           "challenger_sha256": layers_sha256(challenger.layers),
                           "champion_sha256": layers_sha256(champion.layers),
                           # The champion as it played (weights and knobs): the only value
                           # a champion replacement is decided by (export.champion_identity).
                           "champion_identity": champion_identity(champion.layers, {
                               "algo": champion.algo, "temperature": champion.temperatures[0],
                               "reaction_delay": champion.reaction_delay, "frame_skip": FRAME_SKIP})})
        champ = Player(champion.name, champion.layers, champion.temperatures[0], champion.reaction_delay)
        results = []
        for t in challenger.temperatures:
            name = f"{challenger.name}@T{t:g}"
            r = head_to_head(Player(name, challenger.layers, t, challenger.reaction_delay), champ, args.games,
                             args.seed, args.workers, start_jitter=args.start_jitter)
            print(describe(r), flush=True)
            results.append({"temperature": t, **asdict(r)})
            key = f"t{temperature_label(t)}"
            metrics = {f"{key}/valid": float(r.valid), f"{key}/wins": r.wins, f"{key}/losses": r.losses,
                       f"{key}/capped": r.capped, f"{key}/retries": r.retries, f"{key}/passed": float(r.passed)}
            if r.valid:
                metrics[f"{key}/win_rate"] = r.win_rate
            mlflow.log_metrics(metrics)
        mlflow.log_dict({"results": results}, "match/results.json")


if __name__ == "__main__":
    match_main()
