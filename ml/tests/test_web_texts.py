"""Opponent names, taglines (issue #40) and character keys (issue #63) in the
web manifest: written by the deploys, and rewritten alone by volley-web-texts without touching the models."""

import json

import pytest
import torch
from test_compare import snapshot, web_with_champion
from volley_core import OBS_SIZE

from volley_ml import calibrate as cal
from volley_ml.export import (
    DISPLAY_TEXT_MAX,
    WEB_MODELS_DIR,
    ChampionGuardError,
    WebLockError,
    champion_identity,
    character_key,
    export_onnx,
    prepare_web_model,
    read_champion,
    read_manifest,
    set_web_texts,
    web_lock,
)

TIERS = ("easy", "normal", "hard", "champion")
CHARACTERS = {"easy": "kitten", "normal": "trainee", "hard": "veteran", "champion": "champion"}


def tiny_onnx(tmp_path):
    torch.manual_seed(0)
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    return export_onnx(net, tmp_path / "m.onnx")


def entries(web):
    return {e["id"]: e for e in read_manifest(web)["models"]}


def test_every_tier_has_a_short_one_line_tagline():
    assert set(cal.TIER_TAGLINE) == set(cal.TIER_WEB) == set(TIERS)
    # Cat names; the difficulty name is shown separately as a badge or subtitle (owner 2026-12-24).
    assert {t: name for t, (_, name) in cal.TIER_WEB.items()} == {
        "easy": "아기 고양이",
        "normal": "훈련생 고양이",
        "hard": "베테랑 고양이",
        "champion": "챔피언 고양이",
    }
    for tier, tagline in cal.TIER_TAGLINE.items():
        assert tagline and "\n" not in tagline and tagline == tagline.strip(), tier
        assert len(tagline) <= 30, tier  # one line on the opponent card
    assert len(set(cal.TIER_TAGLINE.values())) == len(TIERS)


def test_prepare_web_model_writes_the_tagline_after_the_name(tmp_path):
    entry = prepare_web_model(
        tiny_onnx(tmp_path), "volley-easy", "아기 고양이", "easy", 900.0, "t", algo="dqn", tagline="한 줄 소개"
    ).entry
    keys = list(entry)
    assert entry["tagline"] == "한 줄 소개"
    assert keys.index("tagline") == keys.index("name") + 1
    # Without one the entry still has the key (the API's tagline is a required string).
    assert (
        prepare_web_model(tiny_onnx(tmp_path), "volley-easy", "n", "easy", None, "t", algo="dqn").entry["tagline"] == ""
    )


@pytest.mark.parametrize("tagline", ["두 줄\n소개", " 앞 공백", "x" * (DISPLAY_TEXT_MAX + 1), 3])
def test_prepare_web_model_refuses_a_tagline_that_is_not_one_line(tmp_path, tagline):
    with pytest.raises(ValueError, match="tagline"):
        prepare_web_model(tiny_onnx(tmp_path), "volley-easy", "n", "easy", None, "t", algo="dqn", tagline=tagline)


def test_tier_models_take_the_tier_taglines(tmp_path):
    chosen = {tier: cal.Trial("m", 0, 0.0, 0.5, 0.5, 1000.0) for tier in TIERS}
    models, _ = cal.tier_models(chosen, {"m": "runs:/x/onnx"}, {"m": tiny_onnx(tmp_path)}, first_champion=True)
    assert {m.model_id: (m.entry["name"], m.entry["tagline"]) for m in models} == cal.tier_texts()


def test_tier_models_take_the_character_key_of_their_difficulty(tmp_path):
    chosen = {tier: cal.Trial("m", 0, 0.0, 0.5, 0.5, 1000.0) for tier in TIERS}
    models, _ = cal.tier_models(chosen, {"m": "runs:/x/onnx"}, {"m": tiny_onnx(tmp_path)}, first_champion=True)
    assert {m.entry["difficulty"]: m.entry["character_key"] for m in models} == CHARACTERS
    for m in models:
        keys = list(m.entry)
        assert keys.index("character_key") == keys.index("tagline") + 1


@pytest.mark.parametrize("difficulty", ["expert", "Easy", "", None])
def test_an_unknown_difficulty_is_refused(tmp_path, difficulty):
    with pytest.raises(ValueError, match="unknown difficulty"):
        character_key(difficulty)
    with pytest.raises(ValueError, match="unknown difficulty"):
        prepare_web_model(tiny_onnx(tmp_path), "volley-easy", "n", difficulty, None, "t", algo="dqn")


