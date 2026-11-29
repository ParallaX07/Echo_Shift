"""Pyxel-free text for the chamber-start card: the new idea and what it builds on."""

from echo_shift.ui import controls

NEW = {
    "movement": "NEW: the basics. Power the route, record and launch, then ride the lift.",
    "power": "NEW: power is a limit, not a battery. An energy cell raises the limit.",
    "echo": "NEW: your echo replays your recording and can hold a pad for you.",
    "darkness": "NEW: you cannot stop in the dark or on a live cable, but your echo can.",
    "timed_pads": "NEW: one echo can work two pads, because a countdown pad holds its gate after it leaves.",
    "combined": "NOTHING NEW: this chamber combines everything so far.",
}
BUILDS_ON = {
    "power": "BUILDS ON: moving and the console.",
    "echo": "BUILDS ON: moving and power.",
    "darkness": "BUILDS ON: power and the echo.",
    "timed_pads": "BUILDS ON: power and the echo.",
    "combined": "BUILDS ON: power, the echo, darkness and countdown pads.",
}
HINTS_FREE = "Hints are free: {key:hint} never costs turns or goals."


def intro_lines(idea: str | None) -> list[str]:
    """Card lines for a chamber's `idea`; an unknown or missing idea shows only the hint line."""
    lines = [text for text in (NEW.get(idea), BUILDS_ON.get(idea)) if text]
    return [*lines, controls.resolve(HINTS_FREE)]
