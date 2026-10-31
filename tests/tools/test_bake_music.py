import json

import pytest

from echo_shift.paths import resource_path
from tools import bake_music
from tools.bake_music import CLEAR_STING, PICKS, entry_for, tempo_of, with_tempo

CODE = "T133 L16 @ENV1{127} Q88 V96 @2 O4G8.F8.E8 [O2A#8>A#R]3"


def baked():
    return json.loads(resource_path("assets", "audio", "music.json").read_text("utf-8"))


def test_with_tempo_rewrites_every_tempo():
    assert with_tempo(CODE, 133, 108) == CODE.replace("T133", "T108")
    assert tempo_of(with_tempo(CODE, 133, 108)) == 108
    assert with_tempo("T120 L8 C T120 D", 120, 112) == "T112 L8 C T112 D"


def test_with_tempo_refuses_a_different_tempo():
    with pytest.raises(ValueError):
        with_tempo(CODE, 120, 108)
    with pytest.raises(ValueError):
        with_tempo("T133 C T90 D", 133, 108)


def test_tempo_of_needs_a_tempo():
    with pytest.raises(ValueError):
        tempo_of("L8 CDE")


def test_entry_keeps_three_channels_and_the_recipe():
    codes = [CODE, CODE, CODE, "T133 L16 @ENV1{127}"]
    entry = entry_for({**PICKS["title"]}, codes, "2.9.9")
    assert entry["mml"] == [with_tempo(CODE, 133, 108)] * 3
    assert entry["loop"] is True and "layer_group" not in entry
    assert entry["source"] == {
        "preset": 0,
        "transp": 0,
        "instr": 0,
        "seed": 1,
        "pyxel_version": "2.9.9",
    }


def test_music_json_matches_the_picks_table():
    tracks = baked()
    assert tracks.keys() == PICKS.keys() | {"clear_sting"}
    for name, pick in PICKS.items():
        entry = tracks[name]
        source = entry["source"]
        keys = ("preset", "transp", "instr", "seed")
        assert tuple(source[key] for key in keys) == pick["params"], name
        assert source["pyxel_version"] == bake_music.PYXEL_VERSION
        assert entry["loop"] is pick["loop"]
        assert entry.get("layer_group") == pick.get("layer_group")
        assert len(entry["mml"]) == 3
        wanted = pick["tempo"][1] if "tempo" in pick else None
        for code in entry["mml"]:
            assert wanted is None or tempo_of(code) == wanted, name
    assert tracks["clear_sting"]["mml"] == CLEAR_STING["mml"]
    assert tracks["clear_sting"]["loop"] is False


def test_calm_and_replay_share_one_tempo():
    tracks = baked()
    tempos = {
        tempo_of(code)
        for name in ("play_calm", "play_replay")
        for code in tracks[name]["mml"]
    }
    assert tempos == {104}
