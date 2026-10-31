"""Music and sound effects: a presentation-only reaction to what the game does.

Music plays on channels 0-2 and effects on channel 3, so an effect never cuts a
melody. Nothing here touches the rules or delays input. Without an audio device,
or with a bad data file, one warning is logged and the game carries on silently.
"""

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import pyxel

from echo_shift.engine import lighting
from echo_shift.engine.model import Phase, State
from echo_shift.engine.turn import Failed, Rejected
from echo_shift.paths import resource_path
from echo_shift.ui.motion import ease_in_out, progress
from echo_shift.ui.progress import MAX_VOLUME, Settings

logger = logging.getLogger(__name__)

MUSIC_CHANNELS = (0, 1, 2)
SFX_CHANNEL = 3
BASE_GAIN = 0.125  # Pyxel's default channel gain, used at full volume
# When a track is absent (or finished), another one stands in or follows it.
FALLBACK = {"clear_sting": "title", "play_replay": "play_calm"}
FOLLOW = {"clear_sting": "title"}
# Effects that dip the music so they cut through, and how the dip plays out.
DUCKERS = frozenset({"fail", "zap"})
DUCK_FLOOR = 0.4  # the music's share of its volume at the bottom of the dip
DUCK_DROP = 4  # frames to fall to the floor
DUCK_HOLD = 30  # frames spent there
DUCK_FRAMES = 60  # the whole dip, at 60 frames per second
# Steps rotate through slightly transposed copies, always in this order.
STEP_VARIANTS = {
    "move": ("move", "move_1", "move_2"),
    "wait": ("wait", "wait_1", "wait_2"),
}


def duck_level(age: int) -> float:
    """The music's share of its volume `age` frames after a ducking effect began.

    A quick fall to `DUCK_FLOOR`, a hold, then an eased return; exactly 1.0 once
    the dip is over (`DUCK_FRAMES`).
    """
    if age < 0 or age >= DUCK_FRAMES:
        return 1.0
    if age < DUCK_DROP:
        return 1.0 - (1.0 - DUCK_FLOOR) * (age + 1) / DUCK_DROP
    start = DUCK_DROP + DUCK_HOLD
    if age < start:
        return DUCK_FLOOR
    back = ease_in_out(progress(age - start, DUCK_FRAMES - start))
    return DUCK_FLOOR + (1.0 - DUCK_FLOOR) * back


@dataclass(frozen=True)
class Refusal:
    """An input the interface turned down before the rules saw it."""

    reason: str


@dataclass(frozen=True)
class Cue:
    """An effect that replaces the state difference, e.g. after an undo."""

    sfx_id: str


def music_for(
    mode: str, modal: str | None, phase: Phase, level: int, total: int
) -> str:
    """The track id the current screen calls for; chamber `total` ends on `final`."""
    if mode != "game":
        return "title"
    if modal == "result" or phase is Phase.RESULT:
        return "final" if level >= total else "clear_sting"
    return "play_replay" if phase is Phase.REPLAY else "play_calm"


def _over_budget(reason: str) -> bool:
    text = reason.lower()
    return "capacity" in text or "budget" in text


def _gained(before: frozenset[str], after: frozenset[str]) -> bool:
    return bool(after - before)


def _lost(before: frozenset[str], after: frozenset[str]) -> bool:
    return bool(before - after)


def sfx_for(prev: State, result: object, new: State) -> str | None:
    """The one effect that best describes this step, or None for silence.

    `result` is an engine result, a `Refusal`, a `Cue`, a UI cue (an effect id as
    text) or None. Priority: fail (a zap when a live conduit did it), a `Cue` (it replaces the state difference),
    clear, reject, an energy cell pickup, record/commit/launch, echo expiry,
    gate, elevator, pad, power, then move/wait (a recorded step ticks instead).
    A UI cue only sounds when the state itself changed in no audible way.
    """
    if isinstance(result, Failed):
        return "zap" if result.reason == lighting.LIVE else "fail"
    if isinstance(result, Cue):
        return result.sfx_id
    if new.phase is Phase.RESULT and prev.phase is not Phase.RESULT:
        return "clear"
    if isinstance(result, Rejected | Refusal):
        return "over_budget" if _over_budget(result.reason) else "reject"
    cue = result if isinstance(result, str) else None
    if prev.chamber is not new.chamber:
        return cue  # a different chamber was loaded; nothing happened in it
    return _diff(prev, new) or cue


