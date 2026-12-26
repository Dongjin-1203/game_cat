"""ONNX export of the score network, and local "deploy" of a model to the web app.

- export_onnx(): policies.score_net(model) (DQN Q-values) -> ONNX
  (input "obs" [N,20] float32, output "scores" [N,9]), checked against PyTorch with onnxruntime.
- `volley-export`: pulls an ONNX model from MLflow (a run artifact or a registry
  URI such as models:/volley-agent@champion), extracts its MLP weights into
  apps/web/public/models/<id>-<sha8>.bin (verified against onnxruntime) and updates
  manifest.json, which the web app reads to list AI opponents. The browser runs
  the MLP synchronously in TS. In M4 this becomes an automated job writing to GCS.

The manifest records each model's `algo` (dqn today): a temperature only means
something for the kind of scores it is applied to. volley-export takes it from
--algo or from the training run's MLflow tag `algo`, and refuses to guess.

Every web model file is written by publish_web_models(), which decides in the
same call, from the manifest of the folder it writes to, whether the write
touches the champion (the entry with difficulty "champion", docs/design.md
4-2): a champion entry, or a target file that is the current champion's file
(compared as files, not names). It is fail-closed: a current champion it
cannot read and verify blocks the write. It replaces a champion only when the
current one is exactly the incumbent a passed volley-calibrate --champion-match
gate checked: its champion_identity() (weights and the knobs it plays with) is
the one the match recorded. It writes a first champion only when asked to
(--first-champion) and the folder has none. A deploy writes into a staging
folder it makes itself and checks the target again before moving files in.
Model ids are single file names: lower-case letters, digits and single hyphens.

A weights file is named after its content (versioned_file(): the id and the
start of the file's sha256), and no deploy moves, changes or deletes a .bin file
that is already there: a match that started before a deploy is still played and
checked with the file its deployment names. New files go in first and the
manifest, which points to them, is replaced last. Old files are removed by hand,
a day or more after the new set was registered in the API's database.

A champion file (volley-champion.bin, volley-champion-<sha8>.bin) without a
champion entry, or model files without a manifest, is a damaged folder: nothing
is written there, a first champion included. The decision and the writing for one folder run under its
deploy lock (web_lock(): a lock file created with O_EXCL next to the folder),
shared by volley-export and volley-calibrate; a deploy that finds the lock
taken is refused at once, without waiting. A lock file this process created is
removed even if writing its holder line fails; a lock it cannot remove is
reported with its path, never left silently.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from volley_core import GAME_ID, NUM_ACTIONS, OBS_SIZE
from volley_core import constants as C

from .env import FRAME_SKIP
from .policies import ALGOS, check_algo, check_temperature

REPO_ROOT = Path(__file__).resolve().parents[3]
WEB_MODELS_DIR = REPO_ROOT / "apps" / "web" / "public" / "models"
CHAMPION = "champion"  # the difficulty the web app plays as its strongest opponent
CHAMPION_ID = "volley-champion"  # the id volley-calibrate gives it
WEB_FILE_PREFIX = "/models/"  # manifest "file" values are URLs under apps/web/public
# A model id is the stem of one file in the web folder: no separators, dots or upper case.
MODEL_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
CHAMPION_FILE = re.compile(rf"{CHAMPION_ID}(?:-[0-9a-f]{{8}})?\.bin", re.IGNORECASE)
# Which character picture the web app shows for each difficulty (the API's
# character_key). The only place that maps them.
CHARACTER_KEYS = {"easy": "kitten", "normal": "trainee", "hard": "veteran", CHAMPION: "champion"}
CHAMPION_MODES = ("none", "first", "replace", "keep")
# Longest name or tagline in the manifest (ai_models.name / tagline are String(255)).
DISPLAY_TEXT_MAX = 255


class _ScoreNetWrapper(torch.nn.Module):
    def __init__(self, net: torch.nn.Module) -> None:
        super().__init__()
        self.net = net

    def forward(self, obs: torch.Tensor) -> torch.Tensor:
        return self.net(obs)


def export_onnx(net: torch.nn.Module, path: Path) -> Path:
    """Writes the score network as ONNX and verifies it matches PyTorch."""
    import onnxruntime as ort

    path.parent.mkdir(parents=True, exist_ok=True)
    module = _ScoreNetWrapper(net).cpu().eval()
    dummy = torch.zeros(1, OBS_SIZE, dtype=torch.float32)
    torch.onnx.export(
        module,
        (dummy,),
        str(path),
        input_names=["obs"],
        output_names=["scores"],
        dynamic_shapes=({0: torch.export.Dim("batch")},),
        dynamo=True,
        external_data=False,
        verbose=False,
    )

    sample = np.random.default_rng(0).uniform(-1, 1, size=(64, OBS_SIZE)).astype(np.float32)
    with torch.no_grad():
        expected = module(torch.from_numpy(sample)).numpy()
    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    actual = session.run(["scores"], {"obs": sample})[0]
    if actual.shape != (64, NUM_ACTIONS) or not np.allclose(actual, expected, atol=1e-4):
        raise RuntimeError("ONNX output does not match PyTorch")
    if not (actual.argmax(1) == expected.argmax(1)).all():
        raise RuntimeError("ONNX greedy actions differ from PyTorch")
    return path


def onnx_to_mlp(model) -> list[tuple[np.ndarray, np.ndarray]]:
    """Reads the (W, b) layers of a Gemm/Relu chain exported from the score network.

    The browser evaluates this MLP itself: synchronous and exact, without a
    14 MB WASM runtime. Anything other than the expected chain is rejected.
    A Gemm without a bias input (the exporter drops an all-zero bias) gets a
    zero bias.
    """
    from onnx import helper, numpy_helper

    inits = {i.name: numpy_helper.to_array(i) for i in model.graph.initializer}
    layers: list[tuple[np.ndarray, np.ndarray]] = []
    nodes = list(model.graph.node)
    for i, node in enumerate(nodes):
        if node.op_type == "Gemm":
            attrs = {a.name: helper.get_attribute_value(a) for a in node.attribute}
            if attrs.get("transA", 0) != 0 or attrs.get("transB", 0) != 1 or attrs.get("alpha", 1.0) != 1.0 or attrs.get("beta", 1.0) != 1.0:
                raise ValueError(f"unsupported Gemm attributes: {attrs}")
            w = inits[node.input[1]]
            has_bias = len(node.input) > 2 and node.input[2]
            b = inits[node.input[2]] if has_bias else np.zeros(w.shape[0], dtype=np.float32)
            layers.append((w.astype(np.float32), b.astype(np.float32)))
            is_last = i == len(nodes) - 1
            if not is_last and nodes[i + 1].op_type != "Relu":
                raise ValueError("expected Relu after each hidden Gemm")
        elif node.op_type != "Relu":
            raise ValueError(f"unsupported op {node.op_type}: the web MLP expects Gemm/Relu only")
    return layers


def mlp_forward(layers: list[tuple[np.ndarray, np.ndarray]], x: np.ndarray) -> np.ndarray:
    for i, (w, b) in enumerate(layers):
        x = x @ w.T + b
        if i < len(layers) - 1:
            x = np.maximum(x, 0)
    return x


def check_model_id(model_id: str) -> str:
    """`model_id` if it is one plain file name stem (MODEL_ID), else ValueError."""
    if not isinstance(model_id, str) or not MODEL_ID.fullmatch(model_id):
        raise ValueError(f"model id {model_id!r}: use lower-case letters, digits and single hyphens only")
    return model_id


def versioned_file(model_id: str, layers: list[tuple[np.ndarray, np.ndarray]]) -> str:
    """The .bin name of these weights: other weights never get the same name."""
    return f"{model_id}-{layers_sha256(layers)[:8]}.bin"


def character_key(difficulty: str) -> str:
    """The manifest's character_key for `difficulty` (CHARACTER_KEYS), else ValueError."""
    if not isinstance(difficulty, str) or difficulty not in CHARACTER_KEYS:
        raise ValueError(f"unknown difficulty {difficulty!r}: expected one of {', '.join(CHARACTER_KEYS)}")
    return CHARACTER_KEYS[difficulty]


