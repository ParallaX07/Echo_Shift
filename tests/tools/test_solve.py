import json
import sys

from echo_shift.engine.search import analyze, play
from tests.engine.test_search import corridor
from tests.engine.test_search_cells import conduit_corridor, wing_cell
from tools import solve


def test_the_printed_steps_replay_free_roam_and_cells():
    # The walk into the wing and the power changes are spelled out as steps, in
    # the order a player would press them.
    for chamber in (wing_cell(), conduit_corridor()):
        report = analyze(chamber)
        steps = json.loads(solve.steps_json(report.trace))["steps"]
        assert steps == list(report.trace)
        exited, turns, _, _ = play(chamber, tuple(steps))
        assert exited and turns == report.turns
    trace = analyze(wing_cell()).trace
    assert "right" in trace[: trace.index("launch")]


def test_the_peak_column_says_what_it_is_measured_against(capsys):
    chamber = wing_cell()
    solve.print_table([(1, chamber, analyze(chamber))])
    out = capsys.readouterr().out
    assert "peak/max cap" in out and "4/4" in out  # capacity 2 plus a cell worth 2


def run_stats(monkeypatch, capsys, *argv):
    monkeypatch.setattr(sys, "argv", ["solve.py", *argv])
    assert solve.main() == 0
    return capsys.readouterr().out


def test_the_search_counts_states_and_branching_exactly_on_a_tiny_chamber():
    # Hub, pad, exit in a row: the search reaches 48 distinct states and expands
    # 24 of them; their legal steps lead to 68 distinct successors in all.
    report = analyze(corridor("HPE"))
    assert (report.turns, report.states) == (3, 48)
    assert report.branching == 68 / 24


def test_the_stats_row_gives_turns_recorded_states_and_branching(capsys):
    chamber = corridor("HPE")
    solve.print_stats([(7, chamber, analyze(chamber))])
    head, row = (line.split() for line in capsys.readouterr().out.splitlines())
    assert head == ["chamber", "idea", "turns", "recorded", "states", "branching"]
    assert row[0] == "07" and row[2:] == ["3", "1", "48", "2.83"]


def test_stats_name_the_idea_and_repeat_exactly(monkeypatch, capsys):
    first = run_stats(monkeypatch, capsys, "--stats", "1", "2")
    second = run_stats(monkeypatch, capsys, "--stats", "1", "2")
    assert first == second
    lines = [line.split() for line in first.splitlines()]
    assert lines[0][-1] == "branching"
    assert lines[1][:2] == ["01", "movement"] and lines[2][:2] == ["02", "power"]
    assert all(len(line) == 6 for line in lines)
    assert lines[1][-1] == "4.48" and lines[2][-2:] == ["377", "5.12"]


def test_stats_with_all_list_every_chamber(monkeypatch, capsys):
    monkeypatch.setattr(solve, "chamber_numbers", lambda: [1, 2])
    out = run_stats(monkeypatch, capsys, "--stats", "--all")
    assert [line.split()[0] for line in out.splitlines()] == ["chamber", "01", "02"]