def _diff(prev: State, new: State) -> str | None:
    if new.cells_taken - prev.cells_taken:
        return "pickup"
    phases = (prev.phase, new.phase)
    if phases == (Phase.PREPARE, Phase.RECORDING):
        return "record_start"
    if phases == (Phase.RECORDING, Phase.COMMITTED):
        return "commit"
    if new.phase is Phase.REPLAY and (
        prev.phase is not Phase.REPLAY or new.echo_index < prev.echo_index
    ):
        return "launch"
    if (
        phases == (Phase.REPLAY, Phase.REPLAY)
        and prev.echo_position is not None
        and new.echo_position is None
    ):
        return "echo_expire"
    if _gained(prev.gates_open, new.gates_open):
        return "gate_open"
    if _lost(prev.gates_open, new.gates_open):
        return "gate_close"
    if _gained(prev.elevators_running, new.elevators_running):
        return "elevator_start"
    if _gained(prev.pad_active, new.pad_active):
        return "pad_on"
    if _lost(prev.pad_active, new.pad_active):
        return "pad_off"
    if _gained(prev.powered_circuits, new.powered_circuits):
        return "power_on"
    if _lost(prev.powered_circuits, new.powered_circuits):
        return "power_off"
    if len(new.recording) > len(prev.recording):
        return "record_tick"
    if new.player != prev.player:
        return "move"
    if new.turns > prev.turns:
        return "wait"
    return None


@dataclass(frozen=True)
class Track:
    sounds: tuple
    loop: bool
    group: str | None = None  # tracks sharing a group are layers of one piece


