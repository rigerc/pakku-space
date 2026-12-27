"""Reads worlds, and copies one that somebody played, to profile the copy. The original is never changed."""

from __future__ import annotations

import fcntl
import gzip
import re
import shutil
import struct
import zlib
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .core import SetupError

LOCK = "session.lock"
SPARE_BYTES = 1024**3
MAX_DEPTH = 512

# How NBT stores its numbers, by type.
NUMBERS = {1: ">b", 2: ">h", 3: ">i", 4: ">q", 5: ">f", 6: ">d"}
ARRAY_ITEMS = {7: 1, 11: 4, 12: 8}

# The tag in a chunk that says how far it is generated.
STATUS = b"\x08\x00\x06Status"
# A list of names. Only biomes have one: a palette of blocks is a list of compounds.
BIOMES = b"\x09\x00\x07palette\x08"
SECTOR = 4096


@dataclass(frozen=True)
class PlayedWorld:
    folder: Path
    played: int  # when it was last saved, in milliseconds since 1970
    dimension: str
    x: int
    z: int

    @property
    def slug(self) -> str:
        """A name for a folder with results."""
        return folder_name(self.folder)

    def describe(self) -> dict[str, Any]:
        return {"folder": str(self.folder), "played": self.played}


def folder_name(world: Path) -> str:
    return re.sub(r"[^\w-]+", "-", world.resolve().name).strip("-") or "world"


