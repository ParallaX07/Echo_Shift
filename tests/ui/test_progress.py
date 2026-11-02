import json
import logging
import shutil
from pathlib import Path

import pytest

from echo_shift.ui import progress

SAVES = Path(__file__).parent / "fixtures" / "saves"


@pytest.fixture(autouse=True)
def fresh_warning(monkeypatch):
    monkeypatch.setattr(progress, "_warned", False)


@pytest.fixture
def save(tmp_path):
    def write(text):
        (tmp_path / "progress.json").write_text(text)
        return progress.load(3, tmp_path)

    return write


def test_missing_save_gives_defaults(tmp_path):
    assert progress.load(3, tmp_path) == progress.Progress()
    defaults = progress.Progress()
    assert defaults.version == 2 and defaults.unlocked == 1 and defaults.goals == {}
    assert defaults.settings == progress.Settings(7, 7, False, False, False)


def test_round_trip_keeps_everything_and_writes_the_version(tmp_path):
    saved = progress.Progress(
        unlocked=3,
        goals={"1": {"turns": True, "recorded": False}},
        settings=progress.Settings(3, 0, True, True, True, True, "large"),
        bindings={"wait": ["KEY_X"]},
    )
    progress.save(saved, tmp_path)
    assert json.loads((tmp_path / "progress.json").read_text()) == {
        "unlocked": 3,
        "goals": {"1": {"turns": True, "recorded": False}},
        "settings": {
            "music_volume": 3,
            "sfx_volume": 0,
            "mute": True,
            "reduced_motion": True,
            "crt": True,
            "reduce_flashing": True,
            "text_size": "large",
        },
        "bindings": {"wait": ["KEY_X"]},
        "version": 2,
    }
    assert progress.load(3, tmp_path) == saved


def test_bindings_load_leniently_and_older_saves_lack_them(save):
    assert progress.Progress().bindings == {}
    assert save(json.dumps({"unlocked": 2})).bindings == {}
    good = {"wait": ["KEY_X"], "undo": ["KEY_U", "KEY_BACKSPACE"]}
    assert save(json.dumps({"bindings": good})).bindings == good
    mixed = {
        "wait": ["KEY_X"],
        "teleport": ["KEY_Q"],  # no such action
        "hint": ["KEY_NOPE"],  # no such key
        "mute": ["KEY_F11"],  # fixed key
        "retry": "KEY_V",  # wrong shape
        "guide": ["KEY_W"],  # menus use W
    }
    loaded = save(json.dumps({"unlocked": 2, "bindings": mixed}))
    assert loaded.bindings == {"wait": ["KEY_X"]} and loaded.unlocked == 2
    for junk in ([], "x", 3, None, {"wait": 7}):
        assert save(json.dumps({"bindings": junk})).bindings == {}
    clash = {"wait": ["KEY_X"], "undo": ["KEY_X"]}
    assert save(json.dumps({"bindings": clash})).bindings == {}


def test_text_size_defaults_to_normal_and_rejects_anything_else(save):
    assert progress.Settings().text_size == "normal"
    for given in ("small", "normal", "large"):
        loaded = save(json.dumps({"settings": {"text_size": given}}))
        assert loaded.settings.text_size == given
    for bad in ("huge", "Large", 2, None, True, ["small"]):
        loaded = save(json.dumps({"settings": {"text_size": bad, "mute": True}}))
        assert loaded.settings.text_size == "normal" and loaded.settings.mute
    assert save(json.dumps({"settings": {"mute": True}})).settings.text_size == "normal"


def test_reduce_flashing_is_its_own_saved_setting_and_older_saves_lack_it(save):
    assert progress.Settings().reduce_flashing is False
    loaded = save(json.dumps({"settings": {"reduced_motion": True}}))
    assert loaded.settings.reduced_motion and not loaded.settings.reduce_flashing
    loaded = save(json.dumps({"settings": {"reduce_flashing": True}}))
    assert loaded.settings.reduce_flashing and not loaded.settings.reduced_motion
    loaded = save(json.dumps({"settings": {"reduce_flashing": "yes"}}))
    assert not loaded.settings.reduce_flashing


def test_save_creates_the_directory_and_leaves_no_temp_file(tmp_path):
    target = tmp_path / "nested" / "data"
    progress.save(progress.Progress(unlocked=2), target)
    assert [p.name for p in target.iterdir()] == ["progress.json"]
    progress.save(progress.Progress(unlocked=3), target)
    assert progress.load(3, target).unlocked == 3
    assert sorted(p.name for p in target.iterdir()) == [
        "progress.bak.json",
        "progress.json",
    ]


