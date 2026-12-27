from __future__ import annotations

import os
import socket
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from packtools import packops, perf
from packtools.core import ROOT, CheckFailed, Pack, SetupError
from packtools.perf import (
    Load,
    busy_cpus,
    differences,
    is_slower,
    memory_use,
    pack_changes,
    show,
    show_comparison,
    tick_times,
)


def report(average: float, **changes: Any) -> dict[str, Any]:
    base = {
        "loader": "n",
        "load": 1,
        "seconds": 60,
        "busy_cpus_before": 0.1,
        "jvm": ["-Xmx10G"],
    }
    return {**base, "ticks": {"average": average}, **changes}


@pytest.mark.parametrize(
    ("before", "after", "slower"),
    [(10, 13, True), (10, 11, False), (1, 1.5, False), (50, 55, False), (10, 5, False), (0, 5, False)],
)
def test_is_slower(before: float, after: float, slower: bool) -> None:
    assert is_slower(report(before), report(after)) is slower


def test_equal_runs_have_no_warnings() -> None:
    assert differences(report(1), report(1)) == []


def test_changed_java_options_are_pointed_out() -> None:
    (warning,) = differences(report(1), report(1, jvm=["-Xmx4G", "-XX:+UseZGC"]))
    assert "from '-Xmx10G' to '-Xmx4G -XX:+UseZGC'" in warning


def test_a_busy_computer_is_pointed_out() -> None:
    (warning,) = differences(report(1), report(1, busy_cpus_before=999.0))
    assert "busy before the latest run" in warning


def test_a_world_that_was_played_in_between_is_pointed_out() -> None:
    before = report(1, world={"folder": "/w", "played": 1})
    assert differences(before, before) == []
    (warning,) = differences(before, report(1, world={"folder": "/w", "played": 2}))
    assert "played or replaced since the baseline" in warning
    # Reports from before --world.
    assert differences(report(1), report(1, world=None)) == []


def test_tick_times() -> None:
    """The answers of a real 1.21.1 server, once with a decimal comma."""
    answers = """\
[23:12:55] [Server thread/INFO]: Target tick rate: 20.0 per second.
Average time per tick: 8.6ms (Target: 50.0ms)
[23:12:55] [Server thread/INFO]: Percentiles: P50: 7.4ms P95: 17.3ms P99: 26.3ms, sample: 100
Average time per tick: 10,6ms (Target: 50,0ms)
Percentiles: P50: 8,4ms P95: 19,3ms P99: 20,3ms, sample: 100
"""
    assert tick_times(answers) == {"average": 9.6, "median": 7.9, "p95": 18.3, "worst": 26.3}
    with pytest.raises(CheckFailed, match="tick times"):
        tick_times("Unknown or incomplete command")


def test_memory_use_with_g1() -> None:
    log = """\
[24651ms] GC(56) Pause Remark 319M->319M(744M) 5,197ms
[24697ms] GC(56) Concurrent Mark Cycle 132,319ms
[26742ms] GC(57)   Evacuate Collection Set: 7,07ms
[26742ms] GC(57) Pause Young (Prepare Mixed) (G1 Evacuation Pause) 691M->311M(744M) 7,914ms
"""
    expected = {
        "pauses": 2,
        "pause_total_ms": 13.1,
        "longest_pause_ms": 7.9,
        "allocated_mb_per_s": 37.2,
        "peak_mb": 691,
    }
    assert memory_use(log, 10) == expected


def test_memory_use_with_zgc() -> None:
    log = """\
[100ms] GC(0) Y: Pause Mark Start 0.012ms
[110ms] GC(0) Y: Concurrent Mark 9.500ms
[120ms] GC(0) Y: Pause Mark End 0.020ms
[130ms] GC(0) Minor Collection (Allocation Rate) 1024M(10%)->300M(3%) 0.030s
[930ms] GC(1) Minor Collection (Allocation Rate) 1300M(13%)->310M(3%) 0.031s
"""
    use = memory_use(log, 1)
    assert (use["pauses"], use["allocated_mb_per_s"], use["peak_mb"]) == (2, 1000.0, 1300)
    assert memory_use("", 10)["pauses"] == 0


def test_an_older_baseline_is_not_compared(
    make_pack: Callable[..., Pack], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(perf, "ROOT", tmp_path)
    perf.write_report(tmp_path / "baseline.json", {"time": "old"})
    new = {"time": "new", "format": perf.FORMAT}

    def never(before: dict[str, Any], after: dict[str, Any]) -> None:
        raise AssertionError

    perf.save(make_pack(), tmp_path, new, False, lambda report: None, never)
    assert "--save-baseline" in capsys.readouterr().out
    assert perf.read_report(tmp_path / "baseline.json") == {"time": "old"}
    with pytest.raises(SetupError, match="--save-baseline"):
        perf.compared(tmp_path, "just profile a", perf.FORMAT)
    perf.save(make_pack(), tmp_path, new, True, lambda report: None, never)
    assert perf.read_report(tmp_path / "baseline.json") == new


def test_show(capsys: pytest.CaptureFixture[str]) -> None:
    ticks = {"average": 5.0, "median": 4.0, "p95": 9.0, "worst": 60.0}
    memory = memory_use("[1ms] GC(1) Pause Young 691M->311M(744M) 7.9ms", 10)
    run = report(5, pack="a", version="1", time="1", mods=[], mod_files={}, ticks=ticks, memory=memory, start_seconds=9)
    show(run)
    show_comparison(run, {**run, "ticks": {**ticks, "average": 15.0}})
    output = capsys.readouterr().out
    assert "tick time: 5.0 ms average" in output
    assert "average tick          5 ->        15 ms  (+200 %)" in output
    assert "SLOWER than the baseline" in output


def test_phases(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    times = iter([0.0, 26.04, 90.0, 95.0])
    monkeypatch.setattr("packtools.perf.time.monotonic", lambda: next(times))
    phases = perf.Phases()
    for name in ("export", "start", "stop"):
        phases.start(name)
    seconds = phases.seconds()
    assert seconds == {"export": 26.0, "start": 64.0, "stop": 5.0}
    perf.show_phases(seconds)
    assert capsys.readouterr().out == "This run took 95 s: export 26 s, start 64 s, stop 5 s.\n"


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

    def run(self, command: str, reply: str, timeout: float = 20, every: float = 0.25) -> None:
        self.sent.append(command)

    def text(self) -> str:
        return ""


@pytest.mark.parametrize("factor", [1, 3])
def test_the_load_is_mobs_and_no_new_chunks(factor: int) -> None:
    server = FakeServer()
    Load(server, factor).prepare()
    assert sum("summon" in command for command in server.sent) == perf.MOBS_PER_LOAD * factor
    assert [command for command in server.sent if "forceload add" in command] == ["forceload add 0 0 127 127"]


def test_a_run_with_spark_is_pointed_out() -> None:
    (warning,) = differences(report(1), report(1, spark=True))
    assert "spark was installed" in warning
    assert differences(report(1), report(1, spark=False)) == []


def test_only_the_fixed_scene_needs_a_new_baseline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(perf.worlds, "read", lambda folder: None)
    assert perf.TickTest(60, 1).format != perf.FORMAT
    assert perf.TickTest(60, 1, Path("w")).format == perf.FORMAT


def test_busy_cpus() -> None:
    assert 0 <= busy_cpus(0.1) <= (os.cpu_count() or 1)


def test_without_a_running_game_there_is_no_packops_to_ask(make_pack: Callable[..., Pack]) -> None:
    with pytest.raises(SetupError, match="No game with Packops"):
        perf.call_tool(make_pack(), None, "{}")
