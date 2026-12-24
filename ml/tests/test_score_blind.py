"""Score-blind weights (issue #45): the score inputs change nothing, and the old files stay."""

import hashlib

import numpy as np
import pytest
from test_compare import snapshot, web_with_champion
from volley_core import OBS_SIZE, load_model
from volley_core import constants as C

from volley_ml import score_blind as sb
from volley_ml.calibrate import Verification
from volley_ml.export import WEB_MODELS_DIR, mlp_forward, read_manifest, read_web_model


def random_layers(seed=0):
    rng = np.random.default_rng(seed)
    return [(rng.normal(size=(o, i)).astype(np.float32), rng.normal(size=o).astype(np.float32))
            for i, o in ((OBS_SIZE, 16), (16, 9))]


def test_fix_score_plays_like_the_old_network_at_that_score():
    old, score = random_layers(), (13, 7)
    new = sb.fix_score(old, score)
    x = np.random.default_rng(1).uniform(-1, 1, size=(200, OBS_SIZE)).astype(np.float32)
    at_score = x.copy()
    at_score[:, sb.SCORE_INPUTS] = np.array(score) / C.WIN_SCORE
    np.testing.assert_allclose(mlp_forward(new, x), mlp_forward(old, at_score), atol=1e-4)
    other = x.copy()
    other[:, sb.SCORE_INPUTS] = 0.9
    np.testing.assert_array_equal(mlp_forward(new, x), mlp_forward(new, other))
    assert sb.is_score_blind(new) and not sb.is_score_blind(old)


def test_deployed_set_is_score_blind_and_names_its_weights():
    entries = read_manifest(WEB_MODELS_DIR)["models"]
    assert {e["difficulty"] for e in entries} == set(sb.TIERS)
    for e in entries:
        layers, _ = read_web_model(e["id"])
        # Exactly +0.0 in every bit: the server reads these cells itself when it registers a model.
        assert layers[0][0][:, sb.SCORE_INPUTS].tobytes() == bytes(4 * 2 * layers[0][0].shape[0])
        assert e["file"] == f"/models/{sb.versioned_file(e['id'], layers)}"
        assert e["reaction_delay"] == sb.TIERS[e["difficulty"]].reaction_delay and e["temperature"] == 0
        raw = (WEB_MODELS_DIR / e["file"].removeprefix("/models/")).read_bytes()
        assert hashlib.sha256(raw).hexdigest()[:8] in e["file"]
        load_model(e, raw)  # the server can replay it


def fake_elo(monkeypatch, champion=1999.6):
    elo = {s.reaction_delay: sb.TARGET_ELO.get(tier, champion) for tier, s in sb.TIERS.items()}
    monkeypatch.setattr(sb, "verify_elo", lambda layers, delay, *a, **k: Verification(elo[delay], True, 0, 0, 1, 1, 1, 1))


def test_deploy_keeps_the_old_files_and_runs_once(tmp_path, monkeypatch):
    web = web_with_champion(tmp_path)
    before = snapshot(web)
    fake_elo(monkeypatch)
    sb.main(["--web-dir", str(web), "--deploy"])
    after = snapshot(web)
    assert {k: v for k, v in after.items() if k in before and k != "manifest.json"} == {
        k: v for k, v in before.items() if k != "manifest.json"}
    entries = {e["difficulty"]: e for e in read_manifest(web)["models"]}
    assert len(after) == len(before) + 4 and set(entries) == set(sb.TIERS)
    for e in entries.values():
        assert e["file"].removeprefix("/models/") not in before
        assert sb.is_score_blind(read_web_model(e["id"], web)[0])
    assert entries["champion"]["elo"] == 2000
    with pytest.raises(SystemExit):  # already score-blind
        sb.main(["--web-dir", str(web), "--deploy"])
    assert snapshot(web) == after


def test_without_deploy_or_off_target_nothing_is_written(tmp_path, monkeypatch):
    web = web_with_champion(tmp_path)
    before = snapshot(web)
    fake_elo(monkeypatch)
    sb.main(["--web-dir", str(web)])
    assert snapshot(web) == before
    monkeypatch.setitem(sb.TARGET_ELO, "hard", sb.TARGET_ELO["hard"] + 41)
    monkeypatch.setattr(sb, "verify_elo", lambda *a, **k: Verification(1250.0, True, 0, 0, 1, 1, 1, 1))
    with pytest.raises(SystemExit):
        sb.main(["--web-dir", str(web), "--deploy"])
    assert snapshot(web) == before


def test_an_old_file_name_with_other_weights_is_refused(tmp_path, monkeypatch):
    web = web_with_champion(tmp_path)
    before = snapshot(web)
    fake_elo(monkeypatch)
    names = {e["id"]: e["file"].removeprefix("/models/") for e in read_manifest(web)["models"]}
    monkeypatch.setattr(sb, "versioned_file", lambda model_id, layers: names[model_id])
    with pytest.raises(SystemExit):
        sb.main(["--web-dir", str(web), "--deploy"])
    assert snapshot(web) == before