def test_failed_write_keeps_the_old_save_and_cleans_up(tmp_path, monkeypatch):
    progress.save(progress.Progress(unlocked=2), tmp_path)

    def boom(*args):
        raise OSError("disk full")

    monkeypatch.setattr(progress.os, "replace", boom)
    with pytest.raises(OSError):
        progress.save(progress.Progress(unlocked=3), tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["progress.json"]
    assert progress.load(3, tmp_path).unlocked == 2


def test_old_format_save_keeps_unlocks_and_defaults_the_rest(save):
    loaded = save('{"unlocked": 2}')
    assert loaded.unlocked == 2
    assert loaded.goals == {} and loaded.settings == progress.Settings()
    assert loaded.version == 2


@pytest.mark.parametrize("text", ["", "{", "not json", "[]", "null", "7", '"x"'])
def test_unreadable_file_is_set_aside_not_overwritten(tmp_path, save, text):
    assert save(text) == progress.Progress()
    assert not (tmp_path / "progress.json").exists()
    (kept,) = tmp_path.glob("progress.corrupt-*.json")
    assert kept.read_text() == text
    progress.save(progress.Progress(unlocked=2), tmp_path)
    assert kept.read_text() == text  # a later save leaves the evidence alone


def test_non_utf8_file_is_set_aside(tmp_path):
    (tmp_path / "progress.json").write_bytes(b"\xff\xfe{")
    assert progress.load(3, tmp_path) == progress.Progress()
    (kept,) = tmp_path.glob("progress.corrupt-*.json")
    assert kept.read_bytes() == b"\xff\xfe{"


def test_truncated_save_is_set_aside_and_logged_once(tmp_path, caplog):
    progress.save(progress.Progress(unlocked=3), tmp_path)
    good = (tmp_path / "progress.json").read_text()
    (tmp_path / "progress.json").write_text(good[:20])
    with caplog.at_level(logging.WARNING, logger=progress.logger.name):
        assert progress.load(3, tmp_path) == progress.Progress()
        (tmp_path / "progress.json").write_text(good[:10])
        progress.load(3, tmp_path)
    assert len(caplog.records) == 1
    assert "progress.corrupt-" in caplog.records[0].getMessage()
    assert len(list(tmp_path.glob("progress.corrupt-*.json"))) == 2


def test_set_aside_names_never_collide(tmp_path, monkeypatch):
    monkeypatch.setattr(progress.time, "strftime", lambda fmt: "20260102-030405")
    for _ in range(3):
        (tmp_path / "progress.json").write_text("{")
        progress.load(3, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "progress.corrupt-20260102-030405-2.json",
        "progress.corrupt-20260102-030405-3.json",
        "progress.corrupt-20260102-030405.json",
    ]


def test_missing_file_is_silent_and_renames_nothing(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger=progress.logger.name):
        assert progress.load(3, tmp_path) == progress.Progress()
    assert not caplog.records and list(tmp_path.iterdir()) == []


def test_future_version_is_set_aside_with_its_fields_intact(tmp_path, save):
    future = json.dumps({"unlocked": 3, "version": progress.VERSION + 1, "new": [1]})
    assert save(future) == progress.Progress()
    (kept,) = tmp_path.glob("progress.corrupt-*.json")
    assert json.loads(kept.read_text())["new"] == [1]


def test_wrong_typed_fields_fall_back_per_field_and_are_not_set_aside(tmp_path, save):
    loaded = save(
        json.dumps(
            {"unlocked": 2, "goals": "x", "settings": {"mute": "yes", "crt": True}}
        )
    )
    assert loaded.unlocked == 2 and loaded.goals == {}
    assert loaded.settings == progress.Settings(crt=True)
    assert [p.name for p in tmp_path.iterdir()] == ["progress.json"]
    assert save('{"unlocked": "2", "goals": 1, "settings": 1}') == progress.Progress()
    assert [p.name for p in tmp_path.iterdir()] == ["progress.json"]


def test_save_keeps_the_previous_good_file_as_backup(tmp_path):
    progress.save(progress.Progress(unlocked=1), tmp_path)
    assert not (tmp_path / "progress.bak.json").exists()
    progress.save(progress.Progress(unlocked=2), tmp_path)
    progress.save(progress.Progress(unlocked=3), tmp_path)
    assert json.loads((tmp_path / "progress.bak.json").read_text())["unlocked"] == 2
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "progress.bak.json",
        "progress.json",
    ]


