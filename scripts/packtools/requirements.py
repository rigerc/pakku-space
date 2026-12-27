"""Finds mods that need another mod that the pack lacks. The loader would refuse to start."""

from __future__ import annotations

import io
import tomllib
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .core import Pack

# Where each loader looks for a mod's details. Fabric's differ, and are not read.
DETAILS = {"neoforge": "META-INF/neoforge.mods.toml", "forge": "META-INF/mods.toml"}
# Always there, or not a mod.
BUILT_IN = {"minecraft", "neoforge", "forge", "fml", "java", "mixinextras"}
# Mods hold their libraries as jars in different folders there.
NESTED = "META-INF/"


@dataclass
class ModFile:
    name: str
    side: str
    provides: set[str] = field(default_factory=set)
    # The mod, what it needs, and on which side.
    needs: list[tuple[str, str, str]] = field(default_factory=list)


def missing(pack: Pack) -> list[str]:
    """The downloaded mods whose required mods are not in the pack, for the server and for the client."""
    details = DETAILS.get(pack.loader[0])
    if details is None:
        return []
    mods = [_read(path, side, details) for path, side in _jars(pack)]
    problems: dict[str, list[str]] = {}
    for side in ("SERVER", "CLIENT"):
        here = [mod for mod in mods if mod.side in (side, "BOTH")]
        provided = BUILT_IN.union(*(mod.provides for mod in here))
        elsewhere = set().union(*(mod.provides for mod in mods))
        for mod in here:
            for user, need, where in mod.needs:
                if where in (side, "BOTH") and need not in provided:
                    only = f", which is in the pack, but not on the {side.lower()}" if need in elsewhere else ""
                    problems.setdefault(f"{mod.name}: {user} needs the mod {need}{only}", []).append(side.lower())
    return [f"{problem} ({' and '.join(sides)})" for problem, sides in problems.items()]


def _jars(pack: Pack) -> Iterator[tuple[Path, str]]:
    client_has_all = bool(pack.config.get("export_server_side_projects_to_client"))
    for project in pack.projects:
        if project.type == "MOD" and project.exported:
            folder = pack.dir / pack.folder("MOD")
            # The platforms can have different files, of which Pakku downloads one.
            for name in {file["file_name"] for file in project.files}:
                if (folder / name).is_file():
                    yield folder / name, "BOTH" if project.side == "SERVER" and client_has_all else project.side
    for kind, side in (("overrides", "BOTH"), ("server-overrides", "SERVER"), ("client-overrides", "CLIENT")):
        for path in sorted((pack.dir / ".pakku" / kind / "mods").glob("*.jar")):
            yield path, side


def _read(path: Path, side: str, details: str) -> ModFile:
    mod = ModFile(path.name, side)
    with path.open("rb") as stream:
        _read_jar(stream, mod, details)
    return mod


def _read_jar(stream: Any, mod: ModFile, details: str, nested: bool = False) -> None:
    try:
        with zipfile.ZipFile(stream) as jar:
            names = set(jar.namelist())
            if details in names:
                _read_details(jar.read(details).decode("utf-8", errors="replace"), mod, nested)
            for name in names:
                if name.startswith(NESTED) and name.endswith(".jar"):
                    _read_jar(io.BytesIO(jar.read(name)), mod, details, nested=True)
    except zipfile.BadZipFile:
        # Whether a download is intact is checked with its hash.
        return


def _read_details(text: str, mod: ModFile, nested: bool) -> None:
    try:
        details = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        # The loader reads more than the standard allows. It decides then, when the game starts.
        return
    mod.provides |= {str(entry["modId"]).lower() for entry in details.get("mods", []) if "modId" in entry}
    if nested:
        # It may be for another version or loader, and then the loader does not use it.
        return
    dependencies = details.get("dependencies")
    for user, needs in dependencies.items() if isinstance(dependencies, dict) else ():
        for need in needs if isinstance(needs, list) else ():
            # NeoForge has a type, and Forge had a switch. NeoForge takes a need without a type as required.
            required = str(need.get("type", "required" if need.get("mandatory", True) else "optional")).lower()
            if required == "required" and "modId" in need:
                where = str(need.get("side", "BOTH")).upper()
                mod.needs.append((user, str(need["modId"]).lower(), where))
