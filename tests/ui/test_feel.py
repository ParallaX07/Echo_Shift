"""Game feel: feedback tiers, trauma shake, the clear hold and reduced flashing."""

import json
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import pytest
from test_cells import LINE, power_pair, zapped

from echo_shift.engine import lighting, recording
from echo_shift.engine.loader import load
from echo_shift.engine.model import Phase, Position, initial_state
from echo_shift.engine.turn import Failed, InteractAtConsole, Move, Wait
from echo_shift.ui import app, audio, motion, progress
from echo_shift.ui.motion import Motion

ROOT = Path(__file__).resolve().parents[2]
LEVELS = ROOT / "levels"


def chamber(number):
    return load(LEVELS / f"chamber_{number:02}.json")


def run(m, frames):
    for _ in range(frames):
        m.tick()


def peak(trauma):
    return max(
        max(abs(v) for v in motion.shake_offset(trauma, clock)) for clock in range(240)
    )


# ---- the tier table --------------------------------------------------------------


def test_every_event_belongs_to_a_tier_and_names_a_sound_that_exists():
    sounds = json.loads((ROOT / "assets/audio/sfx.json").read_text())
    for name, event in motion.EVENTS.items():
        assert event.tier in motion.TIERS, name
        assert event.sfx in sounds, name


def test_tiers_are_in_the_documented_groups():
    groups = {"small": [], "medium": [], "large": []}
    for name, event in motion.EVENTS.items():
        groups[event.tier].append(name)
    assert {"step", "wait", "slot"} <= set(groups["small"])
    assert {"pad", "gate", "pickup", "power"} <= set(groups["medium"])
    assert {"launch", "fail", "zap", "clear"} <= set(groups["large"])


def test_bigger_tiers_hit_harder():
    small, medium, large = (motion.TIERS[t] for t in ("small", "medium", "large"))
    assert small.trauma == 0 and not small.flash
    assert 0 < medium.trauma < large.trauma <= 1
    assert medium.flash and large.flash
    assert motion.trauma_of("clear") < motion.trauma_of("fail")
    assert motion.trauma_of("launch") < motion.trauma_of("fail")


def test_the_table_agrees_with_the_sound_the_audio_module_picks():
    base = initial_state(chamber(5))
    committed = replace(base, phase=Phase.COMMITTED)
    cases = {
        "step": (base, None, replace(base, player=Position(2, 2))),
        "wait": (base, None, replace(base, turns=base.turns + 1)),
        "slot": (base, None, replace(base, recording=(Move(1, 0),))),
        "pad": (base, None, replace(base, pad_active=frozenset({"pad-a"}))),
        "gate": (base, None, replace(base, gates_open=frozenset({"gate-a"}))),
        "pickup": (base, None, replace(base, cells_taken=frozenset({"c1"}))),
        "power": (base, None, replace(base, powered_circuits=frozenset({"x"}))),
        "launch": (committed, None, replace(base, phase=Phase.REPLAY)),
        "fail": (base, Failed(base, "dark"), base),
        "zap": (base, Failed(base, lighting.LIVE), base),
        "clear": (base, None, replace(base, phase=Phase.RESULT)),
    }
    assert set(cases) == set(motion.EVENTS)
    for name, (prev, result, new) in cases.items():
        assert audio.sfx_for(prev, result, new) == motion.EVENTS[name].sfx, name


def test_steps_never_shake_and_a_pad_or_gate_barely_nudges():
    c = chamber(1)
    before = recording.enter(initial_state(c, frozenset({c.circuits[0].id})))
    after = recording.act(before, Move(1, 0)).state
    m = Motion()
    m.start(before, after)
    assert m.trauma == 0 and m.shake() == (0, 0)
    base = initial_state(chamber(5))
    m.start(base, replace(base, gates_open=frozenset({"gate-a"})))
    assert 0 < m.trauma < 0.2
    assert peak(m.trauma) < 0.01  # a hair's breadth of a tile


def test_a_failure_peaks_about_as_hard_as_the_old_shake():
    assert peak(motion.trauma_of("fail")) == pytest.approx(0.06, abs=0.015)
    assert peak(motion.trauma_of("clear")) < peak(motion.trauma_of("fail")) / 2


# ---- trauma ------------------------------------------------------------------------


def test_offset_is_the_maximum_times_trauma_squared():
    for trauma in (0.25, 0.5, 1.0):
        assert peak(trauma) <= motion.MAX_AMPLITUDE * trauma**2 + 1e-12
    assert peak(0.5) == pytest.approx(peak(1.0) / 4, rel=0.2)
    assert motion.shake_offset(0.0, 17) == (0, 0)


def test_the_shake_is_smooth_and_the_same_every_time():
    waves = [motion.shake_offset(1.0, clock) for clock in range(120)]
    assert waves == [motion.shake_offset(1.0, clock) for clock in range(120)]
    # A sine never moves faster than amplitude x speed: no sign flips or jumps.
    for (x0, y0), (x1, y1) in pairwise(waves):
        assert abs(x1 - x0) <= motion.MAX_AMPLITUDE * motion.SHAKE_SPEED[0] + 1e-9
        assert abs(y1 - y0) <= motion.MAX_AMPLITUDE * motion.SHAKE_SPEED[1] / 2 + 1e-9