def read(folder: Path) -> PlayedWorld:
    """The world and the place where its player left it, or its spawn point if nobody did."""
    folder = folder.resolve()
    if not (folder / "level.dat").is_file():
        raise SetupError(f"{folder} is not a Minecraft world: it has no level.dat.")
    level = _read_nbt(folder / "level.dat").get("Data", {})
    # A world of a server keeps its players apart.
    players = sorted((folder / "playerdata").glob("*.dat"), key=lambda file: file.stat().st_mtime)
    player = level.get("Player") or (_read_nbt(players[-1]) if players else {})
    dimension, (x, _, z) = "minecraft:overworld", (level.get("SpawnX", 0), 0, level.get("SpawnZ", 0))
    if len(player.get("Pos", ())) == 3:
        dimension, (x, _, z) = player.get("Dimension", dimension), player["Pos"]
    if not isinstance(dimension, str) or not re.fullmatch(r"[a-z0-9_.-]+:[a-z0-9_./-]+", dimension):
        raise SetupError(f"{folder} has a player in an unknown dimension: {dimension}")
    return PlayedWorld(folder, level.get("LastPlayed", 0), dimension, int(x // 1), int(z // 1))


def spawn(folder: Path) -> tuple[int, int]:
    level = _read_nbt(folder / "level.dat").get("Data", {})
    return level.get("SpawnX", 0), level.get("SpawnZ", 0)


def overworld_generator(folder: Path) -> dict[str, Any]:
    """What makes the terrain of the overworld, as the game saved it."""
    settings = _read_nbt(folder / "level.dat").get("Data", {}).get("WorldGenSettings", {})
    return settings.get("dimensions", {}).get("minecraft:overworld", {}).get("generator", {})


def copy(world: PlayedWorld, target: Path) -> None:
    require_closed(world.folder)
    size = sum(file.stat().st_size for file in world.folder.rglob("*") if file.is_file())
    target.parent.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(target.parent).free
    if size + SPARE_BYTES > free:
        raise SetupError(f"The copy of {world.folder} takes {size >> 20} MB, but only {free >> 20} MB is free.")
    copy_files(world.folder, target)


def copy_files(world: Path, target: Path) -> None:
    shutil.copytree(world, target, ignore=shutil.ignore_patterns(LOCK))


def require_closed(folder: Path) -> None:
    """A game that has the world open keeps this file locked. A copy made meanwhile could be broken."""
    file = folder / LOCK
    if not file.is_file():
        return
    with file.open("rb") as stream:
        try:
            fcntl.lockf(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            raise SetupError(f"A game has {folder} open. Close that world first.") from None


# --- chunks ---------------------------------------------------------------------------------------


def unfinished(regions: Path, chunks: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """Those of these chunks that are missing, or that Minecraft has not generated to the end."""
    return [chunk for chunk, data in _read_chunks(regions, chunks) if _status(data) != "minecraft:full"]


def biomes(regions: Path, chunks: Iterable[tuple[int, int]]) -> dict[str, int]:
    """The biomes in these chunks, each with the number of chunks that have it."""
    found: Counter[str] = Counter()
    for _, data in _read_chunks(regions, chunks):
        found.update(_biomes(data or b""))
    return dict(sorted(found.items()))


def _read_chunks(regions: Path, chunks: Iterable[tuple[int, int]]) -> Iterator[tuple[tuple[int, int], bytes | None]]:
    by_file = defaultdict(list)
    for x, z in chunks:
        by_file[x >> 5, z >> 5].append((x, z))
    for (x, z), wanted in by_file.items():
        file = regions / f"r.{x}.{z}.mca"
        region = file.read_bytes() if file.is_file() else b""
        for chunk in wanted:
            yield chunk, _chunk(file, region, *chunk)


def _chunk(file: Path, region: bytes, x: int, z: int) -> bytes | None:
    """The tags of a chunk, or None if it is not there or cannot be read."""
    try:
        (entry,) = struct.unpack_from(">I", region, 4 * ((x & 31) + (z & 31) * 32))
        if entry == 0:
            return None
        start = (entry >> 8) * SECTOR
        length, kind = struct.unpack_from(">IB", region, start)
        data = region[start + 5 : start + 4 + length]
        if kind & 128:
            # Too large for the region file, so it has a file of its own.
            data = file.with_name(f"c.{x}.{z}.mcc").read_bytes()
        match kind & 127:
            case 1:
                return gzip.decompress(data)
            case 2:
                return zlib.decompress(data)
            case 3:
                return data
            case _:
                return None
    except (OSError, EOFError, ValueError, struct.error, zlib.error):
        return None


def _status(data: bytes | None) -> str | None:
    """How far a chunk is generated."""
    if data is None:
        return None
    try:
        # Reading only this tag is 20 times faster. Mods can use the same name deeper in the chunk.
        if data.count(STATUS) == 1:
            return _text(data, data.index(STATUS) + len(STATUS))[0]
        return _value(data, 3 + int.from_bytes(data[1:3]), 10, 0)[0].get("Status")
    except (ValueError, IndexError, KeyError, struct.error):
        return None


def _biomes(data: bytes) -> set[str]:
    names = set()
    at = data.find(BIOMES)
    while at >= 0:
        at += len(BIOMES)
        (count,) = struct.unpack_from(">i", data, at)
        at += 4
        for _ in range(count):
            name, at = _text(data, at)
            names.add(name)
        at = data.find(BIOMES, at)
    return names


# --- NBT, the format of Minecraft's saves ---------------------------------------------------------


def _read_nbt(file: Path) -> dict[str, Any]:
    try:
        data = gzip.decompress(file.read_bytes())
        # The outer tag is a compound with a name, which is empty.
        start = 3 + int.from_bytes(data[1:3])
        if data[0] != 10:
            raise ValueError("no compound")
        return _value(data, start, 10, 0)[0]
    except (OSError, EOFError, ValueError, IndexError, KeyError, struct.error) as error:
        raise SetupError(f"{file} cannot be read: {error}") from error


def _value(data: bytes, at: int, kind: int, depth: int) -> tuple[Any, int]:
    """The value at this position, and the position after it."""
    if depth > MAX_DEPTH:
        raise ValueError("nested too deeply")
    if kind in NUMBERS:
        return struct.unpack_from(NUMBERS[kind], data, at)[0], at + struct.calcsize(NUMBERS[kind])
    if kind == 8:
        return _text(data, at)
    if kind == 9:
        item, (count,) = data[at], struct.unpack_from(">i", data, at + 1)
        at, items = at + 5, []
        for _ in range(count):
            value, at = _value(data, at, item, depth + 1)
            items.append(value)
        return items, at
    if kind == 10:
        values = {}
        while (item := data[at]) != 0:
            name, at = _text(data, at + 1)
            values[name], at = _value(data, at, item, depth + 1)
        return values, at + 1
    # Arrays hold nothing that is needed here.
    (count,) = struct.unpack_from(">i", data, at)
    return None, at + 4 + count * ARRAY_ITEMS[kind]


def _text(data: bytes, at: int) -> tuple[str, int]:
    (length,) = struct.unpack_from(">H", data, at)
    return data[at + 2 : at + 2 + length].decode(errors="replace"), at + 2 + length
