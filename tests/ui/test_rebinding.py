"""Key rebinding: the live table, conflicts, saving and the Controls page."""

import pytest
import pyxel

from echo_shift.engine.model import Phase
from echo_shift.ui import app, controls, guide, progress

ALL_KEYS = controls.BINDABLE_KEYS


def clashes():
    """Pairs of actions that share a key in a context where both are active."""
    return controls._conflicts(controls.BINDINGS)


def holders(key):
    return [i for i in controls.BINDINGS if key in controls.key_names(i)]


# ---- the table -----------------------------------------------------------------


def test_the_live_table_starts_as_the_defaults_and_they_never_clash():
    assert controls.BINDINGS == controls.DEFAULTS
    assert controls.overrides() == {}
    assert controls._conflicts(controls.DEFAULTS) == []
    assert set(controls.REBINDABLE) <= set(controls.DEFAULTS)
    for action_id in controls.REBINDABLE:
        assert controls.key_names(action_id), action_id


def test_every_bindable_key_is_a_real_pyxel_key_with_a_cap():
    assert all(hasattr(pyxel, name) for name in ALL_KEYS)
    assert len(set(ALL_KEYS)) == len(ALL_KEYS)
    assert all(controls.key_cap(name) for name in ALL_KEYS)
    assert controls.key_cap("KEY_RETURN") == "Enter"
    assert controls.key_cap("KEY_F5") == "F5" and controls.key_cap("KEY_UP") == "Up"
    assert controls.key_cap("KEY_LEFTBRACKET") == "["
    assert {"KEY_ESCAPE", "KEY_F11"} <= set(ALL_KEYS)


def test_rebinding_changes_the_key_and_every_label_follows():
    result = controls.rebind("wait", "KEY_X")
    assert (result.status, result.changed) == ("applied", True)
    assert controls.key_names("wait") == ("KEY_X",) and controls.cap("wait") == "X"
    assert controls.key_text("wait") == "X"
    assert controls.resolve("Tap {key:wait} to pass; {label:wait}.") == (
        "Tap X to pass; Wait."
    )
    lines = controls.controls_lines(3)
    assert "X: Wait one turn" in lines
    assert not any(line.startswith("Space:") for line in lines)
    assert controls.message(result) == "X now on Wait"
    assert controls.BINDINGS["wait"].label == "Wait"


def test_the_bottom_bar_and_legend_show_the_new_key(player):
    game = player.game
    game.open_level(3)
    player.press("F")
    controls.rebind("echo", "KEY_J")
    assert controls.find(game.play_actions(), "echo").key == "J"
    assert game.play_prompt(("echo",)).startswith("J ")
    controls.rebind("wait", "KEY_X")
    assert controls.find(game.bar_actions(), "wait").key == "X"
    page = guide.page_lines("controls", game.state, level=3)
    assert "X: Wait one turn" in page and "J: Record at the hub" in " ".join(page)
    player.drawn.clear()
    game.draw()
    assert "X" in player.drawn and "Space" not in player.drawn


def test_a_move_changes_its_letter_and_keeps_the_arrow():
    controls.rebind("move_up", "KEY_I")
    assert controls.BINDINGS["move_up"].keys == ("KEY_I", "KEY_UP")
    assert controls.key_text("move_up") == "I or Up"
    assert controls.resolve("{key:move}") == "IASD or the arrow keys"
    for letter, action in zip("IJKL", controls.MOVE_IDS, strict=True):
        assert controls.rebind(action, f"KEY_{letter}").changed
    assert controls.resolve("{key:move}") == "IKJL or the arrow keys"
    for action in controls.MOVE_IDS:
        assert controls.DEFAULTS[action].keys[-1] in controls.key_names(action)
    assert controls.rebind("wait", "KEY_UP").status == "refused"


def test_pause_keeps_escape_when_its_other_key_moves():
    assert controls.rebind("pause", "KEY_X").changed
    assert controls.BINDINGS["pause"].keys == ("KEY_ESCAPE", "KEY_X")
    assert controls.cap("pause") == "Esc"
    assert controls.key_caps("pause") == ["Esc", "X"]


def test_a_taken_key_swaps_with_its_holder():
    result = controls.rebind("wait", "KEY_RETURN")  # the echo key's
    assert result.status == "swapped" and result.other == "echo"
    assert controls.key_names("wait") == ("KEY_RETURN",)
    assert "KEY_SPACE" in controls.key_names("echo")
    assert "KEY_RETURN" not in controls.key_names("echo")
    assert "KEY_F" in controls.key_names("echo")  # its other key stays
    assert controls.message(result) == "Enter now on Wait; Echo took Space"
    assert clashes() == []
    assert holders("KEY_SPACE") == ["echo", "confirm", "toggle"]