def fail(m, reason="dark"):
    state = initial_state(chamber(2))
    m.start(state, state, Failed(state, reason))


def test_trauma_decays_every_frame_and_is_gone_after_its_length():
    m = Motion()
    m.trauma = 1.0
    run(m, 1)
    assert m.trauma == pytest.approx(1 - 1 / motion.TRAUMA_FRAMES)
    run(m, motion.TRAUMA_FRAMES)
    assert m.trauma == 0 and m.shake() == (0, 0)


def test_events_add_to_the_trauma_and_cap_at_one_instead_of_restarting():
    m = Motion()
    fail(m)
    one = m.trauma
    run(m, 3)
    left = m.trauma
    fail(m)
    assert m.trauma == pytest.approx(left + one)  # on top of what was left
    for _ in range(5):
        fail(m)
    assert m.trauma == 1.0


def test_a_live_conduit_failure_shakes_like_any_failure():
    m = Motion()
    fail(m, lighting.LIVE)
    assert m.trauma == pytest.approx(motion.trauma_of("zap"))


def test_an_undo_adds_no_trauma():
    base = initial_state(chamber(5))
    opened = replace(base, gates_open=frozenset({"gate-a"}))
    m = Motion()
    m.start(opened, base, undo=True)
    assert m.trauma == 0


def test_reduced_motion_never_shakes():
    m = Motion(reduced=True)
    fail(m)
    assert m.trauma == 0 and m.shake() == (0, 0)
    live = Motion()
    fail(live)
    live.set_reduced(True)
    assert live.trauma == 0 and live.shake() == (0, 0)


def test_new_input_ends_the_shake():
    m = Motion()
    fail(m)
    m.snap_input()
    assert m.trauma == 0 and m.shake() == (0, 0)


# ---- the clear hold ----------------------------------------------------------------


def cleared():
    base = initial_state(chamber(1))
    return base, replace(base, phase=Phase.RESULT)


def test_a_clear_holds_still_then_bursts():
    base, won = cleared()
    m = Motion()
    m.start(base, won)
    for _ in range(motion.CLEAR_FREEZE):
        assert m.clear_held() and m.burst() is None
        m.tick()
    assert not m.clear_held()
    at, sparks = m.burst()
    assert at == won.player and sparks
    assert motion.CLEAR_FREEZE == 4


def test_the_world_does_not_move_during_the_hold():
    before = initial_state(chamber(1))
    step = Position(before.player.x + 1, before.player.y)
    won = replace(before, player=step, phase=Phase.RESULT)
    m = Motion()
    m.start(before, won)
    for _ in range(motion.CLEAR_FREEZE):
        assert m.player(step)[:2] == (before.player.x, before.player.y)
        m.tick()
    run(m, motion.WALK_FRAMES)
    assert m.player(step)[:2] == (step.x, step.y)  # the glide plays out after


def test_new_input_ends_the_hold_and_starts_the_burst_at_once():
    base, won = cleared()
    m = Motion()
    m.start(base, won)
    run(m, 1)
    m.snap_input()
    assert not m.clear_held() and m.burst() is not None


def test_reduced_motion_has_no_hold_and_no_burst():
    base, won = cleared()
    m = Motion(reduced=True)
    m.start(base, won)
    assert not m.clear_held() and m.burst() is None and not m.running


def test_a_new_screen_drops_the_hold_and_its_burst():
    base, won = cleared()
    m = Motion()
    m.start(base, won)
    m.fade_in()
    run(m, motion.CLEAR_FREEZE + 1)
    assert not m.clear_held() and m.burst() is None


def solution_tokens(number):
    path = LEVELS / "solutions" / f"chamber_{number:02}.goals.json"
    return json.loads(path.read_text())["turns"]


MOVES = {
    "up": Move(0, -1),
    "right": Move(1, 0),
    "down": Move(0, 1),
    "left": Move(-1, 0),
}


def play_to_the_last_step(player):
    game = player.game
    game.open_level(1)
    game.modal = None
    steps = solution_tokens(1)
    for token in steps[:-1]:
        if isinstance(token, dict):
            game.act(InteractAtConsole(frozenset(token["power"])))
        elif token in ("enter", "launch"):
            game.echo_key()
        else:
            game.act(MOVES.get(token) or Wait())
    game.update()  # settle: nothing running, nothing heard
    player.played.clear()
    assert steps[-1] in MOVES
    return game, steps[-1]


def effects_heard(player):
    names = {id(s): n for n, s in player.game.audio.sfx.items()}
    return [names[id(s)] for ch, s, _ in player.played if ch == 3]


def final_step(player, game, direction, key=None):
    code = getattr(player.fake, "KEY_" + (key or direction.upper()))
    player.pressed.add(code)
    player.held.add(code)
    game.update()
    game.draw()
    player.pressed.clear()
    player.held.clear()


