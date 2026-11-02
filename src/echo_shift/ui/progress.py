"""Small local save: unlocked chambers, goals met and player settings."""

import contextlib
import json
import logging
import os
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from echo_shift.paths import user_data_dir
from echo_shift.ui import controls
from echo_shift.ui.layout import TEXT_SIZES

logger = logging.getLogger(__name__)

VERSION = 2
MAX_VOLUME = 7
GOAL_KEYS = ("turns", "recorded")
SAVE_NAME = "progress.json"
BACKUP_NAME = "progress.bak.json"

_warned = False


@dataclass
class Settings:
    music_volume: int = MAX_VOLUME
    sfx_volume: int = MAX_VOLUME
    mute: bool = False
    reduced_motion: bool = False
    crt: bool = False
    reduce_flashing: bool = False
    text_size: str = "normal"


@dataclass
class Progress:
    unlocked: int = 1
    goals: dict[str, dict[str, bool]] = field(default_factory=dict)
    settings: Settings = field(default_factory=Settings)
    bindings: dict[str, list[str]] = field(default_factory=dict)
    version: int = VERSION


def _int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _goals(value: object) -> dict[str, dict[str, bool]]:
    goals: dict[str, dict[str, bool]] = {}
    if not isinstance(value, dict):
        return goals
    for chamber, entry in value.items():
        if not (
            isinstance(chamber, str)
            and chamber.isascii()
            and chamber.isdigit()
            and int(chamber) > 0
        ):
            continue
        if not isinstance(entry, dict):
            continue
        goals[chamber] = {key: entry.get(key) is True for key in GOAL_KEYS}
    return goals


def _settings(value: object) -> Settings:
    settings = Settings()
    if not isinstance(value, dict):
        return settings
    for name in ("music_volume", "sfx_volume"):
        found = value.get(name)
        if _int(found) and 0 <= found <= MAX_VOLUME:
            setattr(settings, name, found)
    for name in ("mute", "reduced_motion", "crt", "reduce_flashing"):
        found = value.get(name)
        if isinstance(found, bool):
            setattr(settings, name, found)
    if value.get("text_size") in TEXT_SIZES:
        settings.text_size = value["text_size"]
    return settings


def _bindings(value: object) -> dict[str, list[str]]:
    return {i: list(keys) for i, keys in controls.clean_overrides(value).items()}


def _read(path: Path) -> dict | None:
    """The save as a dict, None when the file is absent.

    Raises ValueError when it exists but cannot be trusted: not UTF-8 JSON, not
    an object, or written by a newer build than this one. Any other OSError (a
    file briefly locked by a scanner or sync client) says nothing about the
    contents and is left to the caller.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if not isinstance(data, dict):
        raise ValueError("save is not an object")  # noqa: TRY004
    version = data.get("version")
    if _int(version) and version > VERSION:
        raise ValueError(f"save version {version} is newer than {VERSION}")
    return data


def _set_aside(path: Path) -> bool:
    """Rename an unreadable save to progress.corrupt-<timestamp>.json, warn once.

    False when it could not be moved."""
    global _warned
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = path.with_name(f"progress.corrupt-{stamp}.json")
    count = 1
    while target.exists():
        count += 1
        target = path.with_name(f"progress.corrupt-{stamp}-{count}.json")
    try:
        os.replace(path, target)
        moved = f"moved to {target.name}"
    except OSError:
        moved = "and could not be moved aside"
        target = None
    if not _warned:
        _warned = True
        logger.warning("Unreadable save %s: %s", path.name, moved)
    return target is not None


def load(level_count: int, directory: Path | None = None) -> Progress:
    """Read the save, falling back to defaults field by field.

    An unreadable save is set aside, never overwritten; the last good backup is
    tried before defaults.
    """
    directory = directory or user_data_dir()
    path = directory / SAVE_NAME
    try:
        data = _read(path)
    except ValueError:
        _set_aside(path)
        data = None
    except OSError:
        data = None  # locked for now: leave it alone and use the backup
    if data is None:
        try:
            data = _read(directory / BACKUP_NAME)
        except (ValueError, OSError):
            data = None
    if data is None:
        return Progress()
    unlocked = data.get("unlocked")
    return Progress(
        unlocked=max(1, min(unlocked, level_count)) if _int(unlocked) else 1,
        goals=_goals(data.get("goals")),
        settings=_settings(data.get("settings")),
        bindings=_bindings(data.get("bindings")),
    )


def save(progress: Progress, directory: Path | None = None) -> None:
    """Write the save atomically, keeping the previous good file as the backup."""
    path = (directory or user_data_dir()) / SAVE_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {**asdict(progress), "version": VERSION}
    handle, name = tempfile.mkstemp(dir=path.parent, prefix="progress-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(record) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        try:
            good = _read(path) is not None
        except ValueError:
            good = False
            if not _set_aside(path):  # never overwrite what could not be moved
                raise OSError(f"{path.name} is unreadable and could not be set aside")
        except OSError:
            good = False  # locked just now: no backup this time
        if good:
            os.replace(path, path.with_name(BACKUP_NAME))
        os.replace(name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(name)
        raise


def cleared(progress: Progress, number: int) -> bool:
    """A chamber counts as cleared once it has a goals entry or the next is open."""
    return number < progress.unlocked or str(number) in progress.goals


def record_goals(
    progress: Progress, number: int, *, turns: bool, recorded: bool
) -> bool:
    """Note a clear and the goals it met; a goal, once met, is never removed.

    Returns True when the entry changed, so the caller knows to save. Goals never
    affect which chambers are unlocked.
    """
    old = progress.goals.get(str(number), {})
    new = {
        "turns": turns or old.get("turns", False),
        "recorded": recorded or old.get("recorded", False),
    }
    if old == new:
        return False
    progress.goals[str(number)] = new
    return True
