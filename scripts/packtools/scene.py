"""The world of the client profile. It is kept, so that every run shows the same place and nobody waits for it twice.

A new world from the same seed can have other biomes in a large pack, so results from two of them do not compare.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from . import perf
from .core import Pack, check, say
from .instance import discard, install_server, prepare
from .process import Server, free_port

VIEW_CHUNKS = 14  # a little more than the client's renderDistance, so that no terrain is generated while measuring
CENTRE = perf.AREA // 2

RECORD = "scene.json"
# Raise this when build() makes another world for the same settings.
VERSION = 1


@dataclass(frozen=True)
class Scene:
    world: Path
    id: str  # when it was made
    mod_files: dict[str, str]  # of the server that made it


def get(pack: Pack, factor: int, new: bool = False) -> Scene:
    """The kept world, or a new one if there is none for these settings. Needs the lock of the profile folder."""
    folder = pack.run_dir(f"scene-{factor}")
    settings = _settings(pack, factor)
    scene = None if new else _read(folder, settings)
    if scene:
        say(f"[{pack.slug}] using the world from {scene.id}. A new one: --new-scene")
        for line in _changes(pack, scene):
            say(f"  {line}")
        return scene

    say(f"[{pack.slug}] building the world...")
    built = build(pack, factor)
    discard(folder)
    prepare(folder, fresh=True)
    shutil.move(built, folder / "world")
    scene = Scene(folder / "world", datetime.now().strftime("%Y%m%d-%H%M%S"), _server_mods(pack))
    record = {"id": scene.id, "settings": settings, "mod_files": scene.mod_files}
    # Last, so that a folder with this file is complete.
    (folder / RECORD).write_text(json.dumps(record, indent=2) + "\n")
    return scene


def _read(folder: Path, settings: dict[str, Any]) -> Scene | None:
    file, world = folder / RECORD, folder / "world"
    if not file.is_file() or not (world / "level.dat").is_file():
        return None
    record = json.loads(file.read_text())
    return Scene(world, record["id"], record["mod_files"]) if record["settings"] == settings else None


def _settings(pack: Pack, factor: int) -> dict[str, Any]:
    """What the world depends on, apart from the mods."""
    return {
        "version": VERSION,
        "minecraft": pack.mc_version,
        "loader": pack.loader[0],
        "load": factor,
        "properties": perf.WORLD,
        "view": VIEW_CHUNKS,
        "area": perf.AREA,
        "mobs": [perf.MOBS_PER_LOAD, *perf.MOBS],
    }


def _server_mods(pack: Pack) -> dict[str, str]:
    return {project.name: perf.file_name(project) for project in pack.projects if project.side != "CLIENT"}


def _changes(pack: Pack, scene: Scene) -> list[str]:
    now = _server_mods(pack)
    lines = [
        f"{label} since that world was made ({len(names)}): {', '.join(sorted(names))}"
        for label, names in (("Added", now.keys() - scene.mod_files.keys()), ("Removed", scene.mod_files.keys() - now))
        if names
    ]
    return [*lines, "Terrain of added mods is not in it, so use --new-scene to measure that."] if lines else []


def build(pack: Pack, factor: int) -> Path:
    """A world with the mobs of the server profile, and the player's place among them.

    The server makes it, because a world that Packops creates allows no commands.
    """
    folder = pack.run_dir("profile")
    install_server(pack, folder, free_port(), {**perf.WORLD, "gamemode": "creative"}, fresh=True)
    with Server(pack, folder, folder / "logs" / "world.log") as server:
        server.wait_until_ready()
        areas = view_areas()
        for area in areas:
            server.send(f"forceload add {area}")
        # The server only answers once all of it is generated.
        server.run("forceload query", "force loaded", 420)
        for area in areas:
            server.send(f"forceload remove {area}")
        perf.Load(server, factor).prepare()
        server.send("gamerule spawnRadius 0")
        server.run(
            f"execute positioned {CENTRE} 0 {CENTRE} positioned over motion_blocking run setworldspawn ~ ~ ~ 0",
            "Set the world spawn point",
        )
        server.stop()
    world = folder / "world"
    check((world / "level.dat").is_file(), f"The server saved no world in {world}.")
    return world


def view_areas() -> list[str]:
    """What the player sees, in the block coordinates of four `forceload add`, which takes 256 chunks at most."""
    middle = CENTRE // 16
    halves = ((middle - VIEW_CHUNKS, middle - 1), (middle, middle + VIEW_CHUNKS))
    return [f"{x1 * 16} {z1 * 16} {x2 * 16} {z2 * 16}" for x1, x2 in halves for z1, z2 in halves]