def check_display_text(text: str, what: str, *, allow_empty: bool = False) -> str:
    """`text` if it can be shown as one line on an opponent card: a string of at
    most DISPLAY_TEXT_MAX characters (the API stores name and tagline in 255),
    without line breaks or surrounding spaces. Else ValueError."""
    if not isinstance(text, str):
        raise ValueError(f"{what} must be a string, got {type(text).__name__}")
    if not text and allow_empty:
        return text
    if not text or text != text.strip() or any(c in text for c in "\r\n") or len(text) > DISPLAY_TEXT_MAX:
        raise ValueError(f"{what} {text!r}: use one non-empty line of at most {DISPLAY_TEXT_MAX} characters "
                         "without surrounding spaces")
    return text


@dataclass(frozen=True)
class WebModel:
    """A model checked and converted for the web app, not written anywhere yet."""

    model_id: str
    layers: list[tuple[np.ndarray, np.ndarray]]
    entry: dict

    @property
    def is_champion(self) -> bool:
        return self.entry["difficulty"] == CHAMPION or self.model_id == CHAMPION_ID

    @property
    def file_name(self) -> str:
        """The .bin file its entry names (versioned_file())."""
        return web_file(self.entry, Path()).name


def prepare_web_model(
    onnx_path: Path,
    model_id: str,
    name: str,
    difficulty: str,
    elo: float | None,
    source: str,
    temperature: float = 0.0,
    reaction_delay: int = 0,
    *,
    algo: str,
    tagline: str = "",
) -> WebModel:
    """The model's web weights and manifest entry, in memory.

    `algo` (dqn) says what the scores are (Q-values); the web app treats an
    entry without it as dqn. `tagline` is the one-line introduction the home
    screen shows under the name (check_display_text()). The entry's
    character_key follows from `difficulty` (character_key()).

    `source` (the MLflow model URI) is not published: the public manifest holds
    no run IDs or registry URIs. Which run a deployed model came from stays in
    the local MLflow record (volley-calibrate tags the registry version).

    The ONNX file is the source of truth: weights are read from it and the
    extracted MLP must match onnxruntime's output.
    """
    import onnx
    import onnxruntime as ort

    check_model_id(model_id)
    character = character_key(difficulty)
    check_algo(algo)
    name, tagline = check_display_text(name, "name"), check_display_text(tagline, "tagline", allow_empty=True)
    temperature = check_temperature(temperature)  # also keeps Infinity/NaN out of the JSON
    if reaction_delay < 0:
        raise ValueError(f"reaction_delay must be >= 0, got {reaction_delay}")
    # MLflow may store weights as external data next to the .onnx file.
    model = onnx.load(str(onnx_path), load_external_data=True)
    onnx.checker.check_model(model)
    layers = onnx_to_mlp(model)
    if layers[0][0].shape[1] != OBS_SIZE or layers[-1][0].shape[0] != NUM_ACTIONS:
        raise ValueError(f"model shape {layers[0][0].shape[1]}->{layers[-1][0].shape[0]} != {OBS_SIZE}->{NUM_ACTIONS}")

    session = ort.InferenceSession(model.SerializeToString(), providers=["CPUExecutionProvider"])
    x = np.random.default_rng(0).uniform(-1.5, 1.5, size=(512, OBS_SIZE)).astype(np.float32)
    expected = session.run(None, {session.get_inputs()[0].name: x})[0]
    got = mlp_forward(layers, x)
    if not np.allclose(expected, got, atol=1e-4) or not (expected.argmax(1) == got.argmax(1)).all():
        raise ValueError("extracted MLP does not match onnxruntime")

    # Field names follow the API (snake_case, docs/api/ai-plan.md 5); game_id keeps
    # opponents apart per game (4-4) and is the replay's game_id.
    entry = {
        "game_id": GAME_ID,
        "id": model_id,
        "name": name,
        "tagline": tagline,
        "character_key": character,
        "difficulty": difficulty,
        "algo": algo,
        "file": WEB_FILE_PREFIX + versioned_file(model_id, layers),
        # [in, out] per layer; ReLU between layers, none after the last
        "layers": [[int(w.shape[1]), int(w.shape[0])] for w, _ in layers],
        "elo": None if elo is None else round(elo),
        "rules_version": C.RULES_VERSION,
        "obs_size": OBS_SIZE,
        "num_actions": NUM_ACTIONS,
        "frame_skip": FRAME_SKIP,
        # Difficulty knobs applied in the browser (docs/design.md 4-2)
        "temperature": temperature,
        "reaction_delay": reaction_delay,
    }
    return WebModel(model_id, layers, entry)