def test_a_hidden_alias_swaps_too():
    result = controls.rebind("retry", "KEY_Q")
    assert result.status == "swapped" and result.other == "echo"
    assert "KEY_R" in controls.key_names("echo")
    assert "KEY_Q" not in controls.key_names("echo")


@pytest.mark.parametrize(
    "action,key",
    [
        ("wait", "KEY_F11"),
        ("wait", "KEY_ESCAPE"),
        ("wait", "KEY_LALT"),  # not a bindable key
        ("wait", "KEY_NOPE"),
        ("fullscreen", "KEY_X"),  # not rebindable
        ("confirm", "KEY_X"),
        ("wait", "KEY_UP"),  # a move's arrow
        ("undo", "KEY_W"),  # menus use it
        ("undo", "KEY_E"),  # closes the console
        ("retry", "KEY_L"),  # chamber select in the pause menu
        ("guide", "KEY_F"),  # plays freely on the lesson card
        ("mute", "KEY_RETURN"),  # confirms on the title
        ("restart", "KEY_SPACE"),  # swap would put C where Enter and Space act
    ],
)
def test_fixed_unusable_and_clashing_keys_are_refused_and_nothing_changes(action, key):
    result = controls.rebind(action, key)
    assert result.status == "refused" and result.reason and not result.changed
    assert controls.BINDINGS == controls.DEFAULTS and controls.overrides() == {}


def test_refusal_explains_itself_in_player_words():
    assert controls.rebind("wait", "KEY_F11").reason == "F11 is reserved"
    assert controls.rebind("undo", "KEY_W").reason == (
        "W is reserved for menu navigation"
    )
    assert controls.rebind("wait", "KEY_UP").reason == "Up is reserved for move up"
    assert controls.rebind("move_up", "KEY_UP").reason == "Up always moves this way"
    assert controls.rebind("restart", "KEY_SPACE").reason == (
        "Space is reserved for confirming"
    )
    assert (
        controls.rebind("wait", "KEY_C").reason == "Space cannot go on Restart chamber"
    )
    assert controls.rebind("wait", "KEY_LALT").reason == "That key cannot be used"


def test_no_two_actions_share_a_key_after_any_rebinding_sequence():
    for action in controls.REBINDABLE:
        for key in ALL_KEYS:
            controls.rebind(action, key)
            assert clashes() == [], (action, key)
            for ids in controls.ACTIVE.values():
                seen: dict[str, str] = {}
                for i in ids:
                    for k in controls.key_names(i):
                        if k not in controls.FIXED_KEYS:
                            assert seen.setdefault(k, i) == i, (action, key, k)
            for i in controls.REBINDABLE:
                assert controls.key_names(i), (action, key, i)
            assert "KEY_ESCAPE" in controls.key_names("pause")
            assert "KEY_ESCAPE" in controls.key_names("close")
            assert controls.key_names("fullscreen") == ("KEY_F11",)
            assert holders("KEY_F11") == ["fullscreen"]
        controls.reset_bindings()


def test_reset_restores_every_default():
    controls.rebind("wait", "KEY_X")
    controls.rebind("move_up", "KEY_I")
    controls.rebind("echo", "KEY_J")
    assert controls.BINDINGS != controls.DEFAULTS
    controls.reset_bindings()
    assert controls.BINDINGS == controls.DEFAULTS and controls.overrides() == {}
    assert controls.cap("wait") == "Space"


def test_overrides_round_trip_and_bad_ones_are_dropped():
    controls.rebind("wait", "KEY_RETURN")
    controls.rebind("move_left", "KEY_J")
    saved = controls.overrides()
    live = dict(controls.BINDINGS)
    controls.reset_bindings()
    assert controls.apply_overrides({k: list(v) for k, v in saved.items()}) == saved
    assert controls.BINDINGS == live
    assert controls.apply_overrides({}) == {} and controls.BINDINGS == controls.DEFAULTS
    bad = {
        "teleport": ["KEY_X"],
        "wait": ["KEY_NOPE"],
        "undo": ["KEY_F11"],
        "retry": ["KEY_V", "KEY_V"],
        "hint": [],
        "mute": "KEY_U",
        "guide": ["KEY_UP"],
        "echo": ["KEY_J"],
    }
    assert controls.apply_overrides(bad) == {"echo": ("KEY_J",)}
    for junk in (None, [], "x", 4):
        assert controls.apply_overrides(junk) == {}
    assert controls.BINDINGS == controls.DEFAULTS


def test_a_saved_set_that_puts_two_actions_on_one_key_is_dropped():
    assert controls.apply_overrides({"wait": ["KEY_X"], "undo": ["KEY_X"]}) == {}
    assert controls.apply_overrides({"wait": ["KEY_RETURN"]}) == {}  # echo still has it
    both = {"wait": ["KEY_RETURN"], "echo": ["KEY_SPACE"]}
    assert controls.apply_overrides(both) == {
        "wait": ("KEY_RETURN",),
        "echo": ("KEY_SPACE",),
    }
    assert clashes() == []


