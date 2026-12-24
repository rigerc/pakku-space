from __future__ import annotations

import json
import os
import socket
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from packtools import packops, perf
from packtools.core import ROOT, Pack, SetupError
from packtools.perf import (
    CHUNKS_KEPT,
    Load,
    busy_cpus,
    changed_mods,
    differences,
    is_slower,
    pack_changes,
    show,
    show_comparison,
    slowest_mods,
)


def report(average: float, **changes: Any) -> dict[str, Any]:
    base = {
        "packops": {"sha256": "a"},
        "spark": "s",
        "loader": "n",
        "load": 1,
        "seconds": 60,
        "busy_cpus_before": 0.1,
        "jvm": ["-Xmx10G"],
    }
    return {**base, "measured": {"ticks": {"mspt_avg": average}}, **changes}


@pytest.mark.parametrize(
    ("before", "after", "slower"),
    [(10, 13, True), (10, 11, False), (1, 1.5, False), (50, 55, False), (10, 5, False), (0, 5, False)],
)
def test_is_slower(before: float, after: float, slower: bool) -> None:
    assert is_slower(report(before), report(after)) is slower


def test_a_new_packops_build_is_pointed_out() -> None:
    assert differences(report(1), report(1)) == []
    (warning,) = differences(report(1), report(1, packops={"sha256": "b"}))
    assert "Packops build changed" in warning


def test_a_baseline_from_before_the_rename_can_still_be_compared() -> None:
    old = report(1, questy={"sha256": "b"})
    del old["packops"]
    (warning,) = differences(old, report(1))
    assert "Packops build changed" in warning


def test_changed_java_options_are_pointed_out() -> None:
    (warning,) = differences(report(1), report(1, jvm=["-Xmx4G", "-XX:+UseZGC"]))
    assert "from '-Xmx10G' to '-Xmx4G -XX:+UseZGC'" in warning


def test_a_busy_computer_is_pointed_out() -> None:
    (warning,) = differences(report(1), report(1, busy_cpus_before=999.0))
    assert "busy before the latest run" in warning


def test_mods_are_ranked_by_their_time_per_tick() -> None:
    def row(name: str, per_tick: float | None, **more: Any) -> dict[str, Any]:
        return {"mod": name, "server_thread_inclusive_per_tick": per_tick, **more}

    rows = [row("minecraft", 7.5, platform=True), row("a", 0.2), row("b", 4.0), row("idle", 0.0), row("unknown", None)]
    assert [mod["mod"] for mod in slowest_mods({"mods": rows})] == ["b", "a"]


def test_show_separates_a_mods_own_time_from_its_total(capsys: pytest.CaptureFixture[str]) -> None:
    measured = {
        "ticks": {"mspt_avg": 5.0, "mspt_p95": 9.0, "mspt_max": 60.0, "ticks_over_50ms": 1, "ticks": 1200},
        "gc": {"pauses": 2, "pause_total_ms": 50, "longest_pause_ms": 11},
        "allocation": {"mb_per_s": 176.3},
        "heap": {"peak_mb": 851},
    }
    wrapper = {"mod": "wrapper", "server_thread_self": 12.0, "server_thread_inclusive_per_tick": 4.78}
    analysis = {"meta": {"ticks": 1200}, "mods": [wrapper]}
    show(report(5, pack="a", measured=measured, start_seconds=14.0, server_analysis=analysis))
    assert "    4.78    0.01  wrapper\n" in capsys.readouterr().out


def test_changed_mods_leaves_out_the_game_and_noise() -> None:
    deltas = {"minecraft": 6.6, "a": 0.3, "b": -2.0, "noise": 0.01, "unknown": None}
    result = {
        "analysis": {"mods": [{"mod": "minecraft", "platform": True}]},
        "comparison": {"mods": [{"mod": m, "server_thread_per_tick_delta": d} for m, d in deltas.items()]},
    }
    assert [mod["mod"] for mod in changed_mods(result)] == ["b", "a"]


def test_pack_changes() -> None:
    before = {"mods": ["a", "b", "c"], "mod_files": {"a": "a-1.jar", "b": "b-1.jar", "c": "c-1.jar"}}
    after = {"mods": ["b", "c", "d"], "mod_files": {"b": "b-2.jar", "c": "c-1.jar", "d": "d-1.jar"}}
    assert pack_changes(before, before) == []
    assert pack_changes(before, after) == [
        "Added since the baseline (1): d",
        "Removed since the baseline (1): a",
        "Updated since the baseline (1):",
        "  b: b-1.jar -> b-2.jar",
    ]


