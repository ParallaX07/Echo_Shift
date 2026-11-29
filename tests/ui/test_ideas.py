"""The chamber-start card names the new idea, what it builds on, and that hints are free."""

import pytest

from echo_shift.engine.loader import load
from echo_shift.paths import resource_path
from echo_shift.ui import controls, ideas

CHAMBERS = range(1, 7)


def idea_of(number):
    return load(resource_path("levels", f"chamber_{number:02}.json")).idea


@pytest.mark.parametrize("number", CHAMBERS)
def test_every_chamber_names_its_idea(number):
    lines = ideas.intro_lines(idea_of(number))
    assert lines[0].startswith(("NEW: ", "NOTHING NEW: "))
    builds = [line for line in lines if line.startswith("BUILDS ON: ")]
    assert len(builds) == (0 if number == 1 else 1)


@pytest.mark.parametrize("idea", [*ideas.NEW, None, "unknown"])
def test_the_hint_line_shows_the_real_key(idea):
    hint = ideas.intro_lines(idea)[-1]
    assert controls.key_text("hint") in hint
    assert "{" not in hint and "}" not in hint
    assert "free" in hint


@pytest.mark.parametrize("idea", [None, "unknown"])
def test_no_idea_shows_only_the_hint_line(idea):
    assert len(ideas.intro_lines(idea)) == 1


def test_the_start_card_draws_the_chambers_new_line(player):
    game = player.game
    game.open_level(2)
    assert game.modal == "lesson_choice"
    shown = []
    game.draw_panel = lambda title, lines, *a, **k: shown.extend(lines)
    game.draw_modal()
    assert ideas.NEW["power"] in shown
    assert ideas.BUILDS_ON["power"] in shown
    assert ideas.intro_lines("power")[-1] in shown