def test_save_never_backs_up_a_corrupt_file_over_the_good_backup(tmp_path):
    progress.save(progress.Progress(unlocked=1), tmp_path)
    progress.save(progress.Progress(unlocked=2), tmp_path)
    (tmp_path / "progress.json").write_text("{")
    progress.save(progress.Progress(unlocked=3), tmp_path)
    assert json.loads((tmp_path / "progress.bak.json").read_text())["unlocked"] == 1
    (aside,) = tmp_path.glob("progress.corrupt-*.json")
    assert aside.read_text() == "{"
    assert progress.load(3, tmp_path).unlocked == 3


def lock_reads(monkeypatch, name):
    """Reading the named file fails like a file briefly held by a scanner."""
    real = Path.read_text

    def read_text(self, *args, **kwargs):
        if self.name == name:
            raise PermissionError("locked")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)


def test_a_locked_save_is_skipped_not_set_aside_and_the_backup_loads(
    tmp_path, monkeypatch
):
    progress.save(progress.Progress(unlocked=2), tmp_path)
    progress.save(progress.Progress(unlocked=3), tmp_path)
    lock_reads(monkeypatch, "progress.json")
    assert progress.load(3, tmp_path).unlocked == 2
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "progress.bak.json",
        "progress.json",
    ]
    (tmp_path / "progress.bak.json").unlink()  # no backup either: defaults, no renames
    assert progress.load(3, tmp_path) == progress.Progress()
    assert [p.name for p in tmp_path.iterdir()] == ["progress.json"]
    assert json.loads((tmp_path / "progress.json").read_bytes())["unlocked"] == 3


def test_a_failed_set_aside_aborts_the_save_and_keeps_the_unreadable_file(
    tmp_path, monkeypatch
):
    (tmp_path / "progress.json").write_text("{")
    monkeypatch.setattr(progress.os, "replace", fail_replace)
    with pytest.raises(OSError):
        progress.save(progress.Progress(unlocked=3), tmp_path)
    assert (tmp_path / "progress.json").read_text() == "{"
    assert [p.name for p in tmp_path.iterdir()] == ["progress.json"]


def fail_replace(*args, **kwargs):
    raise PermissionError("held")


def test_load_falls_back_to_the_backup_before_defaults(tmp_path):
    progress.save(progress.Progress(unlocked=2), tmp_path)
    progress.save(progress.Progress(unlocked=3), tmp_path)
    (tmp_path / "progress.json").write_text('{"unlocked": ')
    assert progress.load(3, tmp_path).unlocked == 2
    assert len(list(tmp_path.glob("progress.corrupt-*.json"))) == 1
    assert not (tmp_path / "progress.json").exists()  # a missing one also falls back
    assert progress.load(3, tmp_path).unlocked == 2


def test_unreadable_backup_is_left_in_place_and_defaults_load(tmp_path):
    (tmp_path / "progress.json").write_text("{")
    (tmp_path / "progress.bak.json").write_text("[")
    assert progress.load(3, tmp_path) == progress.Progress()
    assert (tmp_path / "progress.bak.json").read_text() == "["
    assert len(list(tmp_path.glob("progress.corrupt-*.json"))) == 1


def test_save_syncs_the_file_before_replacing(tmp_path, monkeypatch):
    order = []
    real_replace = progress.os.replace
    monkeypatch.setattr(progress.os, "fsync", lambda fd: order.append("fsync"))
    monkeypatch.setattr(
        progress.os, "replace", lambda *a: (order.append("replace"), real_replace(*a))
    )
    progress.save(progress.Progress(unlocked=2), tmp_path)
    assert order == ["fsync", "replace"]


def test_failed_write_before_the_swap_leaves_the_save_and_backup(tmp_path, monkeypatch):
    progress.save(progress.Progress(unlocked=2), tmp_path)
    progress.save(progress.Progress(unlocked=3), tmp_path)

    def boom(fd):
        raise OSError("disk full")

    monkeypatch.setattr(progress.os, "fsync", boom)
    with pytest.raises(OSError):
        progress.save(progress.Progress(unlocked=3), tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "progress.bak.json",
        "progress.json",
    ]
    assert progress.load(3, tmp_path).unlocked == 3


EXPECTED = {
    "unversioned": progress.Progress(unlocked=2),
    "v2": progress.Progress(
        unlocked=3,
        goals={
            "1": {"turns": True, "recorded": False},
            "2": {"turns": True, "recorded": True},
        },
        settings=progress.Settings(3, 0, True, True, False),
    ),
}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_saved_files_from_older_builds_still_load(tmp_path, name):
    shutil.copy(SAVES / f"{name}.json", tmp_path / "progress.json")
    assert progress.load(3, tmp_path) == EXPECTED[name]
    assert [p.name for p in tmp_path.iterdir()] == ["progress.json"]