def test_an_older_baseline_can_still_be_compared(capsys: pytest.CaptureFixture[str]) -> None:
    measured = {
        "ticks": {"mspt_avg": 5.0, "mspt_p95": 9.0, "mspt_max": 60.0, "ticks_over_50ms": 0},
        "gc": {"pause_total_ms": 50, "longest_pause_ms": 11},
        "allocation": {"mb_per_s": 176.3},
        "heap": {"peak_mb": 851},
    }
    old = report(5, time="1", version="0.1.0", mods=["a"], measured=measured, start_seconds=14.0)
    show_comparison(old, {**old, "time": "2", "mods": ["a", "b"], "mod_files": {"a": "a-1.jar", "b": "b-1.jar"}})
    output = capsys.readouterr().out
    assert "Added since the baseline (1): b" in output
    assert "Updated mods are unknown" in output
    assert "no clear slowdown" in output


def test_latest_jar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("PACKOPS_DIR", str(tmp_path))
    with pytest.raises(SetupError, match="No Packops jar"):
        packops.latest_jar()

    libs, source = tmp_path / "packops-mod/build/libs", tmp_path / "packops-mod/src/main/A.java"
    for folder in (libs, source.parent):
        folder.mkdir(parents=True)
    source.touch()
    os.utime(source, (50, 50))
    for name, age in (("packops-0.2.0.jar", 100), ("packops-0.1.0.jar", 200), ("packops-0.2.0-sources.jar", 300)):
        (libs / name).touch()
        os.utime(libs / name, (age, age))
    assert packops.latest_jar().name == "packops-0.1.0.jar"
    assert "Warning" not in capsys.readouterr().out

    os.utime(source, (400, 400))
    packops.latest_jar()
    assert "source is newer" in capsys.readouterr().out


def test_inspect_port(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        taken = other.getsockname()[1]
        monkeypatch.setenv("PACKOPS_PORT", str(taken))
        assert packops.inspect_port() != taken
        assert f"port {taken} is in use" in capsys.readouterr().out
    assert packops.inspect_port() == taken
    assert not capsys.readouterr().out

    for wrong in ("0", "65536", "abc"):
        monkeypatch.setenv("PACKOPS_PORT", wrong)
        with pytest.raises(SetupError, match="PACKOPS_PORT"):
            packops.inspect_port()


def test_agents_are_given_the_inspect_port() -> None:
    config = (ROOT / ".agnostic-ai/mcps/packops.yaml").read_text()
    assert f"url: http://127.0.0.1:{packops.INSPECT_PORT}/mcp\n" in config


class FakeServer:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, command: str) -> None:
        self.sent.append(command)


@pytest.mark.parametrize("factor", [1, 3])
def test_load_adds_new_chunks_one_by_one_and_frees_old_ones(monkeypatch: pytest.MonkeyPatch, factor: int) -> None:
    monkeypatch.setattr("packtools.perf.time.sleep", lambda seconds: None)
    server = FakeServer()
    load = Load(server, factor)  # type: ignore[arg-type]
    load.run(20)
    load.run(20)
    added = [command.removeprefix("forceload add ") for command in server.sent if " add " in command]
    removed = [command.removeprefix("forceload remove ") for command in server.sent if " remove " in command]
    assert len(added) == len(set(added)) == 200 * factor
    assert removed == added[:-CHUNKS_KEPT]


def test_busy_cpus() -> None:
    assert 0 <= busy_cpus(0.1) <= (os.cpu_count() or 1)


def test_a_killed_inspect_command_leaves_no_server_to_ask(make_pack: Callable[..., Pack]) -> None:
    pack = make_pack()
    perf._endpoint(pack).parent.mkdir(parents=True)
    # This process exists, but it is not `just inspect`.
    perf._endpoint(pack).write_text(json.dumps({"mcp_port": 1, "game_port": 2, "pid": os.getpid()}))
    with pytest.raises(SetupError, match="No game with Packops"):
        perf.call_tool(pack, None, "{}")
    with pytest.raises(SetupError, match="No inspect server"):
        perf.stop_inspect(pack)