# ---- the running app -----------------------------------------------------------------


def started(player):
    """Chamber 3 in free play, standing on the hub."""
    game = player.game
    game.open_level(3)
    player.press("F")
    return game


def test_the_new_key_acts_and_the_old_one_does_not(player):
    game = started(player)
    controls.rebind("echo", "KEY_J")
    player.press("RETURN")
    player.press("F")
    player.press("Q")
    assert game.state.phase is Phase.PREPARE
    player.press("J")
    assert game.state.phase is Phase.RECORDING
    controls.rebind("wait", "KEY_X")
    turns = len(game.state.recording)
    player.press("SPACE")
    assert len(game.state.recording) == turns
    player.press("X")
    assert len(game.state.recording) == turns + 1


def test_a_rebound_move_walks_and_the_arrow_still_does(player):
    game = player.game

    def after(key):
        started(player)
        start = game.state.player
        player.press(key)
        return start, game.state.player

    moved = 0
    for action, arrow in zip(
        controls.MOVE_IDS, ("UP", "DOWN", "LEFT", "RIGHT"), strict=True
    ):
        default = controls.DEFAULTS[action].cap
        controls.rebind(action, "KEY_" + "IJKL"[controls.MOVE_IDS.index(action)])
        letter = controls.cap(action)
        start, by_arrow = after(arrow)
        assert after(letter) == (start, by_arrow)
        assert after(default) == (start, start)
        moved += by_arrow != start
    assert moved


def test_escape_and_f11_survive_rebinding(player):
    game = started(player)
    for action in controls.REBINDABLE:
        controls.rebind(action, "KEY_Y")
    player.press("ESCAPE")
    assert game.paused
    player.press("ESCAPE")
    assert not game.paused
    player.pressed.add(player.fake.KEY_F11)
    assert game.pressed("fullscreen")
    assert holders("KEY_F11") == ["fullscreen"]


def open_controls(player, size=(1920, 1080)):
    game = started(player)
    game.layout = game.fit_layout(*size)
    game.paused = True
    game.settings_open = True
    game.settings_index = app.SETTINGS_ITEMS.index("controls")
    player.press("RETURN")
    assert game.controls_open
    return game


def select(game, row):
    game.controls_index = app.CONTROLS_ROWS.index(row)


def text_of(player):
    player.drawn.clear()
    player.game.draw()
    return " | ".join(player.drawn)


def test_the_controls_row_sits_before_back_in_settings(player):
    assert app.SETTINGS_ITEMS[-2:] == ("controls", "close")
    game = started(player)
    game.paused = True
    game.settings_open = True
    assert "Controls" in text_of(player)
    assert not game.controls_open


def test_the_page_lists_every_rebindable_action_with_its_keys(player):
    game = open_controls(player)
    shown = text_of(player)
    for action in controls.REBINDABLE:
        assert controls.BINDINGS[action].label in shown
    assert "Reset to defaults" in shown and "Back" in shown
    drawn = shown.split(" | ")
    assert "W / Up" in drawn and "Space" in drawn and "Enter / F" in drawn
    assert game.capture is None


def test_choosing_an_action_waits_for_a_key_and_saves_it(player):
    game = open_controls(player)
    select(game, "wait")
    player.press("RETURN")
    assert game.capture == "wait"
    assert "Press a key" in text_of(player)
    player.press("X")
    assert game.capture is None
    assert controls.key_names("wait") == ("KEY_X",)
    assert game.rebind_note == "X now on Wait"
    assert game.progress.bindings == {"wait": ["KEY_X"]}
    assert progress.load(3).bindings == {"wait": ["KEY_X"]}
    assert "X" in text_of(player).split(" | ")


def test_capture_takes_any_key_without_triggering_it(player):
    game = open_controls(player)
    select(game, "hint")
    player.press("RETURN")
    player.press("M")  # mute's own key must not mute while capturing
    assert not game.progress.settings.mute
    assert game.capture is None and game.controls_open
    assert controls.key_names("hint") == ("KEY_M",)
    assert controls.key_names("mute") == ("KEY_H",)


def test_escape_cancels_a_capture_and_then_leaves_the_page(player):
    game = open_controls(player)
    select(game, "wait")
    player.press("RETURN")
    player.press("ESCAPE")
    assert game.capture is None and game.controls_open
    assert controls.BINDINGS == controls.DEFAULTS
    player.press("ESCAPE")
    assert not game.controls_open and game.settings_open


