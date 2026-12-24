from __future__ import annotations

import gzip
import struct
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from packtools import cli, client_perf, perf, worlds
from packtools.core import CheckFailed, Pack, SetupError


def text(value: str) -> bytes:
    return struct.pack(">H", len(value)) + value.encode()


def compound(**tags: tuple[int, bytes]) -> bytes:
    return b"".join(bytes([kind]) + text(name) + value for name, (kind, value) in tags.items()) + b"\0"


def save(file: Path, content: bytes) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(gzip.compress(b"\x0a" + text("") + content))


def player(dimension: str, x: float, z: float) -> bytes:
    position = b"\x06" + struct.pack(">i3d", 3, x, 64.0, z)
    return compound(Skipped=(11, struct.pack(">3i", 2, 1, 1)), Pos=(9, position), Dimension=(8, text(dimension)))


def number(value: int) -> tuple[int, bytes]:
    return 3, struct.pack(">i", value)


def make_world(folder: Path, **tags: tuple[int, bytes]) -> Path:
    data = compound(LastPlayed=(4, struct.pack(">q", 1234)), SpawnX=number(40), SpawnZ=number(-50), **tags)
    save(folder / "level.dat", compound(Data=(10, data)))
    (folder / "region").mkdir()
    (folder / "region" / "r.0.0.mca").write_text("blocks")
    (folder / worlds.LOCK).write_text("x")
    return folder


def test_finds_where_the_player_left(tmp_path: Path) -> None:
    single = worlds.read(make_world(tmp_path / "My World!", Player=(10, player("minecraft:the_nether", -8.5, 4.9))))
    assert (single.dimension, single.x, single.z, single.played) == ("minecraft:the_nether", -9, 4, 1234)
    assert single.slug == "My-World"

    server = make_world(tmp_path / "server")
    assert (worlds.read(server).x, worlds.read(server).z) == (40, -50)
    save(server / "playerdata" / "a.dat", player("mod:moon", 1.0, 2.0))
    assert worlds.read(server).dimension == "mod:moon"


def test_refuses_what_is_not_a_world(tmp_path: Path) -> None:
    with pytest.raises(SetupError, match="not a Minecraft world"):
        worlds.read(tmp_path)
    (tmp_path / "level.dat").write_bytes(gzip.compress(b"\x0a\0\0\x03"))
    with pytest.raises(SetupError, match="cannot be read"):
        worlds.read(tmp_path)
    # It ends up in a console command.
    odd = make_world(tmp_path / "odd", Player=(10, player("a:b run stop", 1.0, 1.0)))
    with pytest.raises(SetupError, match="unknown dimension"):
        worlds.read(odd)


def test_copies_a_closed_world_and_leaves_the_original_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = worlds.read(make_world(tmp_path / "world"))
    worlds.copy(world, tmp_path / "saves" / "copy")
    assert (tmp_path / "saves" / "copy" / "region" / "r.0.0.mca").read_text() == "blocks"
    assert not (tmp_path / "saves" / "copy" / worlds.LOCK).exists()
    assert (world.folder / worlds.LOCK).read_text() == "x"

    monkeypatch.setattr(worlds, "SPARE_BYTES", 1 << 60)
    with pytest.raises(SetupError, match="is free"):
        worlds.copy(world, tmp_path / "saves" / "other")


def test_refuses_a_world_that_a_game_has_open(tmp_path: Path) -> None:
    world = worlds.read(make_world(tmp_path / "world"))
    # Another process, as a process never conflicts with its own locks.
    code = (
        "import fcntl, sys; f = open(sys.argv[1], 'r+'); fcntl.lockf(f, fcntl.LOCK_EX); print(1, flush=True); input()"
    )
    with subprocess.Popen(
        [sys.executable, "-c", code, str(world.folder / worlds.LOCK)], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as game:
        assert game.stdout is not None
        game.stdout.readline()
        with pytest.raises(SetupError, match=r"has .* open"):
            worlds.copy(world, tmp_path / "copy")
        game.communicate(b"\n")
    worlds.copy(world, tmp_path / "copy")


def test_a_played_world_gets_no_mobs_or_new_terrain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeServer:
        def __init__(self) -> None:
            self.sent: list[str] = []

        def send(self, command: str) -> None:
            self.sent.append(command)

        def run(self, command: str, reply: str, timeout: float) -> None:
            self.sent.append(command)

    monkeypatch.setattr("packtools.perf.time.sleep", lambda seconds: None)
    server = FakeServer()
    load = perf.PlayedLoad(server, worlds.PlayedWorld(tmp_path, 1, "mod:moon", 100, -20))  # type: ignore[arg-type]
    load.prepare()
    load.run(60)
    assert server.sent == [
        "execute in mod:moon run forceload add -12 -132 212 92",
        "execute in mod:moon run forceload query 100 -20",
    ]
    # Wherever the player stands in a chunk, one command may not name more than 256.
    for x in range(16):
        reach = perf.PLAYED_CHUNKS * 16
        assert ((x + reach) // 16 - (x - reach) // 16 + 1) ** 2 <= 256


def test_results_of_worlds_and_sides_never_mix(make_pack: Callable[..., Pack]) -> None:
    pack = make_pack()
    folders = [perf.results_folder(pack, side, world) for side in (False, True) for world in (None, Path("/a/b c"))]
    assert len(set(folders)) == 4
    assert folders[3].parts[-4:] == ("demo", "client", "worlds", "b-c")


def test_a_screen_spoils_the_client_profile() -> None:
    fine: dict[str, Any] = {"screen": None}
    client_perf.require_no_screen([fine, fine])
    with pytest.raises(CheckFailed, match="showed DeathScreen"):
        client_perf.require_no_screen([fine, {"screen": "DeathScreen"}])


def test_a_load_does_not_go_with_a_world(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["profile", "trial-a", "--world", "x", "--load", "2"]) == 2
    assert "does not go with --world" in capsys.readouterr().err