def edit_manifest(web, change):
    """Rewrites each entry of a synthetic folder's manifest with `change`, in the tool's format."""
    manifest = {"models": [change(e) for e in read_manifest(web)["models"]]}
    text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    (web / "manifest.json").write_text(text, encoding="utf-8", newline="\n")


def test_web_texts_add_the_character_keys_to_an_older_manifest(tmp_path):
    web = web_with_champion(tmp_path)
    set_web_texts(web, cal.tier_texts())
    full = snapshot(web)
    edit_manifest(web, lambda e: {k: v for k, v in e.items() if k != "character_key"})
    assert all("character_key" not in e for e in entries(web).values())

    assert set(set_web_texts(web, cal.tier_texts())) == set(cal.tier_texts())

    assert {e["difficulty"]: e["character_key"] for e in entries(web).values()} == CHARACTERS
    # Byte for byte the folder the deploys wrote: key order, LF line ends and weights included.
    assert snapshot(web) == full
    assert b"\r" not in full["manifest.json"]


def test_web_texts_refuse_an_entry_of_unknown_difficulty(tmp_path):
    web = web_with_champion(tmp_path)
    edit_manifest(web, lambda e: {**e, "difficulty": "expert"} if e["id"] == "volley-hard" else e)
    before = snapshot(web)
    with pytest.raises(ValueError, match="unknown difficulty 'expert'"):
        set_web_texts(web, cal.tier_texts())
    assert snapshot(web) == before


def test_web_texts_change_only_names_and_taglines(tmp_path):
    web = web_with_champion(tmp_path)
    before_files = snapshot(web)
    before = entries(web)
    champion = champion_identity(*read_champion(web))

    cal.texts_main(["--web-dir", str(web)])

    after = entries(web)
    assert {i: (e["name"], e["tagline"]) for i, e in after.items()} == cal.tier_texts()
    for model_id, entry in after.items():
        rest = {k: v for k, v in entry.items() if k not in ("name", "tagline")}
        assert rest == {k: v for k, v in before[model_id].items() if k not in ("name", "tagline")}
        keys = list(entry)
        assert keys.index("tagline") == keys.index("name") + 1
    files = snapshot(web)
    assert {n: b for n, b in files.items() if n.endswith(".bin")} == {
        n: b for n, b in before_files.items() if n.endswith(".bin")
    }
    assert champion_identity(*read_champion(web)) == champion
    assert not [p.name for p in web.parent.iterdir() if p.name.startswith(f".{web.name}")]

    # Running again changes nothing.
    assert set_web_texts(web, cal.tier_texts()) == []
    assert snapshot(web) == files


def test_web_texts_refuse_an_id_the_manifest_does_not_list(tmp_path):
    web = web_with_champion(tmp_path)
    before = snapshot(web)
    with pytest.raises(ValueError, match="volley-extra: 0 entries"):
        set_web_texts(web, {**cal.tier_texts(), "volley-extra": ("n", "t")})
    assert snapshot(web) == before


def test_web_texts_refuse_a_folder_whose_champion_cannot_be_verified(tmp_path):
    web = web_with_champion(tmp_path)
    (web / "volley-champion.bin").write_bytes(b"broken")
    before = snapshot(web)
    with pytest.raises(ChampionGuardError):
        set_web_texts(web, cal.tier_texts())
    assert snapshot(web) == before


def test_web_texts_wait_for_no_one_holding_the_lock(tmp_path):
    web = web_with_champion(tmp_path)
    before = snapshot(web)
    with web_lock(web), pytest.raises(WebLockError):
        set_web_texts(web, cal.tier_texts())
    assert snapshot(web) == before


def test_the_published_manifest_has_the_tier_texts():
    """apps/web/public/models is written by code: its names, taglines and
    character keys are TIER_WEB / TIER_TAGLINE / CHARACTER_KEYS."""
    published = entries(WEB_MODELS_DIR)
    assert {i: (published[i]["name"], published[i].get("tagline")) for i in cal.tier_texts()} == cal.tier_texts()
    assert {e["difficulty"]: e["character_key"] for e in published.values()} == CHARACTERS
