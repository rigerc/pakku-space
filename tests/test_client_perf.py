from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

import pytest

from packtools import client_perf, packops
from packtools.client_perf import (
    changed_mods,
    differences,
    graphics,
    is_limited,
    is_slower,
    open_world,
    parse_fps,
    per_frame,
    png_size,
    shaders,
    show,
    show_comparison,
    view_areas,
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
        "spark": "s",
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
        "mods_per_frame": {"slow": {"total": 4.0, "own": 1.5}},
        "measured": {
            "ticks": {"mspt_avg": 5.0},
            "gc": {"pauses": 2, "pause_total_ms": 50, "longest_pause_ms": 11},
            "allocation": {"mb_per_s": 176.3},
            "heap": {"peak_mb": 851},
        },
    }
    return {**base, "fps": fps, **changes}


def test_time_per_frame_leaves_out_the_game() -> None:
    mods = [
        {"mod": "minecraft", "platform": True, "inclusive": 9000.0, "self": 5000.0},
        {"mod": "small", "inclusive": 100.0, "self": 100.0},
        {"mod": "big", "inclusive": 2000.0, "self": 500.0},
        {"mod": "idle", "inclusive": 0.0, "self": 0.0},
    ]
    result = per_frame({"meta": {"duration_ms": 10_000}, "mods": mods}, fps=50)
    assert list(result.items()) == [("big", {"total": 4.0, "own": 1.0}), ("small", {"total": 0.2, "own": 0.2})]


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
        before, report([60] * 9, graphics="other", shaders="Pack.zip", options={"maxFps": "60"}, load=3)
    )
    assert len(found) == 5
    assert "the shader pack changed from 'none' to 'Pack.zip'." in found


def test_different_windows_are_not_compared(capsys: pytest.CaptureFixture[str]) -> None:
    show_comparison(report([100]), report([10], window=[2560, 1440]))
    output = capsys.readouterr().out
    assert "Not compared: the window was 1920 x 1080 and is now 2560 x 1440" in output
    assert "Result" not in output


def test_changed_mods() -> None:
    before = report([1], mods_per_frame={"a": {"total": 1.0}, "gone": {"total": 0.5}, "noise": {"total": 1.0}})
    after = report([1], mods_per_frame={"a": {"total": 3.0}, "new": {"total": 0.2}, "noise": {"total": 1.04}})
    assert changed_mods(before, after) == [("a", 2.0), ("gone", -0.5), ("new", 0.2)]


def test_show(capsys: pytest.CaptureFixture[str]) -> None:
    show(report([100, 50, 150]))
    output = capsys.readouterr().out
    assert "FPS: 100 average, 100 median, 50 in the worst second. Window 1920 x 1080" in output
    assert "    4.00    1.50  slow\n" in output
    show_comparison(report([100]), report([50]))
    assert "SLOWER than the baseline" in capsys.readouterr().out


def test_every_area_fits_in_one_command_and_all_of_the_view_is_covered() -> None:
    chunks: set[tuple[int, int]] = set()
    for area in view_areas():
        x1, z1, x2, z2 = (int(value) // 16 for value in area.split())
        part = {(x, z) for x in range(x1, x2 + 1) for z in range(z1, z2 + 1)}
        assert len(part) <= 256
        chunks |= part
    middle, radius = client_perf.CENTRE // 16, int(client_perf.OPTIONS["renderDistance"]) + 1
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
    assert parse_fps("client.fps: 119") == 119
    with pytest.raises(CheckFailed, match="did not tell"):
        parse_fps("Unknown command")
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
