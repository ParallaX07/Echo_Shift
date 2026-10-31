"""Bars, room and console drawer geometry at the acceptance display sizes."""

import pytest
import pyxel

from echo_shift.engine.loader import load
from echo_shift.engine.model import initial_state
from echo_shift.engine.recording import act, enter
from echo_shift.engine.turn import Move, Wait
from echo_shift.paths import resource_path
from echo_shift.ui import bars, controls
from echo_shift.ui.camera import Camera, view_origin
from echo_shift.ui.hud import model
from echo_shift.ui.layout import (
    Layout,
    char_width,
    elide,
    framed_bounds,
    line_height,
    route_bounds,
    sized_scale,
    slot_inner,
    text_width,
)

# 4:3, 16:10 and 21:9 windows, small and large.
ASPECTS = [
    (1024, 768),
    (1440, 1080),
    (1280, 800),
    (1680, 1050),
    (2560, 1080),
    (1720, 720),
]
SIZES = [
    (1280, 720),
    (1536, 864),
    (1920, 1080),
    (2560, 1080),
    (640, 480),
    *ASPECTS[:3],
    (1680, 1050),
    (1720, 720),
]
CHAMBERS = [load(resource_path("levels", f"chamber_0{n}.json")) for n in range(1, 7)]


def intersects(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def inside(inner, outer):
    x, y, w, h = inner
    ox, oy, ow, oh = outer
    return ox <= x and oy <= y and x + w <= ox + ow and y + h <= oy + oh


def route_rect(layout, chamber, console):
    """Pixel rect of the route with the camera centred on the chamber's start."""
    bounds = framed_bounds(chamber)
    port = layout.room_viewport(console)
    cell = layout.tile_size(bounds[2] - bounds[0] + 1, bounds[3] - bounds[1] + 1)
    start = initial_state(chamber).player
    view = Camera().follow(
        (start.x + 0.5, start.y + 0.5), (port[2] / cell, port[3] / cell), bounds
    )
    origin_x, origin_y = view_origin(port, cell, view)
    left, top, right, bottom = route_bounds(chamber)
    return (
        origin_x + left * cell,
        origin_y + top * cell,
        (right - left + 1) * cell,
        (bottom - top + 1) * cell,
    )


@pytest.mark.parametrize("width,height", SIZES)
def test_bars_and_room_stack_without_overlap(width, height):
    layout = Layout.fit(width, height)
    assert layout.top[1] == 0
    assert layout.room[1] == layout.top[1] + layout.top[3]
    assert layout.bottom[1] == layout.room[1] + layout.room[3]
    assert layout.bottom[1] + layout.bottom[3] == height
    assert layout.room_w == width and layout.room_h > height // 2
    for rows in (layout.top_rows(), layout.bottom_rows()):
        bar = layout.top if rows == layout.top_rows() else layout.bottom
        assert all(inside(row, bar) for row in rows)
        assert not intersects(*rows)
    x, y, w, h = layout.overlay()
    assert inside((x, y, w, h), layout.room)


def test_bars_grow_with_text_scale():
    heights = [Layout.fit(1920, 1080, scale).top[3] for scale in (1, 2, 3)]
    assert heights == sorted(set(heights))


@pytest.mark.parametrize("width,height", SIZES)
def test_tile_size_fits_the_chamber_between_a_floor_and_a_cap(width, height):
    layout = Layout.fit(width, height)
    floor = layout.min_tile
    assert 1 <= floor <= layout.cell and floor * 7 <= layout.room_h
    assert floor == min(layout.cell, layout.room_h // 7)
    # A chamber that fits uses the largest tile that shows all of it, no scrolling.
    for columns, rows in ((5, 3), (12, 9), (8, 7)):
        size = layout.tile_size(columns, rows)
        fit = min(layout.room_w // columns, layout.room_h // rows)
        assert size == max(floor, min(fit, 2 * layout.cell))
        if fit >= floor:
            assert columns * size <= layout.room_w and rows * size <= layout.room_h
    # A tiny chamber is capped; a chamber too big to fit keeps the floor.
    assert layout.tile_size(1, 1) == 2 * layout.cell
    assert layout.tile_size(60, 40) == floor
    assert inside(layout.room_viewport(True), layout.room)
    assert layout.room_viewport(True)[2] == layout.room_w - layout.drawer_width - (
        layout.pad
    )


@pytest.mark.parametrize("width,height", SIZES)
@pytest.mark.parametrize("chamber", CHAMBERS, ids=lambda c: f"{len(c.circuits)}c")
def test_route_stays_clear_of_bars_and_drawer_when_the_chamber_fits(
    width, height, chamber
):
    layout = Layout.fit(width, height)
    drawer = layout.console_drawer()
    assert inside(drawer, layout.room)
    min_x, min_y, max_x, max_y = framed_bounds(chamber)
    for console in (False, True):
        port = layout.room_viewport(console)
        size = layout.tile_size(max_x - min_x + 1, max_y - min_y + 1)
        fits = (max_x - min_x + 1) * size <= port[2] and (
            max_y - min_y + 1
        ) * size <= port[3]
        if not fits:
            continue  # a bigger chamber scrolls instead
        route = route_rect(layout, chamber, console)
        assert inside(route, layout.room)
        assert not intersects(route, layout.top) and not intersects(
            route, layout.bottom
        )
        assert console is False or not intersects(route, drawer)


def states(chamber):
    prepare = initial_state(chamber)
    recording = enter(prepare)
    for move in (Move(1, 0), Wait()):
        result = act(recording, move)
        recording = getattr(result, "state", recording)
    return [prepare, recording, enter(recording)]


def all_items(layout, chamber):
    for state in states(chamber):
        actions = controls.available_actions(state, "game", None, undoable=True)
        hud = model(state)
        count = chamber.max_turns
        yield (
            bars.top_items(
                layout,
                hud,
                level=3,
                name="POWER ALLOCATION",
                step=controls.find(actions, "echo").reason or "Enter Record",
                hints="HINTS 0/3",
                muted=True,
            ),
            layout.top_rows(),
            layout.top,
        )
        yield (
            bars.bottom_items(
                layout, hud, actions, count=count, counter=f"TURNS LEFT {count}"
            ),
            layout.bottom_rows(),
            layout.bottom,
        )


@pytest.mark.parametrize("width,height", SIZES)
@pytest.mark.parametrize("chamber", CHAMBERS, ids=lambda c: f"{len(c.circuits)}c")
def test_every_bar_label_fits_its_rect(width, height, chamber):
    layout = Layout.fit(width, height)
    for items, rows, bar in all_items(layout, chamber):
        assert items
        for item in items:
            assert inside(item.rect, bar), item
            assert any(inside(item.rect, row) for row in rows), item
            if item.kind not in ("slot", "step"):
                assert item.needs(layout) <= item.rect[2], item
            if item.kind == "step":
                assert text_width(item.label(), layout.text_scale) <= item.rect[2]
        for index, first in enumerate(items):
            for second in items[index + 1 :]:
                assert not intersects(first.rect, second.rect), (first, second)


@pytest.mark.parametrize("scale", [1, 2, 3])
@pytest.mark.parametrize("width,height", [(1920, 1080), (2560, 1080)])
def test_labels_fit_at_each_text_scale(width, height, scale):
    layout = Layout.fit(width, height, scale)
    for chamber in CHAMBERS:
        for items, _, bar in all_items(layout, chamber):
            for item in items:
                assert inside(item.rect, bar)
                if item.kind not in ("slot", "step"):
                    assert item.needs(layout) <= item.rect[2]


@pytest.mark.parametrize("size", ["small", "normal", "large"])
@pytest.mark.parametrize(
    "width,height", [(1280, 720), (1920, 1080), (640, 480), *ASPECTS]
)
def test_labels_and_room_fit_at_each_text_size(width, height, size):
    layout = Layout.fit(width, height, sized_scale(width, height, size))
    assert layout.room_h >= 7 * layout.min_tile > 0
    for chamber in CHAMBERS:
        for items, _, bar in all_items(layout, chamber):
            for item in items:
                assert inside(item.rect, bar)
                if item.kind not in ("slot", "step"):
                    assert item.needs(layout) <= item.rect[2]


@pytest.mark.parametrize("size", ["small", "normal", "large"])
@pytest.mark.parametrize("width,height", [(1280, 720), (1920, 1080)])
def test_slot_numbers_fit_inside_the_slot_frame(width, height, size):
    layout = Layout.fit(width, height, sized_scale(width, height, size))
    scale = layout.text_scale
    inner_w, inner_h = slot_inner(layout.slot)
    assert inner_w >= text_width("00", scale) + 2
    assert inner_h >= line_height(scale)
    chamber = CHAMBERS[5]
    for items, _, bar in all_items(layout, chamber):
        slots = [item for item in items if item.kind == "slot"]
        for slot in slots:
            assert inside(slot.rect, bar)
            inner_w, inner_h = slot_inner(slot.rect[2])
            assert inner_w >= text_width("00", scale) + 2
            assert inner_h >= line_height(scale)


@pytest.mark.parametrize(
    "width,height,expected",
    [
        (1280, 720, (1, 2, 3)),
        (1920, 1080, (1, 2, 3)),
        (640, 480, (1, 1, 2)),
        (3840, 2160, (4, 5, 6)),
    ],
)
def test_text_size_steps_the_automatic_scale_down_and_up(width, height, expected):
    sizes = [sized_scale(width, height, size) for size in ("small", "normal", "large")]
    assert tuple(sizes) == expected
    assert sizes[1] == Layout.fit(width, height).text_scale
    assert sized_scale(width, height, "nonsense") == sizes[1]


@pytest.mark.parametrize("width,height", [(1280, 720), (1920, 1080)])
def test_essential_items_survive_at_common_sizes(width, height):
    layout = Layout.fit(width, height)
    items, _, _ = next(all_items(layout, CHAMBERS[1]))
    kinds = {item.kind for item in items}
    assert {"title", "power", "chip", "safety", "step"} <= kinds
    assert len([item for item in items if item.kind == "chip"]) == 3
    keys = {item.key for item in list(all_items(layout, CHAMBERS[1]))[1][0]}
    assert {f"action:{i}" for i in bars.PRIMARY + bars.SECONDARY} <= keys
    assert {f"timeline:{i}" for i in range(CHAMBERS[1].max_turns)} <= keys


@pytest.mark.parametrize("scale", [1, 2, 3, 4])
def test_text_measure_is_never_narrower_than_the_font(scale):
    font = pyxel.Font(
        str(resource_path("assets", "fonts", "DejaVuSansMono.ttf")),
        max(12, scale * 6 + 4),
    )
    assert char_width(scale) >= font.text_width("M")
    assert text_width("MMMM", scale) >= font.text_width("MMMM")


def test_elide_shortens_to_fit():
    assert elide("short", 200, 1) == "short"
    cut = elide("a" * 40, 10 * char_width(2), 2)
    assert cut.endswith("...") and text_width(cut, 2) <= 10 * char_width(2)
    assert elide("abc", 0, 1) == ""


@pytest.mark.parametrize("width,height", [(1280, 720), (1920, 1080), (640, 480)])
def test_menu_controls_fit_and_do_not_overlap(width, height):
    layout = Layout.fit(width, height)
    controls_ = (layout.start_button(), *layout.chamber_cards(3))
    assert all(
        0 <= x < x + w <= width and 0 <= y < y + h <= height for x, y, w, h in controls_
    )
    cards = layout.chamber_cards(3)
    assert all(
        cards[index][0] + cards[index][2] < cards[index + 1][0] for index in range(2)
    )
    six = layout.chamber_cards(6)
    assert all(
        0 <= x < x + w <= width and 0 <= y < y + h <= height for x, y, w, h in six
    )
    assert six[2][1] < six[3][1]
    for first in range(6):
        for second in range(first + 1, 6):
            ax, ay, aw, ah = six[first]
            bx, by, bw, bh = six[second]
            assert ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay


@pytest.mark.parametrize("size", ["small", "normal", "large"])
@pytest.mark.parametrize("width,height", ASPECTS)
def test_bars_panels_and_room_stay_in_the_window_at_every_aspect(width, height, size):
    layout = Layout.fit(width, height, sized_scale(width, height, size))
    window = (0, 0, width, height)
    assert layout.top[0] == layout.bottom[0] == layout.room_x == 0
    assert layout.top[2] == layout.bottom[2] == layout.room_w == width
    assert inside(layout.room, window)
    for panel in (layout.overlay(), layout.console_drawer()):
        assert inside(panel, layout.room)
    x, _, w, _ = layout.overlay()
    assert x * 2 + w == width  # centred
    assert layout.drawer_width + layout.pad < layout.room_w
    for count in (1, 3, 6):
        for rect in layout.chamber_cards(count) + (layout.start_button(),):
            assert inside(rect, window)


@pytest.mark.parametrize("width,height", ASPECTS)
def test_every_chamber_is_centred_when_it_fits_the_room(width, height):
    layout = Layout.fit(width, height)
    for chamber in CHAMBERS:
        min_x, min_y, max_x, max_y = framed_bounds(chamber)
        columns, rows = max_x - min_x + 1, max_y - min_y + 1
        port = layout.room_viewport(False)
        size = layout.tile_size(columns, rows)
        if columns * size > port[2] or rows * size > port[3]:
            continue
        view = Camera().follow(
            ((min_x + max_x + 1) / 2, (min_y + max_y + 1) / 2),
            (port[2] / size, port[3] / size),
            (min_x, min_y, max_x, max_y),
        )
        origin_x, origin_y = view_origin(port, size, view)
        left = origin_x + min_x * size
        top = origin_y + min_y * size
        assert (
            abs((left - port[0]) - (port[0] + port[2] - (left + columns * size))) <= 1
        )
        assert abs((top - port[1]) - (port[1] + port[3] - (top + rows * size))) <= 1


@pytest.mark.parametrize("width,height", [(1024, 768), (1440, 1080), (1280, 800)])
def test_every_bar_button_shows_at_normal_text_below_widescreen(width, height):
    layout = Layout.fit(width, height)
    keys = {item.key for item in list(all_items(layout, CHAMBERS[5]))[1][0]}
    assert {f"action:{i}" for i in bars.PRIMARY + bars.SECONDARY} <= keys


@pytest.mark.parametrize("width", [2560, 3440, 1720])
def test_ultrawide_panels_keep_their_widescreen_proportions(width):
    height = 1080 if width != 1720 else 720
    wide = Layout.fit(width, height)
    reference = Layout.fit(height * 16 // 9, height)
    assert wide.overlay()[2] == reference.overlay()[2]
    assert wide.drawer_width == reference.drawer_width
    assert wide.overlay()[2] < wide.width // 2
    # Narrower windows are unchanged: the width still decides.
    tall = Layout.fit(1024, 768)
    assert tall.overlay()[2] == min(1024 - 32, max(420, 1024 * 3 // 5))
