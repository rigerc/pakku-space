from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_perf import FakeServer
from test_pregen import write_region
from test_worlds import compound, text

from packtools import cli, perf, worldgen, worlds
from packtools.worldgen import MEASURED, WARM_UP, WorldgenTest, chunks, squares


def report(seconds: float = 3.0, cpu: float = 20.0, **changes: Any) -> dict[str, Any]:
    batch = {"seconds": seconds, "cpu_seconds": cpu, "biomes": {"plains": 225}}
    memory = perf.memory_use("", 1)
    base = {"pack": "a", "version": "1", "time": "1", "loader": "n", "jvm": [], "busy_cpus_before": 0.1}
    return {
        **base,
        "mods": [],
        "mod_files": {},
        "memory": memory,
        "start_seconds": 9,
        "batches": [batch] * MEASURED,
        **changes,
    }


def test_squares_are_apart_and_fit_in_one_command() -> None:
    places = squares()
    assert len(places) >= WARM_UP + 2 * MEASURED
    assert places == squares()
    covered = [chunk for square in places for chunk in chunks(square)]
    assert len(covered) == len(set(covered)) == len(places) * worldgen.CHUNKS
    assert worldgen.CHUNKS <= 256
    x1, z1, x2, z2 = (int(value) for value in worldgen.area(places[0]).split())
    assert {(x1 // 16, z1 // 16), (x2 // 16, z2 // 16)} <= set(chunks(places[0]))


def test_every_square_is_made_once_and_let_go(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(worldgen, "REST", 0)
    monkeypatch.setattr(worldgen, "game_pid", lambda folder: 1)
    monkeypatch.setattr(worldgen, "cpu_seconds", lambda process: 5.0)
    server, test = FakeServer(), WorldgenTest()
    test.prepare(server)
    test.warm_up(server)
    result = test.measure(server, tmp_path)
    assert test.record(server) == MEASURED * worldgen.CHUNKS
    assert len(result["batches"]) == MEASURED
    added = [command.removeprefix("forceload add ") for command in server.sent[::2]]
    removed = [command.removeprefix("forceload remove ") for command in server.sent[1::2]]
    assert added == removed == [worldgen.area(square) for square in squares()[: WARM_UP + 2 * MEASURED]]


def test_names_the_biomes_of_the_measured_squares(tmp_path: Path) -> None:
    test = WorldgenTest()
    test.done = squares()[: WARM_UP + 2 * MEASURED]
    palette = b"\x08" + (2).to_bytes(4) + text("plains") + text("river")
    biomes = (10, compound(palette=(9, palette)))
    blocks = (10, compound(palette=(9, b"\x0a" + (0).to_bytes(4))))
    chunk = b"\x0a" + text("") + compound(biomes=biomes, block_states=blocks)
    write_region(tmp_path / "world" / "region", {test.done[WARM_UP]: (3, chunk)})
    result: dict[str, Any] = {"batches": [{} for _ in range(MEASURED)]}
    test.finish(tmp_path, result)
    assert [batch["biomes"] for batch in result["batches"]] == [{"plains": 1, "river": 1}, *[{}] * (MEASURED - 1)]


def test_a_broken_chunk_has_no_biomes(tmp_path: Path) -> None:
    write_region(tmp_path, {(0, 0): (2, b"broken")})
    assert worlds.biomes(tmp_path, [(0, 0), (1, 0)]) == {}


@pytest.mark.parametrize(
    ("after", "slower"),
    [(report(), False), (report(seconds=4.5), True), (report(cpu=30), True), (report(seconds=2, cpu=10), False)],
)
def test_is_slower(after: dict[str, Any], slower: bool) -> None:
    assert worldgen.is_slower(report(), after) is slower


def test_show(capsys: pytest.CaptureFixture[str]) -> None:
    other = {**report()["batches"][0], "biomes": {"desert": 225}}
    after = report(time="2", batches=[*report()["batches"][1:], other])
    test = WorldgenTest()
    test.show(after)
    test.show_comparison(report(), after)
    output = capsys.readouterr().out
    assert "75.0 chunks per second, with 89 ms of CPU time for each" in output
    assert f"the biomes are not the same in part {MEASURED}," in output


@pytest.mark.parametrize(
    "extra", [["--client"], ["--world", "x"], ["--load", "1"], ["--seconds", "60"], ["--spark", "--save-baseline"]]
)
def test_options_that_do_not_go_with_worldgen(extra: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["profile", "trial-a", "--worldgen", *extra]) == 2
    assert "Cannot run: --" in capsys.readouterr().err