def deploy_to_web(
    onnx_path: Path,
    model_id: str,
    name: str,
    difficulty: str,
    elo: float | None,
    source: str,
    web_dir: Path = WEB_MODELS_DIR,
    temperature: float = 0.0,
    reaction_delay: int = 0,
    *,
    algo: str,
    first_champion: bool = False,
    tagline: str = "",
) -> Path:
    """Writes one model into `web_dir` (its .bin and manifest entry) through
    publish_web_models(). It never replaces a champion: `first_champion` writes
    one into a folder that has none; replacing goes through volley-calibrate."""
    model = prepare_web_model(onnx_path, model_id, name, difficulty, elo, source, temperature, reaction_delay,
                              algo=algo, tagline=tagline)
    (target,) = publish_web_models(web_dir, [model], champion="first" if first_champion else "none")
    return target


def _same_file(a: Path, b: Path) -> bool:
    """Whether two paths are one file: os.path.samefile when both exist, else
    their resolved, case-normalised paths (Windows ignores case)."""
    try:
        if a.exists() and b.exists():
            return os.path.samefile(a, b)
    except OSError:
        pass
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _write_bin(path: Path, layers: list[tuple[np.ndarray, np.ndarray]]) -> None:
    # Little-endian float32: per layer, weights [out][in] row-major, then bias.
    with path.open("wb") as f:
        for w, b in layers:
            f.write(w.astype("<f4").tobytes(order="C"))
            f.write(b.astype("<f4").tobytes())