def test_a_swap_and_a_refusal_are_explained_on_the_page(player):
    game = open_controls(player)
    select(game, "wait")
    player.press("RETURN")
    player.press("RETURN")
    assert game.rebind_note == "Enter now on Wait; Echo took Space"
    assert not game.rebind_error
    assert game.rebind_note in text_of(player)
    select(game, "undo")
    player.press("RETURN")
    player.press("W")
    assert game.rebind_note == "Undo last move: W is reserved for menu navigation"
    assert game.rebind_error
    assert controls.key_names("undo") == ("KEY_Z", "KEY_BACKSPACE")
    assert game.progress.bindings == {
        i: list(keys) for i, keys in controls.overrides().items()
    }
    assert set(game.progress.bindings) == {"wait", "echo"}


def test_reset_row_restores_the_defaults_and_saves(player):
    game = open_controls(player)
    controls.rebind("wait", "KEY_X")
    game.save_bindings()
    select(game, "reset")
    player.press("RETURN")
    assert controls.BINDINGS == controls.DEFAULTS
    assert game.progress.bindings == {} and progress.load(3).bindings == {}
    assert "defaults" in game.rebind_note


def test_the_page_works_with_the_mouse(player):
    game = open_controls(player)
    player.click_row("row:bind:wait")
    assert game.capture == "wait"
    player.press("X")
    assert controls.key_names("wait") == ("KEY_X",)
    player.click_row("row:bind:move_up")
    player.click_at(2, 2)  # a click cancels the capture
    assert game.capture is None
    player.click_row("row:bind:reset")
    assert controls.BINDINGS == controls.DEFAULTS
    player.click_row("row:bind:close")
    assert not game.controls_open and game.settings_open


def test_the_arrow_keys_move_between_rows(player):
    game = open_controls(player)
    player.press("DOWN")
    player.press("S")
    assert game.controls_index == 2
    player.press("UP")
    assert game.controls_index == 1
    player.press("UP")
    player.press("UP")
    assert app.CONTROLS_ROWS[game.controls_index] == "close"


def test_saved_bindings_are_live_in_a_new_session(player, monkeypatch):
    game = open_controls(player)
    select(game, "wait")
    player.press("RETURN")
    player.press("X")
    controls.reset_bindings()
    assert controls.cap("wait") == "Space"
    again = app.Game()
    assert controls.cap("wait") == "X" and again.progress.bindings == {
        "wait": ["KEY_X"]
    }


def test_a_hand_edited_save_cannot_break_the_keys(player):
    (player.directory / "progress.json").write_text(
        '{"bindings": {"undo": ["KEY_W"], "wait": ["KEY_F11"], "echo": 3}}'
    )
    again = app.Game()
    assert again.progress.bindings == {}
    assert controls.BINDINGS == controls.DEFAULTS


def test_a_short_window_scrolls_the_list_and_keeps_the_selected_row_in_view(player):
    game = open_controls(player, (960, 540))
    first, last = game.controls_window()
    assert 0 == first < last < len(app.CONTROLS_ROWS)
    seen = set()
    for index in range(len(app.CONTROLS_ROWS)):
        game.controls_index = index
        first, last = game.controls_window()
        assert first <= index < last
        shown = text_of(player)
        row = app.CONTROLS_ROWS[index]
        label = {"reset": "Reset to defaults", "close": "Back"}.get(row)
        assert (label or controls.BINDINGS[row].label) in shown
        seen.add(first)
    assert len(seen) > 1
    game.controls_index = app.CONTROLS_ROWS.index("close")
    game.draw()
    player.click_row("row:bind:reset")
    assert game.rebind_note


def test_a_note_belongs_to_the_row_it_was_made_on(player):
    game = open_controls(player)
    select(game, "wait")
    player.press("RETURN")
    player.press("RETURN")  # a swap
    assert game.rebind_note
    player.press("DOWN")
    assert game.rebind_note == ""
    player.press("RETURN")
    player.press("UP")  # a refusal
    assert game.rebind_error and game.rebind_note.startswith("Echo: ")
    player.press("RETURN")  # a new capture starts clean
    assert game.capture and game.rebind_note == ""
    player.press("ESCAPE")
    player.press("RETURN")
    player.press("UP")
    assert game.rebind_note
    player.press("ESCAPE")  # leaving the page drops it
    assert not game.controls_open and game.rebind_note == ""
    game.settings_index = app.SETTINGS_ITEMS.index("controls")
    player.press("RETURN")
    assert game.controls_open and game.rebind_note == ""


def test_the_fixed_keys_line_is_built_from_the_key_names_and_refusals_draw_red(
    player,
):
    assert controls.fixed_note().startswith("Esc always pauses and goes back; F11,")
    game = open_controls(player)
    assert controls.fixed_note() in text_of(player)
    colours = []
    player.fake.text = lambda x, y, s, col, *a: colours.append((s, col))
    select(game, "undo")
    player.press("RETURN")
    player.press("W")
    game.draw()
    assert any(s.startswith("Undo last move: W is") and c == 8 for s, c in colours)
