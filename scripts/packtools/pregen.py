"""just pregen: makes a world on a server of its own, lets Distant Horizons generate it in advance, and zips it."""

from __future__ import annotations

import json
import math
import re
import secrets
import shutil
import sqlite3
import time
import zipfile
from collections.abc import Iterator, Sequence
from contextlib import closing
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any

from . import build, core, worlds
from .core import ROOT, CheckFailed, Pack, SetupError, check, say, tail
from .instance import discard, install_server, locked
from .process import Server, free_port

OVERWORLD, NETHER, END = "minecraft:overworld", "minecraft:the_nether", "minecraft:the_end"
FOLDERS = {OVERWORLD: ".", NETHER: "DIM-1", END: "DIM1"}
SLUGS = {"distanthorizons", "distant-horizons"}

GAME_ID = re.compile(r"[a-z0-9_.-]+:[a-z0-9_-][a-z0-9_/-]*")
# The world types that differ only in the shape of the terrain, with the noise settings that make it.
TERRAIN = {
    "minecraft:normal": "minecraft:overworld",
    "minecraft:large_biomes": "minecraft:large_biomes",
    "minecraft:amplified": "minecraft:amplified",
}
# Minecraft's own type with a single biome always takes plains on a server, so --biome brings a type of its own.
SINGLE_BIOME = "packtools:single_biome"
BIOME_PACK = "packtools-single-biome"
# Minecraft then makes a normal world, and only writes this to the log.
UNKNOWN_TYPE = "Failed to parse level-type"
UNKNOWN_BIOME = r"Unbound values in registry [^\n]*worldgen/biome\]: \[[^\]\n]*\b"

# Distant Horizons refuses a smaller one.
MIN_RADIUS = 32
# It works in sections of 4 by 4 chunks.
SECTION = 4

# INTERNAL_SERVER is the only mode that also saves the chunks. The others make distant terrain only.
SETTINGS = {
    "generation.chunkMode": ("chunkGeneratorMode", "INTERNAL_SERVER"),
    "generation.plan": ("generatorPlan", "CHUNKS_ONLY"),
}
# Turbo for Distant Horizons would take over, and save no chunks while Distant Horizons reports success.
TURBO_CONFIG = "config/dhturbo-common.toml"
TURBO_OFF = 'generator = "DISTANT_HORIZONS"'

# Measured on lunarshore: 12 to 19 KB for a chunk with its distant terrain.
BYTES_PER_CHUNK = 20_000
SPARE_BYTES = 3 * 1024**3

RECORD = "pregen.json"
# Large packs keep the server busy for a minute after it says that it is done.
ANSWER_SECONDS = 300
SAVE_SECONDS = 300
STALLED_SECONDS = 600
POLL_SECONDS = 2.0
REPORT_SECONDS = 30.0
SETTLE_SECONDS = 5.0
# Distant Horizons says that it is done while its last sections still run, and skips those that take too long.
PASSES = 2
LOADED_AT_ONCE = 64

ENDED = re.compile(r"Pregen is (?:complete|cancelled)|Pregen failed[^\n]*|Pregen is already running")
STATUS = re.compile(r"Generated radius: [^\n]*")


@dataclass(frozen=True)
class Settings:
    """How Minecraft makes the world. None leaves it to the pack's server.properties, or else to the game."""

    seed: str | None = None
    world_type: str | None = None
    biome: str | None = None
    structures: bool | None = None

    def __str__(self) -> str:
        parts = [f"seed {self.seed}"]
        parts += [f"world type {self.world_type}"] if self.world_type else []
        parts += [f"biome {self.biome}"] if self.biome else []
        parts += [f"{'' if self.structures else 'no '}structures"] if self.structures is not None else []
        return ", ".join(parts)


class WrongWorld(SetupError):
    """Minecraft or a mod made another kind of world than the one that was asked for."""