def _write_manifest(web_dir: Path, manifest: dict) -> None:
    # LF on every OS, as committed, so a rewrite on Windows changes only what it means to.
    (web_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8", newline="\n")


def _judge_champion(web_dir: Path, models: list[WebModel], champion: str, incumbent_id: str | None,
                    replace_set: bool):
    """The champion decision of publish_web_models(), from `web_dir`'s own
    manifest and files. Returns its current champion (or None); raises
    ChampionGuardError when the write is not allowed."""
    current = read_champion(web_dir)  # fail-closed
    new = [m for m in models if m.is_champion]
    hits = []
    if current is not None:
        current_file = web_file(current[1], web_dir)
        hits = [m.model_id for m in models
                if _same_file(web_dir / m.file_name, current_file)
                or m.model_id.casefold() == current[1]["id"].casefold()]
    if champion in ("replace", "keep"):
        if current is None:
            raise ChampionGuardError(f"{web_dir} has no champion to {champion} (a first one needs --first-champion)")
        if champion_identity(*current) != incumbent_id:
            raise ChampionGuardError(
                f"the champion in {web_dir} is not the one the replacement gate checked (its weights or the "
                "knobs it plays with, e.g. temperature or reaction delay, differ from the match's record)")
    if champion == "none":
        if new or hits:
            raise ChampionGuardError(
                f"{', '.join(m.model_id for m in new) or ', '.join(hits)} would write the champion of {web_dir}: "
                "replace it with volley-calibrate --deploy --champion-match, or write a first one with "
                "--first-champion")
        if replace_set and current is not None:
            raise ChampionGuardError(f"replacing the model set of {web_dir} would drop its champion")
    elif champion == "first":
        if current is not None:
            raise ChampionGuardError(f"{web_dir} already has a champion ({current[1]['id']}): a first champion "
                                     "is only for a folder without one")
        if len(new) != 1:
            raise ChampionGuardError(f"a first champion deploy writes exactly one champion, not {len(new)}")
    elif champion == "replace":
        if len(new) != 1:
            raise ChampionGuardError(f"a champion replacement writes exactly one champion, not {len(new)}")
        if set(hits) - {new[0].model_id}:
            raise ChampionGuardError(f"{', '.join(hits)} would write over the champion of {web_dir}")
    else:  # keep
        if new or hits:
            raise ChampionGuardError(f"keeping the champion of {web_dir}, but the set writes over it")
        if not replace_set:
            raise ChampionGuardError("keeping the champion is for replacing a whole set")
    return current


def _lock_path(web_dir: Path) -> Path:
    web_dir = Path(os.path.realpath(web_dir))
    return web_dir.parent / f".{web_dir.name}.deploy.lock"


@dataclass(frozen=True)
class WebLock:
    """The deploy lock of one web folder, held by this process (web_lock())."""

    path: Path
    token: str


class WebLockError(ValueError):
    """Another deploy holds the web folder's lock (or a crashed one left it)."""


def _read_holder(path: Path) -> str:
    """The holder line of a lock file, read through a handle closed on return
    (an open handle would keep Windows from deleting the file)."""
    with open(path, encoding="utf-8") as f:
        return f.read()


def _release_lock(path: Path, token: str, written: bool) -> None:
    """Removes the lock file this process created: always when its holder line
    was never fully written (the file is ours, whatever it holds), else only if
    it still holds our token (a lock deleted by hand and taken by another deploy
    is left alone). Raises WebLockError, naming the file, if it cannot."""
    try:
        if not written or _read_holder(path) == token:
            path.unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        raise WebLockError(
            f"could not remove this deploy's lock file {path} ({e}). Until it is gone every deploy to its "
            f"web folder is refused: make sure no deploy is running, then delete {path} by hand.") from e


@contextmanager
def web_lock(web_dir: Path) -> Iterator[WebLock]:
    """Exclusive deploy access to `web_dir`: creates its lock file with O_EXCL
    and removes it on exit. Refuses at once (WebLockError) if the file exists.

    From the moment the file is created it is cleaned up: a failure while
    writing the holder line removes it too. A lock that cannot be removed
    raises WebLockError naming it; if the deploy itself failed, that error is
    raised with the lock problem added as a note."""
    path = _lock_path(web_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    token = f"pid {os.getpid()} at {time.strftime('%Y-%m-%d %H:%M:%S')} ({uuid.uuid4().hex})"
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            holder = _read_holder(path).strip()
        except OSError:
            holder = "unknown holder"
        raise WebLockError(
            f"another deploy to {web_dir} holds its lock file {path} ({holder}); nothing was changed. "
            f"Wait for that deploy to finish and run again. If no deploy is running (a crashed one left the "
            f"file), check {web_dir} and delete {path} by hand before running again.") from None
    written = False
    try:
        try:
            f = os.fdopen(fd, "w", encoding="utf-8")
        except BaseException:
            os.close(fd)
            raise
        with f:
            f.write(token)
        written = True
        yield WebLock(path, token)
    except BaseException as error:
        try:
            _release_lock(path, token, written)
        except WebLockError as release_error:
            error.add_note(str(release_error))
        raise
    _release_lock(path, token, written)


def _require_lock(web_dir: Path, lock: WebLock) -> None:
    try:
        held = _same_file(lock.path, _lock_path(web_dir)) and _read_holder(lock.path) == lock.token
    except OSError:
        held = False
    if not held:
        raise WebLockError(f"the deploy lock of {web_dir} is not held by this deploy")


def _check_request(models: list[WebModel], champion: str, incumbent_id: str | None) -> None:
    if champion not in CHAMPION_MODES:
        raise ValueError(f"champion must be one of {CHAMPION_MODES}, got {champion!r}")
    if (champion in ("replace", "keep")) != (incumbent_id is not None):
        raise ValueError("incumbent_id goes with champion='replace' or 'keep', and only with them")
    ids = [check_model_id(m.model_id) for m in models]
    if len({i.casefold() for i in ids}) != len(ids):
        raise ValueError(f"model ids repeat: {ids}")


def check_web_deploy(web_dir: Path, models: list[WebModel], *, lock: WebLock, champion: str = "none",
                     incumbent_id: str | None = None, replace_set: bool = False) -> None:
    """publish_web_models()'s decision without writing, under `web_dir`'s held
    lock: e.g. before registry versions are created for a deploy, so that a
    refused deploy registers nothing. publish_web_models() decides again."""
    _require_lock(web_dir, lock)
    _check_request(models, champion, incumbent_id)
    _judge_champion(web_dir, models, champion, incumbent_id, replace_set)


def publish_web_models(web_dir: Path, models: list[WebModel], *, champion: str = "none",
                       incumbent_id: str | None = None, replace_set: bool = False,
                       lock: WebLock | None = None) -> list[Path]:
    """Writes `models` into `web_dir`, the folder the web app serves, and is the
    only function that writes web model files. The champion decision is made in
    this call from `web_dir`'s own manifest (fail-closed, module docstring):

    - "none": nothing here may be a champion entry, or the current champion's
      id or file (compared with samefile / resolved, case-normalised paths);
    - "first": `web_dir` has no champion and exactly one model is one;
    - "replace": `web_dir`'s champion has champion_identity() `incumbent_id`
      (the incumbent the replacement gate's match recorded, weights and knobs)
      and exactly one model replaces it;
    - "keep" (with `replace_set`): that same champion is carried over unchanged.

    Without `replace_set` each model's entry is added, or replaces the one with
    its id. With it the models (plus a kept champion) are the folder's whole set.
    Either way it is all or nothing: the files are written into a staging folder
    made here, next to `web_dir`, the decision is made again on `web_dir` just
    before they move in, and a failed move leaves the old set as it was
    (_move_in). The .bin files already in the folder are never touched.

    The decision and the writing run under `web_dir`'s deploy lock: `lock` when
    the caller holds it already (volley-calibrate, which decides once more
    before registering), else taken here."""
    _check_request(models, champion, incumbent_id)
    if lock is None:
        with web_lock(web_dir) as own:
            return publish_web_models(web_dir, models, champion=champion, incumbent_id=incumbent_id,
                                      replace_set=replace_set, lock=own)
    _require_lock(web_dir, lock)
    current = _judge_champion(web_dir, models, champion, incumbent_id, replace_set)

    entries = [m.entry for m in models]
    if champion == "keep":
        entries.append(current[1])  # its file stays where it is
    elif not replace_set:
        ids = {m.model_id.casefold() for m in models}
        entries = [e for e in read_manifest(web_dir)["models"] if e["id"].casefold() not in ids] + entries

    web_dir.parent.mkdir(parents=True, exist_ok=True)
    # Next to web_dir, so the files are moved within one file system.
    with tempfile.TemporaryDirectory(dir=web_dir.parent, prefix=f".{web_dir.name}-staging-") as tmp:
        staging = Path(tmp)
        for m in models:
            _write_bin(staging / m.file_name, m.layers)
        _write_manifest(staging, {"models": entries})
        # Decided again on the target right before the move: it may have changed meanwhile.
        _judge_champion(web_dir, models, champion, incumbent_id, replace_set)
        _move_in(staging, web_dir)
    return [web_dir / m.file_name for m in models]


def set_web_texts(web_dir: Path, texts: dict[str, tuple[str, str]], *, lock: WebLock | None = None) -> list[str]:
    """Rewrites only the display fields of the manifest entries in `texts`
    ({model id: (name, tagline)}), in `web_dir`, under its deploy lock: `name`,
    `tagline`, and `character_key`, which follows from the entry's own
    difficulty (ValueError for an unknown one, before anything is written).
    Weights, Elo and knobs stay as they are: no .bin file is written and every
    other key of every entry is kept, so a deployed set gets its texts without
    being measured again. Each id must be listed exactly once.
    Fail-closed like the deploys: a champion that cannot be verified refuses
    the write, and its champion_identity() must be the same afterwards.
    Returns the ids whose entry changed."""
    if lock is None:
        with web_lock(web_dir) as own:
            return set_web_texts(web_dir, texts, lock=own)
    _require_lock(web_dir, lock)
    for model_id, (name, tagline) in texts.items():
        check_model_id(model_id)
        check_display_text(name, f"{model_id} name")
        check_display_text(tagline, f"{model_id} tagline", allow_empty=True)
    before = read_champion(web_dir)  # fail-closed
    manifest = read_manifest(web_dir)
    changed = []
    for model_id, (name, tagline) in texts.items():
        hits = [i for i, e in enumerate(manifest["models"]) if e["id"] == model_id]
        if len(hits) != 1:
            raise ValueError(f"{model_id}: {len(hits)} entries in {web_dir / 'manifest.json'}, expected 1")
        old = manifest["models"][hits[0]]
        character = character_key(old.get("difficulty"))
        # Same key order as prepare_web_model(): tagline and character_key right after name.
        new = {}
        for key, value in old.items():
            if key in ("tagline", "character_key"):
                continue
            new[key] = name if key == "name" else value
            if key == "name":
                new["tagline"] = tagline
                new["character_key"] = character
        if new != old or list(new) != list(old):
            manifest["models"][hits[0]] = new
            changed.append(model_id)
    if not changed:
        return changed
    _write_manifest(web_dir, manifest)
    after = read_champion(web_dir)
    if (before is None) != (after is None) or (
            before is not None and champion_identity(*before) != champion_identity(*after)):
        raise ChampionGuardError(f"rewriting the texts of {web_dir} changed its champion")
    return changed


def _move_in(staging: Path, web_dir: Path) -> None:
    """Moves the new .bin files of `staging` into `web_dir`, then replaces
    manifest.json in one step, so the manifest never names a missing file. The
    .bin files already there are not touched: one with the same name and content
    is used as it is, one with other content refuses the deploy. If a move fails
    (on Windows, e.g. a manifest another process holds open) the files added
    here are taken out again; one that cannot be is named in the error."""
    new = []
    for f in sorted(staging.glob("*.bin")):
        old = web_dir / f.name
        if not old.exists():
            new.append(f)
        elif old.read_bytes() != f.read_bytes():
            raise ValueError(f"{old} exists with other weights: a deploy never changes a file that is there")
    web_dir.mkdir(exist_ok=True)
    added = []
    try:
        for f in new:
            os.replace(f, web_dir / f.name)
            added.append(web_dir / f.name)
        os.replace(staging / "manifest.json", web_dir / "manifest.json")
    except OSError as e:
        for path in added:
            try:
                path.unlink()
            except OSError as unlink_error:
                e.add_note(f"the old set is still in place, but the new file {path} could not be removed "
                           f"({unlink_error}): delete it by hand")
        raise


def read_manifest(web_dir: Path = WEB_MODELS_DIR) -> dict:
    """manifest.json of `web_dir` ({"models": []} when there is none). Raises
    ValueError when it exists but cannot be read as a list of model entries."""
    path = web_dir / "manifest.json"
    if not path.exists():
        return {"models": []}
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"{path}: cannot read: {e}") from e
    if not isinstance(manifest, dict) or not isinstance(manifest.get("models"), list) or not all(
            isinstance(m, dict) and isinstance(m.get("id"), str) for m in manifest["models"]):
        raise ValueError(f"{path}: not a manifest ({{'models': [{{'id': ...}}, ...]}})")
    return manifest


def web_file(entry: dict, web_dir: Path = WEB_MODELS_DIR) -> Path:
    """The file the web app downloads for `entry`: its "file" URL /models/<name>
    is apps/web/public/models/<name>, i.e. web_dir / <name>."""
    url = entry.get("file")
    name = url[len(WEB_FILE_PREFIX):] if isinstance(url, str) and url.startswith(WEB_FILE_PREFIX) else ""
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise ValueError(f"{entry.get('id')}: file {url!r} is not a {WEB_FILE_PREFIX}<name> URL")
    return web_dir / name


def _read_entry(entry: dict, web_dir: Path) -> list[tuple[np.ndarray, np.ndarray]]:
    path = web_file(entry, web_dir)
    try:
        shapes = [(int(n_in), int(n_out)) for n_in, n_out in entry["layers"]]
        raw = np.fromfile(path, dtype="<f4")
    except (KeyError, TypeError, ValueError, OSError) as e:
        raise ValueError(f"{entry['id']}: cannot read {path}: {e}") from e
    layers, offset = [], 0
    for n_in, n_out in shapes:
        if offset + n_in * n_out + n_out > raw.size:
            raise ValueError(f"{path.name} has {raw.size} floats, fewer than the manifest's layers need")
        w = raw[offset:offset + n_in * n_out].reshape(n_out, n_in)
        offset += n_in * n_out
        b = raw[offset:offset + n_out]
        offset += n_out
        layers.append((w.astype(np.float32), b.astype(np.float32)))
    if offset != raw.size:
        raise ValueError(f"{path.name} has {raw.size} floats, the manifest's layers need {offset}")
    if not layers or layers[0][0].shape[1] != OBS_SIZE or layers[-1][0].shape[0] != NUM_ACTIONS:
        raise ValueError(f"{entry['id']}: layers {shapes} are not an {OBS_SIZE}->{NUM_ACTIONS} network")
    if not all(np.isfinite(w).all() and np.isfinite(b).all() for w, b in layers):
        raise ValueError(f"{path.name}: weights are not all finite")
    return layers


def read_web_model(model_id: str, web_dir: Path = WEB_MODELS_DIR) -> tuple[list[tuple[np.ndarray, np.ndarray]], dict]:
    """The layers and manifest entry of a model the web app lists, read from the
    file its entry names (the inverse of deploy_to_web()'s .bin layout), e.g. the
    deployed champion to play a challenger against."""
    entries = [m for m in read_manifest(web_dir)["models"] if m["id"] == model_id]
    if len(entries) != 1:
        raise ValueError(f"{model_id}: {len(entries)} entries in {web_dir / 'manifest.json'}, expected 1")
    return _read_entry(entries[0], web_dir), entries[0]


def read_champion(web_dir: Path = WEB_MODELS_DIR) -> tuple[list[tuple[np.ndarray, np.ndarray]], dict] | None:
    """(layers, entry) of the champion the web app plays from `web_dir`, None
    only when the folder has neither a champion entry nor a champion file.
    Fail-closed: a manifest that cannot be read, more than one champion, a
    champion whose file cannot be read and checked, a champion file without an
    entry, or model files without a manifest raise ChampionGuardError."""
    try:
        manifest = read_manifest(web_dir)
        champions = [m for m in manifest["models"] if m.get("difficulty") == CHAMPION or m["id"].casefold() == CHAMPION_ID]
        if not champions:
            files = [f.name for f in web_dir.iterdir() if f.is_file()] if web_dir.is_dir() else []
            if found := [name for name in files if CHAMPION_FILE.fullmatch(name)]:
                raise ValueError(f"{found[0]} is there but the manifest lists no champion (damaged folder)")
            if not (web_dir / "manifest.json").exists() and any(n.casefold().endswith(".bin") for n in files):
                raise ValueError("model files without a manifest (damaged folder)")
            return None
        if len(champions) > 1:
            raise ValueError(f"{len(champions)} champion entries: {[m['id'] for m in champions]}")
        return _read_entry(champions[0], web_dir), champions[0]
    except ValueError as e:
        raise ChampionGuardError(f"cannot verify the current champion in {web_dir}: {e}") from e


class ChampionGuardError(ValueError):
    """A write publish_web_models() refuses because of the champion."""


def layers_sha256(layers: list[tuple[np.ndarray, np.ndarray]]) -> str:
    """Fingerprint of a model's weights in the web .bin layout (the sha256 of the
    .bin file deploy_to_web() writes), to tell which model a match was played by."""
    import hashlib

    h = hashlib.sha256()
    for w, b in layers:
        h.update(np.asarray(w, dtype="<f4").tobytes(order="C"))
        h.update(np.asarray(b, dtype="<f4").tobytes())
    return h.hexdigest()


def champion_identity(layers: list[tuple[np.ndarray, np.ndarray]], knobs: dict) -> str:
    """The one identity of a champion as it plays: what decides a match's result.
    It covers the weights (layers_sha256) and their shapes, and the knobs the web
    app plays them with, as manifest keys in `knobs`: temperature, reaction_delay,
    frame_skip, and algo (dqn when absent, as in the web app). volley-match
    records it for the champion it played; a replacement is allowed only while
    the current champion's identity is exactly that record. This is the only
    function that makes it: every champion comparison goes through it."""
    import hashlib

    try:
        delay, skip = knobs["reaction_delay"], knobs["frame_skip"]
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (delay, skip)) or delay < 0 or skip < 1:
            raise ValueError(f"reaction_delay {delay!r} / frame_skip {skip!r} are not a delay >= 0 and a skip >= 1")
        fields = {
            "weights": layers_sha256(layers),
            "layers": [[int(w.shape[1]), int(w.shape[0])] for w, _ in layers],
            "algo": check_algo(knobs.get("algo", "dqn")),
            "temperature": check_temperature(knobs["temperature"]),
            "reaction_delay": delay,
            "frame_skip": skip,
        }
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"cannot identify the champion: {e!r}") from e
    blob = json.dumps(fields, sort_keys=True, separators=(",", ":"))
    return "champion-v2:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


