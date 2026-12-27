from __future__ import annotations

import os
import struct
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import project

from packtools import spark
from packtools.core import CheckFailed, Pack, SetupError


def integer(value: int) -> bytes:
    out = b""
    while value > 127:
        out += bytes([value & 127 | 128])
        value >>= 7
    return out + bytes([value])


def field(number: int, value: int | bytes | str) -> bytes:
    if isinstance(value, int):
        return integer(number << 3) + integer(value)
    data = value.encode() if isinstance(value, str) else value
    return integer(number << 3 | 2) + integer(len(data)) + data


def node(place: str, method: str, times: list[float], children: tuple[int, ...] = (), line: int = 1) -> bytes:
    return (
        field(3, place)
        + field(4, method)
        + field(6, line)
        + field(7, "()V")
        + field(8, struct.pack(f"<{len(times)}d", *times))
        + field(9, b"".join(map(integer, children)))
    )


def thread(name: str, nodes: list[bytes], roots: tuple[int, ...]) -> bytes:
    return field(2, field(1, name) + b"".join(field(3, item) for item in nodes) + b"".join(field(5, r) for r in roots))


def source(kind: int, place: str, mod: str) -> bytes:
    return field(kind, field(1, place) + field(2, mod))


# The game calls mod a, which calls b, which calls a again. Mod c put a method and a line into the game's class.
NODES = [
    node("net.Game", "tick", [600.0, 400.0], (1, 4, 5)),
    node("a.Main", "run", [500.0], (2,)),
    node("b.Main", "run", [300.0], (3,)),
    node("a.Main", "again", [200.0]),
    node("net.Game", "injected", [50.0]),
    node("net.Game", "tick", [25.0], line=300),
]
SOURCES = (
    source(3, "net.Game", "minecraft")
    + source(3, "a.Main", "a")
    + source(3, "b.Main", "b")
    + source(4, "net.Game;injected;()V", "c")
    + source(5, "net.Game;tick;300", "c")
)
PROFILE = field(1, field(12, 200)) + thread("Server thread", NODES, (0,)) + thread("Other", [], ()) + SOURCES


def test_time_per_mod() -> None:
    profile = spark.parse(PROFILE, "Server thread")
    assert (profile.ticks, profile.time) == (200, 1000.0)
    assert profile.mods == [
        spark.ModTime("a", 500.0, 400.0),
        spark.ModTime("b", 300.0, 100.0),
        spark.ModTime("c", 75.0, 75.0),
    ]


def test_a_profile_without_the_thread_or_ticks_is_refused() -> None:
    with pytest.raises(CheckFailed, match=r"no Render thread. Its threads: Other, Server thread\."):
        spark.parse(PROFILE, "Render thread")
    with pytest.raises(CheckFailed, match="no ticks"):
        spark.parse(thread("Server thread", NODES, (0,)), "Server thread")


@pytest.mark.parametrize(
    "content",
    [
        PROFILE[:-3],
        b"# Not a profile\n",
        field(1, field(12, 1)) + thread("Server thread", [node("a", "b", [1.0], (0,))], (0,)),
        field(1, field(12, 1)) + thread("Server thread", [node("a", "b", [1.0], (7,))], (0,)),
    ],
)
def test_a_broken_file_is_an_error(tmp_path: Path, content: bytes) -> None:
    file = tmp_path / "a.sparkprofile"
    file.write_bytes(content)
    with pytest.raises(CheckFailed, match="not a complete spark profile"):
        spark.read(file, "Server thread")


def test_reports_the_newest_profile_of_the_chosen_side(
    make_pack: Callable[..., Pack], capsys: pytest.CaptureFixture[str]
) -> None:
    pack = make_pack()
    with pytest.raises(SetupError, match="No spark profile"):
        spark.report(pack, None, client=False)
    for folder, name, age, thread_name in (
        ("inspect", "old", 100, "Other"),
        ("inspect", "new", 200, "Server thread"),
        ("mcp-client", "client", 300, "Render thread"),
    ):
        file = pack.run_dir(folder) / spark.SAVED / f"{name}.sparkprofile"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(field(1, field(12, 200)) + thread(thread_name, NODES, (0,)) + SOURCES)
        os.utime(file, (age, age))
    spark.report(pack, None, client=False)
    output = capsys.readouterr().out
    assert "new.sparkprofile: 200 ticks, Server thread." in output
    assert "ms per server tick" in output
    assert "    2.50    2.00  a\n    1.50    0.50  b\n" in output
    assert "minecraft" not in output
    spark.report(pack, None, client=True)
    output = capsys.readouterr().out
    assert "client.sparkprofile: 200 ticks, Render thread." in output
    assert "% of the time" in output
    assert "   50.00   40.00  a\n" in output


def test_time_per_new_chunk_of_several_threads(capsys: pytest.CaptureFixture[str]) -> None:
    threads = [thread(name, NODES, (0,)) for name in ("Server thread", "c2me-worker (x8)", "Worker-Main-1", "Other")]
    profile = spark.parse(field(1, field(12, 200)) + b"".join(threads) + SOURCES, spark.WORKER_NAMES)
    assert profile.time == 2000.0
    spark.show(Path("a"), profile, client=False, chunks=100, threads="workers")
    output = capsys.readouterr().out
    assert "a: 200 ticks, workers." in output
    assert "ms per new chunk" in output
    assert "   10.00    8.00  a\n" in output


def test_threads_are_named_without_quotes() -> None:
    assert spark.start_command() == spark.START
    command = spark.start_command(("Server thread", *spark.WORKERS))
    assert command == f"{spark.START} --thread Server thread --thread c2me-worker.* --thread Worker-Main.* --regex"


def test_time_per_frame(capsys: pytest.CaptureFixture[str]) -> None:
    # 1000 ms at 50 FPS are 50 frames.
    spark.show(Path("a"), spark.Profile(20, 1000.0, [spark.ModTime("a", 500.0, 100.0)]), client=True, fps=50.0)
    output = capsys.readouterr().out
    assert "ms per frame" in output
    assert "   10.00    2.00  a\n" in output


def test_a_pack_with_spark_does_not_get_it_twice(
    make_pack: Callable[..., Pack], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(spark, "pinned_mod", lambda pack, name: Path("pinned.jar"))
    assert spark.mods(make_pack(project("spark"))) == []
    assert spark.mods(make_pack(project("spark"), projects={"spark": {"export": False}})) == [Path("pinned.jar")]
    monkeypatch.setattr(spark, "pinned_mod", lambda pack, name: None)
    with pytest.raises(SetupError, match="has no spark"):
        spark.mods(make_pack())