def test_every_version_has_a_fixture_and_an_expectation():
    for version in range(2, progress.VERSION + 1):
        assert (SAVES / f"v{version}.json").is_file(), f"add fixture v{version}.json"
        assert f"v{version}" in EXPECTED
    assert (SAVES / "unversioned.json").is_file()
    assert {p.stem for p in SAVES.glob("*.json")} == set(EXPECTED)


@pytest.mark.parametrize(
    "unlocked,expected",
    [(99, 3), (0, 1), (-4, 1), (True, 1), ("2", 1), (2.5, 1), (None, 1), (3, 3)],
)
def test_unlocked_is_validated_and_clamped(save, unlocked, expected):
    assert save(json.dumps({"unlocked": unlocked})).unlocked == expected


def test_partly_corrupt_save_never_wipes_valid_unlocks(save):
    loaded = save(
        json.dumps({"unlocked": 2, "goals": [1], "settings": "loud", "version": "x"})
    )
    assert loaded.unlocked == 2
    assert loaded.goals == {} and loaded.settings == progress.Settings()


def test_each_settings_field_is_validated_on_its_own(save):
    loaded = save(
        json.dumps(
            {
                "unlocked": 2,
                "settings": {
                    "music_volume": 9,
                    "sfx_volume": 4,
                    "mute": "yes",
                    "reduced_motion": True,
                    "crt": 1,
                },
            }
        )
    )
    assert loaded.settings == progress.Settings(7, 4, False, True, False)
    loaded = save(
        json.dumps({"settings": {"music_volume": -1, "sfx_volume": True, "mute": True}})
    )
    assert loaded.settings == progress.Settings(7, 7, True, False, False)


def test_each_goal_entry_is_validated_on_its_own(save):
    loaded = save(
        json.dumps(
            {
                "goals": {
                    "1": {"turns": True, "recorded": True},
                    "2": {"turns": 1},
                    "x": {"turns": True},
                    "0": {"turns": True},
                    "3": "done",
                    "²": {"turns": True},
                }
            }
        )
    )
    assert loaded.goals == {
        "1": {"turns": True, "recorded": True},
        "2": {"turns": False, "recorded": False},
    }


def test_mute_round_trips_through_the_app_settings(player):
    game = player.game
    assert not game.muted
    player.press("M")
    assert game.muted
    assert progress.load(3, player.directory).settings.mute
    player.press("M")
    assert not progress.load(3, player.directory).settings.mute


def test_unlocking_keeps_goals_and_settings(player):
    progress.save(
        progress.Progress(
            goals={"1": {"turns": True, "recorded": True}},
            settings=progress.Settings(2, 5, True, False, True),
        ),
        player.directory,
    )
    from echo_shift.ui import app

    reloaded = app.Game()
    assert reloaded.muted
    reloaded.level = 1
    reloaded.unlock_next()
    saved = progress.load(3, player.directory)
    assert saved.unlocked == 2
    assert saved.goals == {"1": {"turns": True, "recorded": True}}
    assert saved.settings == progress.Settings(2, 5, True, False, True)


def test_record_goals_notes_a_clear_and_only_ever_upgrades():
    state = progress.Progress()
    assert not progress.cleared(state, 1)
    assert progress.record_goals(state, 1, turns=False, recorded=False) is True
    assert progress.cleared(state, 1)  # a goals entry means the chamber was cleared
    assert state.goals["1"] == {"turns": False, "recorded": False}
    assert progress.record_goals(state, 1, turns=True, recorded=False) is True
    assert progress.record_goals(state, 1, turns=False, recorded=True) is True
    assert state.goals["1"] == {"turns": True, "recorded": True}
    assert progress.record_goals(state, 1, turns=False, recorded=False) is False
    assert state.goals["1"] == {"turns": True, "recorded": True}


def test_goals_do_not_change_what_is_unlocked(tmp_path):
    state = progress.Progress(unlocked=1)
    progress.record_goals(state, 1, turns=True, recorded=True)
    assert state.unlocked == 1
    progress.save(state, tmp_path)
    assert progress.load(3, tmp_path).unlocked == 1
    assert progress.cleared(progress.Progress(unlocked=3), 2)


def test_a_failing_disk_never_crashes_the_game_and_logs_once(
    player, monkeypatch, caplog
):
    def boom(*args):
        raise OSError("read-only disk")

    monkeypatch.setattr(progress, "save", boom)
    with caplog.at_level(logging.WARNING):
        player.press("M")
        player.press("M")
    assert not player.game.muted
    assert len([r for r in caplog.records if "save progress" in r.getMessage()]) == 1