# Values the training run's `algo` tag has had. Older runs tagged Double DQN as "double-dqn".
TAG_ALGO = {"dqn": "dqn", "double-dqn": "dqn"}


def resolve_algo(arg: str | None, tag: str | None) -> str:
    """The algorithm to record: --algo, checked against the run's tag. Fails when
    they disagree, when the tag is unknown, or when neither is there."""
    from_tag = None
    if tag is not None:
        if tag not in TAG_ALGO:
            raise ValueError(f"unknown algo tag {tag!r} on the training run")
        from_tag = TAG_ALGO[tag]
    if arg is not None and from_tag is not None and arg != from_tag:
        raise ValueError(f"algo {arg} (--algo) disagrees with the training run's algo tag {tag!r}")
    algo = arg or from_tag
    if algo is None:
        raise ValueError("no algo: the training run has no algo tag; pass --algo dqn")
    return algo


@dataclass(frozen=True)
class ModelSource:
    """Where a model to publish comes from: its training run (None for a local
    file) and the algorithm to record for it."""

    uri: str
    run_id: str | None
    algo: str
    # For a models:/ URI naming a registered model: that model and the numeric
    # version an alias or stage pointed to when the source was resolved.
    registry_name: str | None = None
    registry_version: str | None = None

    @property
    def download_uri(self) -> str:
        """The URI to fetch the files from. A registry reference is pinned to the
        version that was checked, so a moved alias or stage cannot swap the file."""
        if self.registry_version is not None:
            return f"models:/{self.registry_name}/{self.registry_version}"
        return self.uri


