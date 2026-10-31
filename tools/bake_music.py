"""Bake the chosen music into assets/audio/music.json.

Every generated track comes from `pyxel.gen_bgm(preset, transp, instr, seed)`,
which is deterministic for a given Pyxel version, so the picks table below is the
whole recipe. The generator's fourth channel is dropped (channel 3 is for sound
effects) and only the tempo is hand-adjusted. `clear_sting` is hand-written.
The game never calls `gen_bgm`; only this tool does.

    uv run python tools/bake_music.py
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "assets/audio/music.json"
PYXEL_VERSION = "2.9.9"  # the version the picks were chosen on
MUSIC_CHANNELS = 3
TEMPO = re.compile(r"(?<![A-Za-z@])T(\d+)")

# id -> generator parameters, loop, optional (from, to) tempo and layer group.
PICKS = {
    "title": {
        "params": (0, 0, 0, 1),
        "loop": True,
        "tempo": (133, 108),
    },
    "play_calm": {
        "params": (3, 0, 0, 7),
        "loop": True,
        "layer_group": "play",
    },
    "play_replay": {
        "params": (3, 0, 1, 7),
        "loop": True,
        "layer_group": "play",
    },
    "final": {
        "params": (4, 0, 2, 3),
        "loop": True,
        "tempo": (120, 112),
    },
}

# A warm A major resolution of play_calm, about 2.3 s: a rising pulse arpeggio
# E A C# E -> A, a triangle bass E -> A and a pulse inner voice C# E -> C#.
CLEAR_STING = {
    "mml": [
        "T104 L8 @ENV1{0,0,127,15,13,20,0} Q88 V96 @1 @ENV1 @VIB0 O4 E A >C# E A2",
        "T104 L8 @ENV1{127} @VIB1{60,20,25} Q94 V112 @0 @ENV1 @VIB1 O3 E2 A2",
        "T104 L8 @ENV1{0,0,127,15,13,20,0} Q88 V40 @1 @ENV1 @VIB0 O4 C#4 E4 C#2",
    ],
    "loop": False,
}


def tempo_of(code: str) -> int:
    """The tempo a channel starts at."""
    found = TEMPO.search(code)
    if found is None:
        raise ValueError(f"no tempo in {code[:40]!r}")
    return int(found.group(1))


def with_tempo(code: str, old: int, new: int) -> str:
    """Rewrite every `T<old>` in one MML string to `T<new>`; refuse any other tempo."""
    tempos = {int(value) for value in TEMPO.findall(code)}
    if tempos != {old}:
        raise ValueError(f"expected only tempo {old}, found {sorted(tempos)}")
    return TEMPO.sub(f"T{new}", code)


def entry_for(pick: dict, codes: list[str], version: str) -> dict:
    """One music.json entry from a pick and its generated channels."""
    codes = codes[:MUSIC_CHANNELS]
    if "tempo" in pick:
        old, new = pick["tempo"]
        codes = [with_tempo(code, old, new) for code in codes]
    entry: dict = {"mml": codes, "loop": pick["loop"]}
    if "layer_group" in pick:
        entry["layer_group"] = pick["layer_group"]
    preset, transp, instr, seed = pick["params"]
    entry["source"] = {
        "preset": preset,
        "transp": transp,
        "instr": instr,
        "seed": seed,
        "pyxel_version": version,
    }
    return entry


def hand_written_entry(track: dict, version: str) -> dict:
    return {
        **track,
        "source": {
            "preset": None,
            "transp": None,
            "instr": None,
            "seed": None,
            "pyxel_version": version,
            "hand_written": True,
        },
    }


def bake() -> dict:
    import pyxel

    if pyxel.VERSION != PYXEL_VERSION:
        raise SystemExit(
            f"Pyxel {pyxel.VERSION} found; the picks were chosen on {PYXEL_VERSION}"
        )
    pyxel.init(64, 64, headless=True)  # gen_bgm needs an initialised Pyxel
    table = {}
    for name in ("title", "play_calm", "play_replay"):
        pick = PICKS[name]
        table[name] = entry_for(pick, pyxel.gen_bgm(*pick["params"]), pyxel.VERSION)
    table["clear_sting"] = hand_written_entry(CLEAR_STING, pyxel.VERSION)
    pick = PICKS["final"]
    table["final"] = entry_for(pick, pyxel.gen_bgm(*pick["params"]), pyxel.VERSION)
    return table


def main() -> None:
    OUTPUT.write_text(json.dumps(bake(), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
