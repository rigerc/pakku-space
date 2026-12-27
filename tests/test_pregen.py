from __future__ import annotations

import gzip
import json
import shutil
import sqlite3
import struct
import zlib
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pytest
from conftest import project
from test_worlds import compound, make_world, text

from packtools import pregen, worlds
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


def test_an_unfinished_world_keeps_its_seed(tmp_path: Path) -> None:
    assert pregen.chosen_seed(tmp_path, "42") == "42"
    assert -(2**63) <= int(pregen.chosen_seed(tmp_path, None)) < 2**63
    pregen.write_record(tmp_path, {"seed": "7"})
    assert pregen.chosen_seed(tmp_path, None) == pregen.chosen_seed(tmp_path, "7") == "7"
    with pytest.raises(SetupError, match="seed 7"):
        pregen.chosen_seed(tmp_path, "8")


def horizons(**changes: Any) -> dict[str, Any]:
    return project("dh", slug={"modrinth": "distanthorizons"}, **changes)


def test_refuses_what_cannot_work(make_pack: Callable[..., Pack]) -> None:
    pack = make_pack(horizons())

    def valid(name: str = "a", seed: str | None = None, radius: int = 32, dimension: str = pregen.OVERWORLD) -> None:
        pregen.require_valid(pack, name, seed, radius, [dimension])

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
        assert (settings["level-seed"], settings["max-tick-time"], fresh) == ("5", "-1", False)

    def generate(*arguments: Any) -> list[pregen.Area]:
        make_world(folder / "world")
        return [area]

    monkeypatch.setattr(pregen, "SPARE_BYTES", 0)
    monkeypatch.setattr(pregen.build, "export_if_changed", lambda pack: None)
    monkeypatch.setattr(pregen, "install_server", install)
    monkeypatch.setattr(pregen, "generate", generate)
    # A world that fails the check stays where the next run continues it.
    with pytest.raises(CheckFailed, match="not finished"):
        pregen.pregen(pack, "a", "5", 32, [pregen.OVERWORLD])
    assert not pack.run_dir("worlds", "a").exists()
    shutil.rmtree(folder / "world")

    monkeypatch.setattr(pregen, "verify", lambda world, area: None)
    pregen.pregen(pack, "a", None, 32, [pregen.OVERWORLD])
    record = json.loads((pack.run_dir("worlds", "a") / pregen.RECORD).read_text())
    assert (record["seed"], record["areas"][0]["x"]) == ("5", 40)
    assert not folder.exists()
    with pytest.raises(SetupError, match="exists already"):
        pregen.pregen(pack, "a", None, 32, [pregen.OVERWORLD])