def _registry_ref(model_uri: str) -> tuple[str | None, str | None, str | None]:
    """(run id, registered model name, numeric version) of a models:/ URI, resolved
    the way MLflow resolves it to download it: a version number, @alias or stage
    (Production, latest, ...) all end at one model version. A logged-model id has
    a run but no registry version."""
    import mlflow
    from mlflow.store.artifact.utils.models import get_model_name_and_version

    client = mlflow.MlflowClient()
    ref = get_model_name_and_version(client, model_uri)
    if len(ref) == 1:  # models:/<logged model id>
        return client.get_logged_model(ref[0]).source_run_id, None, None
    name, version = ref
    mv = client.get_model_version(name, version)
    return mv.run_id, name, str(int(mv.version))


def _local_path(model_uri: str) -> Path | None:
    if model_uri.startswith("file:"):
        from urllib.parse import unquote, urlparse

        parsed = urlparse(model_uri)
        path = unquote(parsed.path)
        if len(path) > 2 and path[0] == "/" and path[2] == ":":  # file:///C:/...
            path = path[1:]
        return Path(path)
    if "://" in model_uri or model_uri.startswith(("runs:", "models:")):
        return None
    return Path(model_uri)


def resolve_model_source(model_uri: str, algo: str | None) -> ModelSource:
    """The one place a model URI is tied to its training run and algorithm.

    - runs:/<run_id>/... : the run in the URI
    - models:/<name>/<version>, models:/<name>@<alias>, models:/<name>/<stage>,
      models:/<logged model id> : the run of the model version MLflow resolves,
      and for a registered model its numeric version (ModelSource.download_uri)
    - a local path or file: URI : no run, so --algo must say what it is
    Any other scheme is refused. A run's `algo` tag must agree with `algo` when
    both exist (resolve_algo). Anything that cannot be settled raises ValueError,
    before a file is downloaded or written.
    """
    from mlflow.exceptions import MlflowException

    if algo is not None:
        check_algo(algo)
    local = _local_path(model_uri)
    if local is not None:
        if not local.exists():
            raise ValueError(f"{model_uri}: no such file")
        if algo is None:
            raise ValueError(f"{model_uri} is a local file with no training run: pass --algo dqn")
        return ModelSource(model_uri, None, algo)

    import mlflow

    name = version = None
    try:
        if model_uri.startswith("runs:/"):
            run_id = model_uri[len("runs:/"):].split("/", 1)[0]
        elif model_uri.startswith("models:/"):
            run_id, name, version = _registry_ref(model_uri)
        else:
            raise ValueError(f"{model_uri}: unsupported URI; use runs:/, models:/ or a local path")
        if not run_id:
            raise ValueError(f"{model_uri}: no training run recorded for it")
        tag = mlflow.get_run(run_id).data.tags.get("algo")
    except MlflowException as e:
        raise ValueError(f"{model_uri}: cannot resolve its training run ({e.message})") from None
    return ModelSource(model_uri, run_id, resolve_algo(algo, tag), name, version)


