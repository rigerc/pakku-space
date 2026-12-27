from __future__ import annotations

import gzip
import json
import shutil
import sqlite3
import struct
import zipfile
import zlib
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pytest
from conftest import project
from test_worlds import compound, make_world, text

from packtools import cli, core, pregen, worlds
from packtools.core import CheckFailed, Pack, SetupError

FULL = "minecraft:full"


def chunk(status: str, **tags: tuple[int, bytes]) -> bytes:
    return b"\x0a" + text("") + compound(**tags, Status=(8, text(status)))


def write_region(folder: Path, chunks: dict[tuple[int, int], tuple[int, bytes]]) -> None:
    """Chunks by position, each with its compression and its stored bytes."""
    folder.mkdir(parents=True, exist_ok=True)
    files: dict[tuple[int, int], dict[tuple[int, int], tuple[int, bytes]]] = {}
    for (x, z), stored in chunks.items():
        files.setdefault((x >> 5, z >> 5), {})[x, z] = stored
    for (rx, rz), content in files.items():
        header, body = bytearray(8192), b""
        for (x, z), (kind, data) in content.items():
            record = struct.pack(">IB", len(data) + 1, kind) + data
            record += b"\0" * (-len(record) % 4096)
            entry = ((8192 + len(body)) // 4096) << 8 | len(record) // 4096
            struct.pack_into(">I", header, 4 * ((x & 31) + (z & 31) * 32), entry)
            body += record
        (folder / f"r.{rx}.{rz}.mca").write_bytes(bytes(header) + body)


def write_terrain(folder: Path, sections: Iterable[tuple[int, int]]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(folder / "DistantHorizons.sqlite") as database:
        database.execute("CREATE TABLE FullData (DetailLevel, PosX, PosZ)")
        database.executemany("INSERT INTO FullData VALUES (0, ?, ?)", sections)
    database.close()


def test_the_area_is_the_one_distant_horizons_generates() -> None:
    # Measured with Distant Horizons 3.5.0: sections -8 to 7 by -3 to 12.
    area = pregen.Area(pregen.OVERWORLD, -48, 304, 32)
    sections = set(area.sections())
    assert sections == {(x, z) for x in range(-8, 8) for z in range(-3, 13)}
    chunks = set(area.chunks())
    assert len(chunks) == 4096
    assert (min(chunks), max(chunks)) == ((-32, -12), (31, 51))
    assert area.command == "dh pregen start minecraft:overworld -48 304 32"
    # An odd number of sections has the same reach on both sides.
    assert {x for x, _ in pregen.Area(pregen.OVERWORLD, 0, 0, 33).sections()} == set(range(-8, 9))


def test_finds_chunks_that_are_not_finished(tmp_path: Path) -> None:
    good = chunk(FULL)
    deeper = chunk(FULL, Mod=(10, compound(Status=(8, text("minecraft:empty")))))
    write_region(
        tmp_path,
        {
            (0, 0): (2, zlib.compress(good)),
            (1, 0): (1, gzip.compress(good)),
            (2, 0): (3, good),
            (-1, -1): (2, zlib.compress(deeper)),
            (3, 0): (2, zlib.compress(chunk("minecraft:carvers"))),
            (4, 0): (2, b"damaged"),
            (5, 0): (4, good),
            (6, 0): (130, b""),
            (7, 0): (130, b""),
        },
    )
    (tmp_path / "c.6.0.mcc").write_bytes(zlib.compress(good))
    # Minecraft leaves empty files behind.
    (tmp_path / "r.5.5.mca").touch()
    fine = [(0, 0), (1, 0), (2, 0), (-1, -1), (6, 0)]
    bad = [(3, 0), (4, 0), (5, 0), (7, 0), (8, 0), (160, 160), (900, 900)]
    assert sorted(worlds.unfinished(tmp_path, fine + bad)) == sorted(bad)


def test_a_world_without_chunks_or_terrain_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    area = pregen.Area(pregen.NETHER, 0, 0, 32)
    folder = tmp_path / "DIM-1"
    chunks = {position: (2, zlib.compress(chunk(FULL))) for position in area.chunks()}
    # What Turbo for Distant Horizons leaves: distant terrain, but no chunks.
    write_terrain(folder / "data", area.sections())
    with pytest.raises(CheckFailed, match="4096 of 4096 chunks"):
        pregen.verify(tmp_path, area)
    write_region(folder / "region", chunks)
    pregen.verify(tmp_path, area)
    assert "all 4096 chunks" in capsys.readouterr().out

    shutil.rmtree(folder / "data")
    with pytest.raises(CheckFailed, match="no distant terrain"):
        pregen.verify(tmp_path, area)
    write_terrain(folder / "data", list(area.sections())[1:])
    with pytest.raises(CheckFailed, match="1 sections"):
        pregen.verify(tmp_path, area)
    (folder / "data" / "DistantHorizons.sqlite").write_bytes(b"no database" * 100)
    with pytest.raises(CheckFailed, match="damaged"):
        pregen.verify(tmp_path, area)


def test_centres_on_the_spawn_point(tmp_path: Path) -> None:
    world = make_world(tmp_path / "world")
    places = [pregen.area_around(world, d, 64) for d in (pregen.OVERWORLD, pregen.NETHER, pregen.END, "mod:moon")]
    assert [(area.x, area.z) for area in places] == [(40, -50), (5, -7), (0, 0), (40, -50)]
    assert pregen.dimension_folder(world, "mod:deep/moon") == world / "dimensions" / "mod" / "deep/moon"


def test_turns_off_turbo_and_keeps_its_other_settings(tmp_path: Path) -> None:
    config = tmp_path / "config" / "turbo.toml"
    pregen.turn_off_turbo(config)
    assert config.read_text() == f"{pregen.TURBO_OFF}\n"
    config.write_text('#What generates\ngenerator = "TURBO"\nthreads = 0\n')
    pregen.turn_off_turbo(config)
    assert config.read_text() == f"#What generates\n{pregen.TURBO_OFF}\nthreads = 0\n"


def test_an_unfinished_world_keeps_its_settings(tmp_path: Path) -> None:
    settings = pregen.Settings
    # Without a world, the settings of a run that failed do not matter.
    pregen.write_record(tmp_path, {"seed": "7", "biome": "minecraft:desert", "structures": False})
    assert pregen.chosen(tmp_path, settings("42")) == settings("42")
    assert -(2**63) <= int(pregen.chosen(tmp_path, settings()).seed or "") < 2**63
    make_world(tmp_path / "world")
    started = settings("7", None, "minecraft:desert", False)
    for same in (settings(), settings("7"), settings(structures=False), started):
        assert pregen.chosen(tmp_path, same) == started
    others = settings("8"), settings(biome="a:b"), settings(structures=True), settings(world_type="minecraft:amplified")
    for other in others:
        with pytest.raises(SetupError, match="seed 7, biome minecraft:desert, no structures"):
            pregen.chosen(tmp_path, other)


def test_settings_reach_the_server(tmp_path: Path) -> None:
    # What is not asked for stays as the pack has it.
    plain = pregen.server_settings(pregen.Settings("5"))
    assert plain["level-seed"] == "5" and not {"level-type", "generate-structures"} & set(plain)
    typed = pregen.server_settings(pregen.Settings("5", "minecraft:flat", structures=False))
    assert (typed["level-type"], typed["generate-structures"]) == ("minecraft\\:flat", "false")

    settings = pregen.Settings("5", "minecraft:amplified", "mod:deep/moss")
    assert pregen.server_settings(settings)["level-type"] == "packtools\\:single_biome"
    pregen.write_biome_pack(tmp_path, settings)
    folder = tmp_path / "datapacks" / pregen.BIOME_PACK
    assert (folder / "pack.mcmeta").is_file()
    preset = json.loads((folder / "data/packtools/worldgen/world_preset/single_biome.json").read_text())
    assert set(preset["dimensions"]) == {pregen.OVERWORLD, pregen.NETHER, pregen.END}
    generator = preset["dimensions"][pregen.OVERWORLD]["generator"]
    assert generator["settings"] == "minecraft:amplified"
    assert generator["biome_source"] == {"type": "minecraft:fixed", "biome": "mod:deep/moss"}


def test_notices_that_minecraft_made_another_world(tmp_path: Path) -> None:
    def named(value: str) -> tuple[int, bytes]:
        return 8, text(value)

    source = (10, compound(type=named("minecraft:fixed"), biome=named("minecraft:desert")))
    generator = (10, compound(settings=named("minecraft:amplified"), biome_source=source))
    dimensions = (10, compound(**{pregen.OVERWORLD: (10, compound(generator=generator))}))
    make_world(tmp_path / "world", WorldGenSettings=(10, compound(dimensions=dimensions)))
    server: Any = FakeServer(tmp_path)

    pregen.require_kind(server, pregen.Settings("5"))
    pregen.require_kind(server, pregen.Settings("5", "mod:odd"))
    pregen.require_kind(server, pregen.Settings("5", "minecraft:amplified", "minecraft:desert"))
    for wrong in (pregen.Settings("5", "minecraft:large_biomes"), pregen.Settings("5", None, "minecraft:plains")):
        with pytest.raises(pregen.WrongWorld, match="did not get"):
            pregen.require_kind(server, wrong)
    server.written = "[WARN]: Failed to parse level-type mod:odd, defaulting to minecraft:normal"
    with pytest.raises(pregen.WrongWorld, match="no world type mod:odd"):
        pregen.require_kind(server, pregen.Settings("5", "mod:odd"))


def test_an_unknown_biome_fails_at_once(
    make_pack: Callable[..., Pack], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pack = make_pack()

    class Broken(FakeServer):
        def __enter__(self) -> Broken:
            return self

        def __exit__(self, *error: object) -> None:
            pass

        def wait_until_ready(self) -> None:
            raise CheckFailed("Server start")

    server = Broken(tmp_path)
    server.written = "Unbound values in registry ResourceKey[minecraft:root / minecraft:worldgen/biome]: [a:b, mod:no]"
    monkeypatch.setattr(pregen, "Server", lambda *arguments: server)

    def start(biome: str | None) -> None:
        pregen.generate(pack, tmp_path, tmp_path / "log", pregen.Settings("5", None, biome), 32, [])

    with pytest.raises(pregen.WrongWorld, match="no biome mod:no"):
        start("mod:no")
    # Another reason stays what it is.
    for biome in (None, "minecraft:desert", "mod:n"):
        with pytest.raises(CheckFailed, match="Server start"):
            start(biome)


def test_reads_the_settings_from_the_command(make_pack: Callable[..., Pack], monkeypatch: pytest.MonkeyPatch) -> None:
    make_pack()
    seen: list[Any] = []
    monkeypatch.setattr(pregen, "pregen", lambda pack, *rest, zipped: seen.append((*rest, zipped)))
    cli.main(["pregen", "demo"])
    cli.main(
        ["pregen", "demo", "--seed=-5", "--world-type", "amplified", "--biome", "a:b", "--no-structures", "--no-zip"]
    )
    assert seen[0] == ("pregen", pregen.Settings(), 128, [pregen.OVERWORLD], True)
    assert seen[1][1] == pregen.Settings("-5", "minecraft:amplified", "a:b", False)
    assert seen[1][-1] is False


def horizons(**changes: Any) -> dict[str, Any]:
    return project("dh", slug={"modrinth": "distanthorizons"}, **changes)


def test_refuses_what_cannot_work(make_pack: Callable[..., Pack]) -> None:
    pack = make_pack(horizons())

    def valid(name: str = "a", radius: int = 32, dimension: str = pregen.OVERWORLD, **settings: Any) -> None:
        pregen.require_valid(pack, name, pregen.Settings(**settings), radius, [dimension])

    valid(seed="-5")
    valid(seed="two words")
    # They end up in paths, a properties file and console commands.
    for wrong in ("../b", "", "-a", "a b"):
        with pytest.raises(SetupError, match="not a valid name"):
            valid(name=wrong)
    for wrong in ("", "a\nop me", "a\\u0041", " a"):
        with pytest.raises(SetupError, match="--seed"):
            valid(seed=wrong)
    for wrong in ("overworld", "a:../b", "a:b\nstop"):
        with pytest.raises(SetupError, match="not a dimension"):
            valid(dimension=wrong)
        with pytest.raises(SetupError, match="--world-type takes"):
            valid(world_type=wrong)
        with pytest.raises(SetupError, match="--biome takes"):
            valid(biome=wrong)
    valid(world_type="minecraft:amplified", biome="mod:moss")
    with pytest.raises(SetupError, match="these world types only"):
        valid(world_type="minecraft:flat", biome="mod:moss")
    with pytest.raises(SetupError, match="32 or more"):
        valid(radius=31)
    pack = make_pack(project("other"))
    with pytest.raises(SetupError, match="no Distant Horizons"):
        valid()


class FakeServer:
    """Answers `dh pregen start` with the next of these logs."""

    def __init__(self, folder: Path, *logs: str) -> None:
        self.folder, self.log, self.process = folder, folder / "log", self
        self.logs, self.written = list(logs), "old: Pregen is complete\n"
        self.sent: list[str] = []

    def poll(self) -> int | None:
        return None if self.logs else 1

    def text(self) -> str:
        return self.written

    def send(self, command: str) -> None:
        self.sent.append(command)
        if command.startswith("dh pregen start"):
            self.written += self.logs.pop(0)

    def run(self, command: str, reply: str, timeout: float) -> None:
        self.sent.append(command)


def test_loads_what_distant_horizons_leaves_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("packtools.pregen.time.sleep", lambda seconds: None)
    monkeypatch.setattr(pregen, "LOADED_AT_ONCE", 2)
    area = pregen.Area(pregen.NETHER, 0, 0, 32)
    left = [(0, 0), (-1, 2), (3, 3)]
    monkeypatch.setattr(worlds, "unfinished", lambda regions, chunks: left)
    # Never one pass: Distant Horizons reports success while its last sections still run.
    server = FakeServer(tmp_path, *["Pregen is complete"] * 3)
    pregen.fill(server, area)  # type: ignore[arg-type]
    assert len(server.logs) == 1
    force = "execute in minecraft:the_nether run forceload"
    assert server.sent == [
        *[area.command] * 2,
        "save-all flush",
        *(f"{force} add 0 0", f"{force} add -16 32", "list", f"{force} remove 0 0", f"{force} remove -16 32", "list"),
        *(f"{force} add 48 48", "list", f"{force} remove 48 48", "list"),
        "save-all flush",
    ]
    left = []
    server = FakeServer(tmp_path, *["Pregen is complete"] * 3)
    pregen.fill(server, area)  # type: ignore[arg-type]
    assert server.sent == [*[area.command] * 2, "save-all flush"]


def test_stops_when_generating_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    area = pregen.Area(pregen.OVERWORLD, 0, 0, 32)
    monkeypatch.setattr("packtools.pregen.time.sleep", lambda seconds: None)
    with pytest.raises(CheckFailed, match="Pregen failed: no"):
        pregen.run_pass(FakeServer(tmp_path, "Pregen failed: no\n", ""), area)  # type: ignore[arg-type]
    with pytest.raises(CheckFailed, match="server exited"):
        pregen.run_pass(FakeServer(tmp_path, "Generated radius: 2"), area)  # type: ignore[arg-type]
    monkeypatch.setattr(pregen, "STALLED_SECONDS", 0)
    with pytest.raises(CheckFailed, match="No progress"):
        pregen.run_pass(FakeServer(tmp_path, "Generated radius: 2", ""), area)  # type: ignore[arg-type]
    monkeypatch.setattr(pregen, "STALLED_SECONDS", 600)
    monkeypatch.setattr(pregen, "SPARE_BYTES", 1 << 60)
    with pytest.raises(CheckFailed, match="disk space"):
        pregen.run_pass(FakeServer(tmp_path, "Generated radius: 2", ""), area)  # type: ignore[arg-type]


def test_moves_the_finished_world_and_removes_the_server(
    make_pack: Callable[..., Pack], monkeypatch: pytest.MonkeyPatch
) -> None:
    pack = make_pack(horizons())
    folder, area = pack.run_dir("pregen", "a"), pregen.Area(pregen.OVERWORLD, 40, -50, 32)

    def install(pack: Pack, folder: Path, port: int, settings: dict[str, str], *, fresh: bool) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ".packtools").touch()
        assert (settings["level-seed"], settings["max-tick-time"]) == ("5", "-1")
        # What a run without a world left is not worth keeping. A world is.
        assert fresh != (folder / "world" / "level.dat").exists()

    def generate(*arguments: Any) -> list[pregen.Area]:
        if not (folder / "world").exists():
            make_world(folder / "world")
        return [area]

    monkeypatch.setattr(pregen, "SPARE_BYTES", 0)
    monkeypatch.setattr(pregen.build, "export_if_changed", lambda pack: None)
    monkeypatch.setattr(pregen, "install_server", install)
    monkeypatch.setattr(pregen, "generate", generate)
    # A world that fails the check stays where the next run continues it.
    with pytest.raises(CheckFailed, match="not finished"):
        pregen.pregen(pack, "a", pregen.Settings("5"), 32, [pregen.OVERWORLD])
    target = core.WORLDS / "demo" / "a"
    assert not target.exists()

    monkeypatch.setattr(pregen, "verify", lambda world, area: None)
    pregen.pregen(pack, "a", pregen.Settings(), 32, [pregen.OVERWORLD])
    record = json.loads((target / pregen.RECORD).read_text())
    assert (record["seed"], record["areas"][0]["x"]) == ("5", 40)
    assert not folder.exists()
    assert pregen.archive(pack, "a").is_file()
    with pytest.raises(SetupError, match="exists already"):
        pregen.pregen(pack, "a", pregen.Settings(), 32, [pregen.OVERWORLD])
    # Found out before the hours of generating, not after them.
    shutil.rmtree(target)
    with pytest.raises(SetupError, match=r"a\.zip exists already"):
        pregen.pregen(pack, "a", pregen.Settings(), 32, [pregen.OVERWORLD])
    pregen.archive(pack, "a").unlink()
    pregen.pregen(pack, "a", pregen.Settings("5"), 32, [pregen.OVERWORLD], zipped=False)
    assert target.is_dir() and not pregen.archive(pack, "a").exists()


def test_zips_a_world_as_saves_needs_it(
    make_pack: Callable[..., Pack], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pack, world = make_pack(), core.WORLDS / "demo" / "a"
    monkeypatch.setattr(pregen, "SPARE_BYTES", 0)
    with pytest.raises(SetupError, match="no world"):
        pregen.zip_world(pack, "a")
    with pytest.raises(SetupError, match="not a valid name"):
        pregen.zip_world(pack, "../a")
    make_world(world)
    (world / "session.lock").touch()
    (world / "DIM1").mkdir()

    def broken(*arguments: Any) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as patch, pytest.raises(OSError, match="disk full"):
        patch.setattr(zipfile.ZipFile, "write", broken)
        pregen.zip_world(pack, "a")
    assert [path.name for path in world.parent.iterdir()] == ["a"]

    cli.main(["zip-world", "demo", "a"])
    with zipfile.ZipFile(pregen.archive(pack, "a")) as content:
        content.extractall(tmp_path / "saves")
    copied = tmp_path / "saves" / "a"
    assert (copied / "level.dat").read_bytes() == (world / "level.dat").read_bytes()
    assert (copied / "DIM1").is_dir() and not (copied / "session.lock").exists()
    with pytest.raises(SetupError, match="exists already"):
        pregen.zip_world(pack, "a")


def test_no_zip_without_room_for_it(make_pack: Callable[..., Pack], monkeypatch: pytest.MonkeyPatch) -> None:
    pack = make_pack()
    make_world(core.WORLDS / "demo" / "a")
    monkeypatch.setattr(pregen, "SPARE_BYTES", 2**62)
    with pytest.raises(SetupError, match="just zip-world demo a"):
        pregen.zip_world(pack, "a")


def test_a_wrong_world_does_not_stay(make_pack: Callable[..., Pack], monkeypatch: pytest.MonkeyPatch) -> None:
    pack = make_pack(horizons())
    folder = pack.run_dir("pregen", "a")

    def install(pack: Pack, folder: Path, *arguments: Any, **options: Any) -> None:
        folder.mkdir(parents=True)
        (folder / ".packtools").touch()

    def generate(*arguments: Any) -> list[pregen.Area]:
        make_world(folder / "world")
        raise pregen.WrongWorld("another world")

    monkeypatch.setattr(pregen, "SPARE_BYTES", 0)
    monkeypatch.setattr(pregen.build, "export_if_changed", lambda pack: None)
    monkeypatch.setattr(pregen, "install_server", install)
    monkeypatch.setattr(pregen, "generate", generate)
    with pytest.raises(SetupError, match="another world"):
        pregen.pregen(pack, "a", pregen.Settings("5"), 32, [pregen.OVERWORLD])
    # The next run would continue it.
    assert not folder.exists()