@dataclass(frozen=True)
class Area:
    """What `/dh pregen start` generates around a block: a square of sections."""

    dimension: str
    x: int
    z: int
    radius: int

    def sections(self) -> Iterator[tuple[int, int]]:
        across = math.ceil(self.radius / 2)
        reach = range(-((across - 1) // 2), across // 2 + 1)
        size = SECTION * 16
        return ((self.x // size + dx, self.z // size + dz) for dx in reach for dz in reach)

    def chunks(self) -> Iterator[tuple[int, int]]:
        inner = range(SECTION)
        return ((x * SECTION + dx, z * SECTION + dz) for x, z in self.sections() for dx in inner for dz in inner)

    @property
    def command(self) -> str:
        return f"dh pregen start {self.dimension} {self.x} {self.z} {self.radius}"


def game_id(text: str) -> str:
    """Minecraft's own names work without its namespace, as in commands."""
    return text if ":" in text else f"minecraft:{text}"


def pregen(
    pack: Pack, name: str, settings: Settings, radius: int, dimensions: Sequence[str], *, zipped: bool = True
) -> None:
    """Makes the world, or continues one that was interrupted, and moves it to worlds/ once it is complete."""
    dimensions = list(dict.fromkeys(dimensions))
    require_valid(pack, name, settings, radius, dimensions)
    target, folder = core.WORLDS / pack.slug / name, pack.run_dir("pregen", name)
    with locked(pack.run_dir(".pregen.lock")):
        for path in (target, *([archive(pack, name)] if zipped else [])):
            if path.exists():
                raise SetupError(f"{shown(path)} exists already. Choose another name with --name, or move it away.")
        settings, begun = chosen(folder, settings), is_begun(folder)
        needed = math.ceil(radius / 2) ** 2 * SECTION**2 * len(dimensions) * BYTES_PER_CHUNK * (2 if zipped else 1)
        folder.parent.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(folder.parent).free
        if free < needed + SPARE_BYTES:
            raise SetupError(
                f"This may take {needed / 1e9:.1f} GB and leaves {SPARE_BYTES / 1e9:.1f} GB spare, "
                f"but only {free / 1e9:.1f} GB is free. Choose a smaller --radius, or free some space."
                + (" Without the zip file it takes half: --no-zip." if zipped else "")
            )
        build.export_if_changed(pack)
        install_server(pack, folder, free_port(), server_settings(settings), fresh=not begun)
        write_record(folder, {"pack": pack.slug, "version": pack.version, **asdict(settings)})
        if settings.biome and not begun:
            write_biome_pack(folder / "world", settings)
        turn_off_turbo(folder / TURBO_CONFIG)
        log = pack.run_dir("pregen", f"{name}.log")
        say(f"[{pack.slug}] making '{name}' with {settings}. The server's log: {shown(log)}")
        try:
            areas = generate(pack, folder, log, settings, radius, dimensions)
        except WrongWorld:
            # Nothing is generated yet, and the next run must not continue the wrong world.
            discard(folder)
            raise
        # Only now: a running server has not written every chunk, not even after 'save-all flush'.
        for area in areas:
            verify(folder / "world", area)
        mods = sorted(path.name for path in (folder / "mods").glob("*.jar"))
        write_record(folder, {"areas": [asdict(area) for area in areas], "mods": mods})
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(folder / RECORD, folder / "world" / RECORD)
        (folder / "world").rename(target)
        discard(folder)
    say(f"[{pack.slug}] the world is complete: {shown(target)}")
    say("  To play it, copy the folder into saves/ of the game, or use it as the world/ of a server.")
    if zipped:
        zip_world(pack, name)


def archive(pack: Pack, name: str) -> Path:
    return core.WORLDS / pack.slug / f"{name}.zip"


def zip_world(pack: Pack, name: str) -> None:
    """Packs a finished world into a file next to it, with the world's folder in it, as saves/ needs it."""
    require_name(name)
    world, target = core.WORLDS / pack.slug / name, archive(pack, name)
    with locked(pack.run_dir(".pregen.lock")):
        if not (world / "level.dat").is_file():
            raise SetupError(f"There is no world at {shown(world)}.")
        if target.exists():
            raise SetupError(f"{shown(target)} exists already. Move it away to make a new one.")
        worlds.require_closed(world)
        files = [path for path in sorted(world.rglob("*")) if path != world / worlds.LOCK]
        size, free = sum(path.stat().st_size for path in files), shutil.disk_usage(world).free
        if free < size + SPARE_BYTES:
            raise SetupError(
                f"The zip file may take {size / 1e9:.1f} GB and leaves {SPARE_BYTES / 1e9:.1f} GB spare, "
                f"but only {free / 1e9:.1f} GB is free. Free some space, then run: just zip-world {pack.slug} {name}"
            )
        say(f"Zipping {shown(world)} ({size / 1e9:.1f} GB)...")
        # An interrupted run must not leave something that looks like a complete file.
        part = target.with_suffix(".zip.part")
        try:
            # Most of a world is compressed already: a higher level takes longer and saves nothing.
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as content:
                for path in files:
                    content.write(path, path.relative_to(world.parent))
            part.rename(target)
        finally:
            part.unlink(missing_ok=True)
    say(f"[{pack.slug}] zipped: {shown(target)} ({target.stat().st_size / 1e9:.1f} GB). Unzip it in saves/ to play it.")


def require_name(name: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_][\w-]*", name, re.ASCII):
        raise SetupError(f"'{name}' is not a valid name: use letters, digits, dashes and underscores.")


def require_valid(pack: Pack, name: str, settings: Settings, radius: int, dimensions: Sequence[str]) -> None:
    require_name(name)
    # It ends up in server.properties, where a backslash starts an escape.
    if settings.seed is not None and not re.fullmatch(r"[!-\[\]-~]([ -\[\]-~]*[!-\[\]-~])?", settings.seed):
        raise SetupError("--seed takes a number or plain text, without a backslash.")
    for option, value in (("--world-type", settings.world_type), ("--biome", settings.biome)):
        if value is not None and not GAME_ID.fullmatch(value):
            raise SetupError(f"{option} takes an ID like minecraft:desert, not '{value}'.")
    if settings.biome and settings.world_type not in (None, *TERRAIN):
        raise SetupError(f"--biome works with these world types only: {', '.join(TERRAIN)}.")
    if radius < MIN_RADIUS:
        raise SetupError(f"--radius takes {MIN_RADIUS} or more: Distant Horizons refuses less.")
    for dimension in dimensions:
        if not GAME_ID.fullmatch(dimension):
            raise SetupError(f"'{dimension}' is not a dimension. Write it like {NETHER}.")
    if not any(SLUGS & set(project.raw.get("slug", {}).values()) for project in pack.projects if project.exported):
        raise SetupError(f"{pack.slug} has no Distant Horizons, which generates the world.")


def server_settings(settings: Settings) -> dict[str, str]:
    world_type = SINGLE_BIOME if settings.biome else settings.world_type
    made = {"level-seed": settings.seed or ""}
    if world_type:
        made["level-type"] = world_type.replace(":", "\\:")
    if settings.structures is not None:
        made["generate-structures"] = str(settings.structures).lower()
    return {
        "level-name": "world",
        **made,
        "online-mode": "false",
        # Generating keeps the server busy, which its watchdog would take for a crash.
        "max-tick-time": "-1",
        "pause-when-empty-seconds": "-1",
        # The check cannot read the other format.
        "region-file-compression": "deflate",
    }


# --- what an interrupted run left ----------------------------------------------------------------


def read_record(folder: Path) -> dict[str, Any]:
    file = folder / RECORD
    return json.loads(file.read_text()) if file.is_file() else {}


def write_record(folder: Path, changes: dict[str, Any]) -> None:
    (folder / RECORD).write_text(json.dumps(read_record(folder) | changes, indent=2) + "\n")


def is_begun(folder: Path) -> bool:
    return any((folder / "world" / name).is_file() for name in ("level.dat", "level.dat_old"))


def chosen(folder: Path, wanted: Settings) -> Settings:
    """The settings of the world that is already there, or the wanted ones, with a random seed if there is none."""
    if not is_begun(folder):
        return replace(wanted, seed=wanted.seed or str(secrets.randbits(64) - 2**63))
    record = read_record(folder)
    started = Settings(**{field.name: record.get(field.name) for field in fields(Settings)})
    if any(value not in (None, getattr(started, name)) for name, value in asdict(wanted).items()):
        raise SetupError(
            f"{shown(folder)} holds an unfinished world with {started}. "
            "Leave out the options for these to continue it, or choose another --name."
        )
    say(f"Continuing the world in {shown(folder)}.")
    return started


def turn_off_turbo(config: Path) -> None:
    """Without the mod, nothing reads this file."""
    text = config.read_text() if config.is_file() else ""
    text, changes = re.subn(r"^\s*generator\s*=.*$", TURBO_OFF, text, flags=re.MULTILINE)
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(text if changes else f"{TURBO_OFF}\n{text}")


# --- the kind of world ---------------------------------------------------------------------------


def write_biome_pack(world: Path, settings: Settings) -> None:
    """A data pack with a world type that has this biome everywhere. The Nether and the End are Minecraft's own."""

    def dimension(name: str, noise: str, biomes: dict[str, str]) -> dict[str, Any]:
        return {"type": name, "generator": {"type": "minecraft:noise", "settings": noise, "biome_source": biomes}}

    assert settings.biome
    terrain = TERRAIN[settings.world_type or "minecraft:normal"]
    dimensions = {
        OVERWORLD: dimension(OVERWORLD, terrain, {"type": "minecraft:fixed", "biome": settings.biome}),
        NETHER: dimension(NETHER, "minecraft:nether", {"type": "minecraft:multi_noise", "preset": "minecraft:nether"}),
        END: dimension(END, "minecraft:end", {"type": "minecraft:the_end"}),
    }
    folder = world / "datapacks" / BIOME_PACK
    namespace, _, path = SINGLE_BIOME.partition(":")
    file = folder / "data" / namespace / "worldgen" / "world_preset" / f"{path}.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"dimensions": dimensions}, indent=2) + "\n")
    about = {"description": f"Only {settings.biome}", "pack_format": 48, "supported_formats": [48, 9999]}
    (folder / "pack.mcmeta").write_text(json.dumps({"pack": about}, indent=2) + "\n")


def require_kind(server: Server, settings: Settings) -> None:
    """Minecraft reports no error when it makes another world than the one that was asked for."""
    if UNKNOWN_TYPE in server.text():
        raise WrongWorld(f"This pack has no world type {settings.world_type}.")
    generator = worlds.overworld_generator(server.folder / "world")
    noise = TERRAIN.get(settings.world_type or "")
    if noise not in (None, generator.get("settings")):
        raise WrongWorld(f"The world did not get the type {settings.world_type}. Another mod or data pack decides it.")
    biome = generator.get("biome_source", {}).get("biome")
    if settings.biome not in (None, biome):
        raise WrongWorld(f"The world did not get the biome {settings.biome}. Another mod or data pack decides it.")


# --- generating ----------------------------------------------------------------------------------


def generate(
    pack: Pack, folder: Path, log: Path, settings: Settings, radius: int, dimensions: Sequence[str]
) -> list[Area]:
    with Server(pack, folder, log) as server:
        say("Starting the server. Large packs take a few minutes...")
        try:
            server.wait_until_ready()
        except CheckFailed:
            if settings.biome and re.search(UNKNOWN_BIOME + re.escape(settings.biome) + r"[,\]]", server.text()):
                raise WrongWorld(f"This pack has no biome {settings.biome}.") from None
            raise
        try:
            server.run("list", "players online", ANSWER_SECONDS)
            configure(server)
            save(server)
            require_kind(server, settings)
            areas = [area_around(folder / "world", dimension, radius) for dimension in dimensions]
            for area in areas:
                fill(server, area)
        except WrongWorld:
            raise
        except BaseException:
            # Also after Ctrl-C: the world has to be saved, so that the next run can continue it.
            if server.process.poll() is None:
                say(f"Stopping the server. To continue later, run the same command. The world is in {shown(folder)}.")
                server.send("dh pregen stop")
                server.stop()
            raise
        server.stop()
    return areas


def configure(server: Server) -> None:
    """Distant Horizons does not answer these commands in the console, but writes them to its file."""
    file = server.folder / "config" / "DistantHorizons.toml"
    for option, (_, value) in SETTINGS.items():
        server.send(f"dh config {option} {value}")
    deadline = time.monotonic() + 30
    while missing := missing_settings(file):
        check(
            time.monotonic() < deadline,
            f"Distant Horizons did not take over: {', '.join(missing)}\n{tail(server.log)}",
        )
        time.sleep(0.5)


def missing_settings(file: Path) -> list[str]:
    text = file.read_text() if file.is_file() else ""
    wanted = [f'{key} = "{value}"' for key, value in SETTINGS.values()]
    lines = {line.strip() for line in text.splitlines()}
    return [line for line in wanted if line not in lines]


def save(server: Server) -> None:
    server.run("save-all flush", "Saved the game", SAVE_SECONDS)


def area_around(world: Path, dimension: str, radius: int) -> Area:
    """Around the spawn point, which a pack can place far from 0,0. The Nether is 8 times smaller."""
    spawn = worlds.spawn(world)
    x, z = {NETHER: (spawn[0] // 8, spawn[1] // 8), END: (0, 0)}.get(dimension, spawn)
    return Area(dimension, x, z, radius)


def fill(server: Server, area: Area) -> None:
    say(f"Generating {area.dimension}: {area.radius} chunks around {area.x}, {area.z}.")
    for _ in range(PASSES):
        run_pass(server, area)
        time.sleep(SETTLE_SECONDS)
    save(server)
    regions = dimension_folder(server.folder / "world", area.dimension) / "region"
    # Some of these can be finished but not written yet. Loading them again does no harm.
    if left := worlds.unfinished(regions, area.chunks()):
        say(f"  {len(left)} chunks are not saved yet. Loading them...")
        load(server, area.dimension, left)
        save(server)


def load(server: Server, dimension: str, chunks: Sequence[tuple[int, int]]) -> None:
    """Lets Minecraft finish these. Distant Horizons skips a chunk that was lost after it made its distant terrain."""
    for start in range(0, len(chunks), LOADED_AT_ONCE):
        blocks = [(x * 16, z * 16) for x, z in chunks[start : start + LOADED_AT_ONCE]]
        for action in ("add", "remove"):
            for x, z in blocks:
                server.send(f"execute in {dimension} run forceload {action} {x} {z}")
            # The server answers this once it has done the commands before it.
            server.run("list", "players online", ANSWER_SECONDS)


def run_pass(server: Server, area: Area) -> None:
    start = len(server.text())
    server.send(area.command)
    status, changed, reported = "", time.monotonic(), time.monotonic()
    while True:
        text = server.text()[start:]
        if ended := ENDED.search(text):
            check(ended[0] == "Pregen is complete", f"Distant Horizons stopped: {ended[0]}\n{tail(server.log)}")
            return
        check(server.process.poll() is None, f"The server exited.\n{tail(server.log)}")
        now, latest = time.monotonic(), (STATUS.findall(text) or [""])[-1]
        if latest != status:
            status, changed = latest, now
        check(now - changed < STALLED_SECONDS, f"No progress for {STALLED_SECONDS} s.\n{tail(server.log)}")
        if status and now - reported >= REPORT_SECONDS:
            say(f"  {status}")
            reported = now
        free = shutil.disk_usage(server.folder).free
        check(free >= SPARE_BYTES, f"Only {free / 1e9:.1f} GB of disk space is left. Free some and run this again.")
        time.sleep(POLL_SECONDS)


# --- checking the result -------------------------------------------------------------------------


def dimension_folder(world: Path, dimension: str) -> Path:
    namespace, _, path = dimension.partition(":")
    return world / FOLDERS.get(dimension, f"dimensions/{namespace}/{path}")


def verify(world: Path, area: Area) -> None:
    """Every chunk is finished, and has its distant terrain."""
    folder, chunks = dimension_folder(world, area.dimension), list(area.chunks())
    left = worlds.unfinished(folder / "region", chunks)
    check(
        not left,
        f"{len(left)} of {len(chunks)} chunks of {area.dimension} are not finished, such as {left[:3]}. "
        "Run the same command again to finish them.",
    )
    file = folder / "data" / "DistantHorizons.sqlite"
    check(file.is_file(), f"There is no distant terrain at {file}.")
    try:
        with closing(sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)) as database:
            healthy = database.execute("PRAGMA quick_check").fetchone()[0]
            stored = set(database.execute("SELECT PosX, PosZ FROM FullData WHERE DetailLevel = 0"))
    except sqlite3.Error as error:
        healthy, stored = str(error), set()
    check(healthy == "ok", f"{file} is damaged: {healthy}")
    missing = set(area.sections()) - stored
    check(not missing, f"{len(missing)} sections of {area.dimension} have no distant terrain.")
    say(f"  {area.dimension}: all {len(chunks)} chunks are finished and have distant terrain.")


def shown(path: Path) -> Path:
    return path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