def resolve_temperature(algo: str, temperature: float | None) -> float:
    """The given temperature, or the default of `algo` (DQN: 0 = argmax)."""
    if temperature is not None:
        return check_temperature(temperature)
    check_algo(algo)
    return 0.0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Publish an ONNX model from MLflow to the web app")
    parser.add_argument("model_uri", help="e.g. models:/volley-agent@champion or runs:/<run_id>/onnx")
    parser.add_argument("--id", required=True, help="model id used in the web app, e.g. dqn-v1")
    parser.add_argument("--name", required=True, help="display name, e.g. '훈련생 고양이'")
    parser.add_argument("--tagline", default="", help="one-line introduction shown under the name")
    parser.add_argument("--difficulty", default="normal", choices=list(CHARACTER_KEYS))
    parser.add_argument(
        "--temperature", type=float, help="softmax temperature used in the browser. Default: 0 (argmax)"
    )
    parser.add_argument("--reaction-delay", type=int, default=0)
    parser.add_argument("--elo", type=float, help="override the Elo shown in the web app (e.g. a re-evaluation)")
    parser.add_argument(
        "--algo", choices=ALGOS, help="dqn. Default: the training run's algo tag (it must agree if both are given)"
    )
    parser.add_argument("--web-dir", type=Path, default=WEB_MODELS_DIR)
    parser.add_argument("--first-champion", action="store_true",
                        help="write the champion of a web app that has none (replacing one goes through "
                        "volley-calibrate --deploy --champion-match)")
    args = parser.parse_args(argv)
    if args.first_champion and args.difficulty != CHAMPION:
        parser.error("--first-champion writes a champion: give --difficulty champion")
    try:
        check_model_id(args.id)
    except ValueError as e:
        parser.error(f"--id: {e}")

    import mlflow

    from .tracking import connect_tracking

    connect_tracking()  # reads the registry; creates no experiment
    try:
        source = resolve_model_source(args.model_uri, args.algo)
        algo = source.algo
        temperature = resolve_temperature(algo, args.temperature)
    except ValueError as e:
        parser.error(str(e))
    local = Path(mlflow.artifacts.download_artifacts(source.download_uri))
    onnx_file = local if local.is_file() else next(local.rglob("*.onnx"))

    elo = args.elo
    try:
        run_id = source.run_id
        if elo is None and run_id:
            # runs:/<id>/onnx_t1 is the export of best_t1.zip, so its Elo is best_t1/elo.
            leaf = args.model_uri.rstrip("/").rsplit("/", 1)[-1]
            best = "best" + leaf[len("onnx"):] if leaf.startswith("onnx") else "best"
            elo = mlflow.get_run(run_id).data.metrics.get(f"{best}/elo")
    except Exception:  # noqa: BLE001 - Elo is optional metadata
        pass

    try:
        target = deploy_to_web(
            onnx_file,
            args.id,
            args.name,
            args.difficulty,
            elo,
            args.model_uri,
            args.web_dir,
            temperature,
            args.reaction_delay,
            algo=algo,
            first_champion=args.first_champion,
            tagline=args.tagline,
        )
    except (ChampionGuardError, WebLockError) as e:
        parser.error(str(e))
    print(f"deployed {args.model_uri} ({algo}, temperature {temperature:g}) -> {target}")


if __name__ == "__main__":
    main()