class Audio:
    """Loaded sounds plus playback; every device call is guarded."""

    def __init__(self, player=pyxel, directory: Path | None = None) -> None:
        self.player = player
        self.enabled = True
        self.warned = False
        self.music: dict[str, Track] = {}
        self.sfx: dict[str, object] = {}
        self.current: str | None = None  # the track id last asked for
        self.target: str | None = None  # the screen's track, to spot changes
        self.applied: tuple | None = None
        self.duck_age: int | None = None  # frames into a dip, None when not ducked
        self.steps: dict[str, int] = {}  # how many times each step sound has played
        self.deferred: str | None = None  # an effect waiting for the clear hold to end
        folder = directory or resource_path("assets", "audio")
        self.guard(self.load, folder)

    def warn(self, message: str, error: object) -> None:
        """Log the first failure; later ones stay quiet so a frame loop can't flood."""
        if not self.warned:
            self.warned = True
            logger.warning("audio unavailable: %s: %s", message, error)

    def guard(self, call, *args) -> None:
        if not self.enabled:
            return
        try:
            call(*args)
        except Exception as error:  # noqa: BLE001 - audio must never stop the game
            self.warn(getattr(call, "__name__", "call"), error)
            self.enabled = False

    def read(self, folder: Path, name: str) -> dict:
        path = folder / name
        if not path.is_file():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            self.warn(name, error)
            return {}
        return data if isinstance(data, dict) else {}

    def build(self, code: str):
        sound = self.player.Sound()
        sound.mml(code)
        return sound

    def load(self, folder: Path) -> None:
        for name, code in self.read(folder, "sfx.json").items():
            try:
                self.sfx[name] = self.build(code)
            except Exception as error:  # noqa: BLE001 - skip one bad effect
                self.warn(f"effect {name}", error)
        for name, entry in self.read(folder, "music.json").items():
            try:
                codes = entry["mml"][: len(MUSIC_CHANNELS)]
                sounds = tuple(self.build(code) for code in codes)
                group = entry.get("layer_group")
                loop = bool(entry.get("loop", True))
                self.music[name] = Track(
                    sounds, loop, group if isinstance(group, str) else None
                )
            except Exception as error:  # noqa: BLE001 - skip one bad track
                self.warn(f"track {name}", error)

    def apply_settings(self, settings: Settings) -> None:
        """Set channel volumes from the settings; mute silences without stopping.

        Called once a frame: it also advances the music dip, so the gains are set
        again for every frame of it and once more when it ends.
        """
        duck = 1.0
        if self.duck_age is not None:
            duck = duck_level(self.duck_age)
            self.duck_age += 1
            if self.duck_age >= DUCK_FRAMES:
                self.duck_age = None
        key = (settings.music_volume, settings.sfx_volume, settings.mute, duck)
        if key == self.applied:
            return
        self.applied = key
        self.guard(self.set_gains, *key)

    def set_gains(self, music: int, sfx: int, mute: bool, duck: float = 1.0) -> None:
        for channel in range(SFX_CHANNEL + 1):
            music_channel = channel in MUSIC_CHANNELS
            volume = music if music_channel else sfx
            self.player.channels[channel].gain = (
                0.0
                if mute
                else BASE_GAIN * volume / MAX_VOLUME * (duck if music_channel else 1.0)
            )

    def play_music(self, track_id: str | None) -> None:
        """Cut to a track at once; an unknown id (or None) just stops the music.

        A track in the same layer group as the one playing takes over at its
        position instead of from the top.
        """
        previous, self.current = self.current, track_id
        self.guard(self.start_music, track_id, previous)

    def start_music(self, track_id: str | None, previous: str | None = None) -> None:
        if track_id not in self.music and track_id in FALLBACK:
            self.current = track_id = FALLBACK[track_id]
        track = self.music.get(track_id)
        sec = self.seam(self.music.get(previous), track)
        for channel in MUSIC_CHANNELS:
            self.player.stop(channel)
        if track is None:
            return
        for channel, sound in zip(MUSIC_CHANNELS, track.sounds, strict=False):
            self.player.play(channel, sound, sec=sec, loop=track.loop)

    def seam(self, old: Track | None, new: Track | None) -> float:
        """Where the new track starts: the old one's position when they are layers."""
        if old is None or new is None or old.group is None or old.group != new.group:
            return 0.0
        position = self.player.play_pos(MUSIC_CHANNELS[0])
        return 0.0 if position is None else float(position[1])

    def sync_music(self, wanted: str | None, hold: bool = False) -> None:
        """Switch when the screen's track changes; follow a finished one. While the
        clear is held the change waits for the call that follows it."""
        if hold:
            return
        if wanted != self.target:
            self.target = wanted
            self.play_music(wanted)
        elif self.current in FOLLOW and self.current in self.music:
            self.guard(self.follow)

    def follow(self) -> None:
        if all(self.player.play_pos(ch) is None for ch in MUSIC_CHANNELS):
            self.play_music(FOLLOW[self.current])

    def play_sfx(self, sfx_id: str | None) -> None:
        sound = self.sfx.get(self.variant(sfx_id))
        if sound is None:
            sound = self.sfx.get(sfx_id)
        if sound is not None:
            self.guard(self.player.play, SFX_CHANNEL, sound)
        if sfx_id in DUCKERS and sound is not None:
            self.duck_age = 0  # a new one restarts the dip rather than stacking

    def variant(self, sfx_id: str | None) -> str | None:
        """The next copy of a step sound in the fixed rotation (others unchanged)."""
        copies = [name for name in STEP_VARIANTS.get(sfx_id, ()) if name in self.sfx]
        if sfx_id not in copies:
            return sfx_id
        count = self.steps.get(sfx_id, 0)
        self.steps[sfx_id] = count + 1
        return copies[count % len(copies)]

    def on_transition(
        self, prev: State, result: object, new: State, hold: bool = False
    ) -> str | None:
        """Play the effect for one step of the game and return its id. With `hold`
        the clear effect waits for `release` (the screen holds still a moment)."""
        sfx_id = sfx_for(prev, result, new)
        if hold and sfx_id == "clear":
            self.deferred = sfx_id
        else:
            self.play_sfx(sfx_id)
        return sfx_id

    def release(self) -> None:
        """Play the effect that was waiting for the hold to end."""
        sfx_id, self.deferred = self.deferred, None
        if sfx_id is not None:
            self.play_sfx(sfx_id)
