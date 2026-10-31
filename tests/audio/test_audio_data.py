"""The baked audio data parses, loads with Sound.mml() and respects the channels."""

import json

import pytest
import pyxel

from echo_shift.paths import resource_path
from tools.bake_music import tempo_of

REQUIRED_SFX = (
    "move",
    "wait",
    "move_1",
    "move_2",
    "wait_1",
    "wait_2",
    "reject",
    "power_on",
    "power_off",
    "over_budget",
    "record_start",
    "record_tick",
    "commit",
    "launch",
    "echo_expire",
    "pad_on",
    "pad_off",
    "gate_open",
    "gate_close",
    "elevator_start",
    "fail",
    "clear",
    "ui_hover",
    "ui_select",
    "dialogue",
    "undo",
    "pickup",
    "zap",
)
MUSIC_IDS = {"title", "play_calm", "play_replay", "clear_sting", "final"}
SOURCE_KEYS = {"preset", "transp", "instr", "seed", "pyxel_version"}
GENERATOR_KEYS = ("preset", "transp", "instr", "seed")


def read(name):
    return json.loads(resource_path("assets", "audio", name).read_text("utf-8"))


def loads(code):
    sound = pyxel.Sound()
    sound.mml(code)
    return sound


def music_problems(tracks):
    """Everything wrong with a music table, as readable strings."""
    problems = []
    for name, entry in tracks.items():
        codes = entry.get("mml")
        if name not in MUSIC_IDS:
            problems.append(f"{name}: unknown track id")
        if not isinstance(codes, list) or not 1 <= len(codes) <= 3:
            problems.append(f"{name}: music uses channels 0-2, so 1-3 mml strings")
            continue
        for code in codes:
            try:
                loads(code)
            except Exception as error:  # noqa: BLE001
                problems.append(f"{name}: {error}")
        if not isinstance(entry.get("loop"), bool):
            problems.append(f"{name}: loop must be true or false")
        group = entry.get("layer_group")
        if group is not None and not (isinstance(group, str) and group):
            problems.append(f"{name}: layer_group must be a non-empty string")
        problems.extend(source_problems(name, entry.get("source")))
    return problems


def source_problems(name, source):
    """A generated track records its parameters; a hand-written one records nulls."""
    if not isinstance(source, dict) or not SOURCE_KEYS <= source.keys():
        return [f"{name}: source must record {sorted(SOURCE_KEYS)}"]
    if not isinstance(source["pyxel_version"], str) or not source["pyxel_version"]:
        return [f"{name}: source needs the pyxel_version it was baked on"]
    values = [source[key] for key in GENERATOR_KEYS]
    if source.get("hand_written") is True:
        ok = all(value is None for value in values)
    else:
        ok = all(isinstance(value, int) for value in values)
    return [] if ok else [f"{name}: source parameters do not match hand_written"]


def test_sfx_has_every_listed_effect_and_loads():
    sfx = read("sfx.json")
    assert set(REQUIRED_SFX) <= sfx.keys()
    for name, code in sfx.items():
        assert isinstance(code, str), name
        seconds = loads(code).total_sec()
        assert seconds is not None and 0 < seconds <= 1.1, name


def test_sfx_stay_short():
    sfx = read("sfx.json")
    long = {"fail", "clear"}
    for name, code in sfx.items():
        limit = 1.1 if name in long else 0.5
        assert loads(code).total_sec() <= limit, name


def test_music_entries_are_valid():
    assert music_problems(read("music.json")) == []


def seconds(entry):
    return [loads(code).total_sec() for code in entry["mml"]]


def test_every_music_track_is_baked():
    assert read("music.json").keys() == MUSIC_IDS


def test_clear_sting_is_a_short_phrase_that_does_not_loop():
    sting = read("music.json")["clear_sting"]
    assert sting["loop"] is False
    assert sting["source"]["hand_written"] is True
    assert all(2 <= length <= 4 for length in seconds(sting))


def test_calm_and_replay_are_layers_of_one_piece():
    tracks = read("music.json")
    calm, replay = tracks["play_calm"], tracks["play_replay"]
    assert calm["layer_group"] == replay["layer_group"]
    assert [tempo_of(code) for code in calm["mml"]] == [
        tempo_of(code) for code in replay["mml"]
    ]
    # The melody and bass are the same in both, so a position carries over.
    assert seconds(calm)[:2] == seconds(replay)[:2]
    assert len(set(seconds(replay))) == 1


def test_only_layers_share_a_group():
    groups = [t.get("layer_group") for t in read("music.json").values()]
    assert sorted(g for g in groups if g) == ["play", "play"]


GOOD = {
    "mml": ["T100 L8 CDE", "T100 L8 EFG"],
    "loop": True,
    "source": {
        "preset": 0,
        "transp": 0,
        "instr": 0,
        "seed": 1,
        "pyxel_version": "2.9.9",
    },
}
HAND_WRITTEN = {
    "preset": None,
    "transp": None,
    "instr": None,
    "seed": None,
    "pyxel_version": "2.9.9",
    "hand_written": True,
}


@pytest.mark.parametrize(
    "change",
    [
        {"mml": ["C"] * 4},
        {"mml": []},
        {"mml": ["ZZZ("]},
        {"loop": "yes"},
        {"source": {"preset": 0}},
        {"source": None},
        {"layer_group": 3},
        {"layer_group": ""},
        {"source": {**GOOD["source"], "pyxel_version": None}},
        {"source": {**GOOD["source"], "seed": None}},
        {"source": {**HAND_WRITTEN, "seed": 1}},
    ],
)
def test_music_check_rejects_bad_entries(change):
    assert music_problems({"title": {**GOOD, **change}})


def test_music_check_accepts_a_good_entry_and_rejects_unknown_ids():
    assert music_problems({"title": GOOD}) == []
    assert music_problems({"menu": GOOD})
    assert music_problems({"title": {**GOOD, "layer_group": "play"}}) == []
    assert music_problems({"title": {**GOOD, "source": HAND_WRITTEN}}) == []
