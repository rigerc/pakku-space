from __future__ import annotations

import struct
import tomllib
from pathlib import Path
from typing import Any

import pytest

from packtools import client_perf, packops, scene
from packtools.client_perf import (
    LOADING_THREADS,
    GameBusy,
    add_loading_threads,
    differences,
    graphics,
    is_limited,
    is_slower,
    open_world,
    png_size,
    read_state,
    screenshot,
    shaders,
    show,
    show_comparison,
    wait_for_world,
)
from packtools.core import CheckFailed
from packtools.levels import write_client_options


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every sleep passes at once."""
    now = [0.0]
    monkeypatch.setattr("packtools.client_perf.time.monotonic", lambda: now[0])
    monkeypatch.setattr("packtools.client_perf.time.sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))


def report(fps: list[int], **changes: Any) -> dict[str, Any]:
    base = {
        "pack": "a",
        "version": "0.1.0",
        "time": "1",
        "packops": {"sha256": "a"},
        "loader": "n",
        "load": 1,
        "seconds": 60,
        "busy_cpus_before": 0.1,
        "jvm": ["-Xmx10G"],
        "options": {},
        "graphics": "card",
        "shaders": "none",
        "window": [1920, 1080],
        "start_seconds": 20.0,
        "world_seconds": 5.0,
        "mods": ["a"],
        "mod_files": {"a": "a-1.jar"},
        "entities": 90,
        "ticks": {"average": 5.0, "worst": 9.0},
        "memory": {
            "pauses": 2,
            "pause_total_ms": 50,
            "longest_pause_ms": 11,
            "allocated_mb_per_s": 176.3,
            "peak_mb": 851,
        },
    }
    return {**base, "fps": fps, **changes}


@pytest.mark.parametrize(
    ("fps", "limited"),
    [([60] * 19 + [48], True), ([59, 60, 61] * 5, True), ([140, 155, 149, 162], False), ([12] * 20, False)],
)
def test_is_limited(fps: list[int], limited: bool) -> None:
    assert is_limited(fps) is limited


@pytest.mark.parametrize(("before", "after", "slower"), [(100, 80, True), (100, 90, False), (100, 150, False)])
def test_is_slower(before: int, after: int, slower: bool) -> None:
    assert is_slower(report([before]), report([after])) is slower


def test_other_reasons_for_a_difference_are_pointed_out() -> None:
    before = report([100, 120])
    assert differences(before, report([100, 120])) == []
    found = differences(
        before,
        report(
            [60] * 9, graphics="other", shaders="Pack.zip", options={"maxFps": "60"}, load=3, packops={"sha256": "b"}
        ),
    )
    assert len(found) == 6
    assert "the shader pack changed from 'none' to 'Pack.zip'." in found


def test_another_world_is_pointed_out() -> None:
    before = report([100], scene="1")
    assert differences(before, report([100], scene="1")) == []
    for old in (before, report([100])):
        (warning,) = differences(old, report([100], scene="2"))
        assert "the world is not the same one" in warning
    # Played worlds have no scene, also in reports from before it was kept.
    played = {"folder": "/w", "played": 1}
    assert differences(report([100], world=played), report([100], world=played, scene=None)) == []


def test_different_windows_are_not_compared(capsys: pytest.CaptureFixture[str]) -> None:
    show_comparison(report([100]), report([10], window=[2560, 1440]))
    output = capsys.readouterr().out
    assert "Not compared: the window was 1920 x 1080 and is now 2560 x 1440" in output
    assert "Result" not in output


def test_show(capsys: pytest.CaptureFixture[str]) -> None:
    show(report([100, 50, 150]))
    output = capsys.readouterr().out
    assert "FPS: 100 average, 100 median, 50 in the worst second. Window 1920 x 1080" in output
    assert "with 90 entities in sight" in output
    show_comparison(report([100]), report([50]))
    assert "SLOWER than the baseline" in capsys.readouterr().out


def test_every_area_fits_in_one_command_and_all_of_the_view_is_covered() -> None:
    chunks: set[tuple[int, int]] = set()
    for area in scene.view_areas():
        x1, z1, x2, z2 = (int(value) // 16 for value in area.split())
        part = {(x, z) for x in range(x1, x2 + 1) for z in range(z1, z2 + 1)}
        assert len(part) <= 256
        chunks |= part
    middle, radius = scene.CENTRE // 16, int(client_perf.OPTIONS["renderDistance"]) + 1
    assert {(middle + x, middle + z) for x in (-radius, radius) for z in (-radius, radius)} <= chunks


def test_waits_until_the_loading_screen_is_closed() -> None:
    states = iter(
        [
            {"inWorld": False, "screen": "GenericMessageScreen"},
            {"inWorld": True, "screen": "ReceivingLevelScreen"},
            {"inWorld": True, "screen": None},
        ]
    )
    wait_for_world(lambda: next(states))
    assert next(states, None) is None


def test_names_a_screen_that_waits_for_an_answer() -> None:
    with pytest.raises(CheckFailed, match="screen BackupConfirmScreen"):
        wait_for_world(lambda: {"inWorld": False, "screen": "BackupConfirmScreen"})


class FakeSession:
    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)

    def call(self, tool: str, **arguments: Any) -> str:
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


def test_waits_while_the_game_is_too_busy_to_answer() -> None:
    session: Any = FakeSession("\nNo answer.", '{"inWorld": true, "screen": null}')
    wait_for_world(lambda: read_state(session, "1"))


def test_gives_up_on_a_game_that_never_answers() -> None:
    session: Any = FakeSession("\nNo answer.")
    with pytest.raises(GameBusy, match="its state: No answer"):
        wait_for_world(lambda: read_state(session, "1"))


@pytest.mark.parametrize("before", [None, "maxThreads = -1\n[dependencyOverrides]\n", "[dependencyOverrides]\n"])
def test_loads_mods_with_more_threads(tmp_path: Path, before: str | None) -> None:
    file = tmp_path / "config" / "fml.toml"
    if before is not None:
        file.parent.mkdir()
        file.write_text(before)
    add_loading_threads(tmp_path)
    after = tomllib.loads(file.read_text())
    assert after["maxThreads"] == LOADING_THREADS
    assert ("dependencyOverrides" in after) == (before is not None)


def test_says_why_the_bridge_stopped() -> None:
    class Deaf:
        def call(self, tool: str, **arguments: Any) -> str:
            if tool == "instance_log":
                return "other\nGame thread worker-1 has ended, stopping the HMC-MCP-Bridge bridge.\nother"
            raise CheckFailed("headlessmc-mcp refused tools/call")

    session: Any = Deaf()
    with pytest.raises(CheckFailed, match=r"refused tools/call\nGame thread worker-1 has ended.*bridge.$"):
        screenshot(session, "1")


def test_opens_the_world_once_the_game_has_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    answers = ["Packops does not answer on port 1", '{"code": "CLIENT_LOADING"}', None]

    def call(self: packops.Client, tool: str, **arguments: Any) -> dict[str, Any]:
        answer = answers.pop(0)
        if answer:
            raise CheckFailed(answer)
        return {}

    monkeypatch.setattr(packops.Client, "call", call)
    open_world(packops.Client(1))
    assert not answers
    answers.append("no such world")
    with pytest.raises(CheckFailed, match="no such world"):
        open_world(packops.Client(1))


def test_reads_the_answers_of_the_game(tmp_path: Path) -> None:
    picture = tmp_path / "a.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 2262, 1361) + b"rest")
    assert png_size(picture) == (2262, 1361)
    log = tmp_path / "latest.log"
    log.write_text("[x] GL info: Some Card GL version 4.6\n")
    assert graphics(log) == "Some Card GL version 4.6"


def test_shaders(tmp_path: Path) -> None:
    assert shaders(tmp_path) == "none"
    file = tmp_path / "config" / "iris.properties"
    file.parent.mkdir()
    file.write_text("#comment\nenableShaders=true\nshaderPack=Pack r5 + Extra\n")
    assert shaders(tmp_path) == "Pack r5 + Extra"
    file.write_text("enableShaders=false\nshaderPack=Pack.zip\n")
    assert shaders(tmp_path) == "none"


def test_the_options_of_the_profile_replace_those_of_the_pack(tmp_path: Path) -> None:
    file = tmp_path / "options.txt"
    file.write_text("maxFps:60\nrenderDistance:32\nlang:nl_nl\n")
    write_client_options(tmp_path, client_perf.OPTIONS)
    lines = file.read_text().splitlines()
    assert {"lang:nl_nl", "maxFps:260", "renderDistance:12", "fullscreen:false"} <= set(lines)
    names = [line.partition(":")[0] for line in lines]
    assert len(names) == len(set(names))
