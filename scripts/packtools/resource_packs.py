"""Lets a new client folder load its resources once instead of twice.

On a first start, the mod Default Options selects the pack's resource packs while the game is loading. The game then
loads everything again, also if these packs were in options.txt already. This gives the folder what the first start of
an earlier one left behind: a note that the packs were selected, and the options that the game made of them.
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from pathlib import Path
from typing import Any

from .busy import state_dir
from .core import Pack

CONFIG = "config/defaultoptions-common.toml"
JOURNAL = "defaultoptions.journal.json"
DONE = "resource-packs"
# The second one lists packs for another game version. The game leaves out a pack that is wrongly in it or missing.
SELECTED = "resourcePacks"
OPTIONS = (SELECTED, "incompatibleResourcePacks")


def reuse(pack: Pack, folder: Path) -> dict[str, str]:
    """The options to start this installed client with. None if this has to be a first start."""
    file = _record(pack)
    kept: dict[str, Any] = json.loads(file.read_text()) if file.is_file() else {}
    wanted = _defaults(folder)
    if not kept or kept["for"] != _packs(folder, wanted) or (folder / JOURNAL).exists():
        return {}
    (folder / JOURNAL).write_text(json.dumps({"journal": [{"id": DONE}]}))
    selected = _with_missing(json.loads(kept["options"][SELECTED]), wanted)
    return {**kept["options"], SELECTED: json.dumps(selected, ensure_ascii=False, separators=(",", ":"))}


def keep(pack: Pack, folder: Path) -> None:
    """Remembers the choice of a client that has stopped."""
    wanted, journal, options = _defaults(folder), folder / JOURNAL, folder / "options.txt"
    if not wanted or not journal.is_file() or f'"{DONE}"' not in journal.read_text() or not options.is_file():
        return
    lines = dict(line.split(":", 1) for line in options.read_text(encoding="utf-8").splitlines() if ":" in line)
    chosen = {name: lines[name] for name in OPTIONS if name in lines}
    if SELECTED in chosen:
        record = {"for": _packs(folder, wanted), "options": chosen}
        _record(pack).write_text(json.dumps(record, indent=2) + "\n")


def _record(pack: Pack) -> Path:
    return state_dir(pack.slug) / "resource-packs.json"


def _defaults(folder: Path) -> list[str]:
    config = folder / CONFIG
    if not config.is_file():
        return []
    return tomllib.loads(config.read_text(encoding="utf-8")).get("defaultResourcePacks", [])


def _packs(folder: Path, wanted: list[str]) -> str:
    """Stands for the packs that Default Options selects, and the files among them."""
    files = sorted((file.name, file.stat().st_size) for file in (folder / "resourcepacks").glob("*"))
    return hashlib.sha256(json.dumps([wanted, files]).encode()).hexdigest()


def _with_missing(selected: list[str], wanted: list[str]) -> list[str]:
    """Adds the packs that were not there last time, because a new mod can bring one. The game skips the others."""
    result, place = list(selected), 0
    for name in wanted:
        found = next((item for item in (name, f"file/{name}") if item in result), None)
        if found is None:
            result.insert(place, name)
            place += 1
        else:
            place = result.index(found) + 1
    return result