def test_the_clear_sound_and_sting_wait_for_the_hold_in_the_game(player):
    game, last = play_to_the_last_step(player)
    final_step(player, game, last)
    assert game.modal == "result" and game.motion.clear_held()
    assert "clear" not in effects_heard(player) and game.audio.current != "clear_sting"
    for _ in range(motion.CLEAR_FREEZE - 1):
        game.update()
        game.draw()
    assert not game.motion.clear_held() and game.motion.burst() is not None
    assert effects_heard(player).count("clear") == 1
    assert game.audio.current == "clear_sting"


def test_input_during_the_hold_starts_the_burst_and_sting_at_once(player):
    game, last = play_to_the_last_step(player)
    final_step(player, game, last)
    assert game.motion.clear_held()
    final_step(player, game, last, "LEFT")  # the card ignores it, the hold does not
    assert not game.motion.clear_held() and game.motion.burst() is not None
    assert effects_heard(player).count("clear") == 1
    assert game.audio.current == "clear_sting"


def test_confirming_the_card_during_the_hold_is_not_lost(player):
    game, last = play_to_the_last_step(player)
    final_step(player, game, last)
    final_step(player, game, last, "RETURN")
    assert game.level == 2  # on to the next chamber at once
    assert not game.motion.clear_held()
    heard = effects_heard(player)
    assert heard and heard[-1] != "clear"  # the new screen's cue is not buried
    assert "clear" not in heard and game.audio.deferred is None
    assert game.audio.current != "clear_sting"  # the music follows the new screen


def test_reduced_motion_clears_with_no_hold_and_the_sting_at_once(player):
    game, last = play_to_the_last_step(player)
    game.progress.settings.reduced_motion = True
    final_step(player, game, last)
    assert game.modal == "result" and not game.motion.clear_held()
    assert effects_heard(player).count("clear") == 1
    assert game.audio.current == "clear_sting"


# ---- reduce flashing ---------------------------------------------------------------


def test_reduce_flashing_keeps_the_zap_motion_but_drops_its_flashes():
    state, result = zapped()
    m = Motion(reduce_flashing=True)
    m.start(state, state, result, (1, 0))
    assert m.trauma > 0 and m.shake() != (0, 0)  # the room still shakes
    seen = []
    while m.zap() is not None:
        seen.append(m.zap())
        m.tick()
    assert len(seen) == motion.ZAP_FRAMES
    assert not any(bright for _, bright, _ in seen)
    assert all(sparks for _, _, sparks in seen[:10])  # sparks still fly
    assert m.vignette() > 0


def test_reduce_flashing_keeps_the_shake_and_slides():
    state, result = zapped()
    m = Motion(reduce_flashing=True)
    m.start(state, state, result, (1, 0))
    assert m.trauma == pytest.approx(motion.trauma_of("zap"))
    off, live = power_pair()
    m.start(off, live)
    assert any(kind == "power" for kind, _ in m._effects)


def test_reduce_flashing_drops_the_conduit_surge():

    off, live = power_pair()
    flashing = Motion()
    flashing.start(off, live)
    assert flashing.surge(LINE) == 1.0
    calm = Motion(reduce_flashing=True)
    calm.start(off, live)
    assert calm.surge(LINE) == 0.0
    flashing.set_reduce_flashing(True)  # turned on mid-flash
    assert flashing.surge(LINE) == 0.0


def test_reduced_motion_alone_still_removes_flashes_and_is_separate_setting():
    settings = progress.Settings()
    assert not settings.reduced_motion and not settings.reduce_flashing
    state, result = zapped()
    m = Motion(reduced=True)
    m.start(state, state, result, (1, 0))
    assert m.zap() is None


def test_the_red_refusal_outline_is_not_raised_with_reduce_flashing(player):
    game = player.game
    game.notice("blocked", True)
    assert game.flash > 0
    game.progress.settings.reduce_flashing = True
    game.notice("blocked", True)
    assert game.flash == 0
    assert game.message_error  # the message itself still shows


def test_the_setting_is_a_row_that_flips_and_saves(player):
    game = player.game
    assert "reduce_flashing" in app.SETTINGS_ITEMS
    game.change_setting("reduce_flashing")
    assert game.progress.settings.reduce_flashing
    assert not game.progress.settings.reduced_motion
    assert game.settings_value("reduce_flashing") == "ON"
    assert progress.load(3).settings.reduce_flashing
    game.update()
    assert game.motion.reduce_flashing


def test_text_size_is_a_row_that_steps_clamps_refits_and_saves(player):
    game = player.game
    assert "text_size" in app.SETTINGS_ITEMS
    assert game.settings_value("text_size") == "< Normal >"
    normal = game.layout.text_scale
    game.change_setting("text_size", 1)
    assert game.settings_value("text_size") == "< Large >"
    assert game.layout.text_scale == normal + 1
    game.change_setting("text_size", 1)  # clamps at the end
    assert game.progress.settings.text_size == "large"
    assert progress.load(3).settings.text_size == "large"
    game.change_setting("text_size", 1, wrap=True)  # Enter wraps round
    assert game.progress.settings.text_size == "small"
    assert game.layout.text_scale == max(1, normal - 1)
    game.change_setting("text_size", -1)
    assert game.progress.settings.text_size == "small"
