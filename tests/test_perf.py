from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from packtools import questy
from packtools.core import SetupError
from packtools.perf import CHUNKS_KEPT, Load, busy_cpus, differences, is_slower


def report(average: float, **changes: Any) -> dict[str, Any]:
    base = {
        "questy": {"sha256": "a"},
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


def test_a_new_questy_build_is_pointed_out() -> None:
    assert differences(report(1), report(1)) == []
    (warning,) = differences(report(1), report(1, questy={"sha256": "b"}))
    assert "Questy build changed" in warning


def test_changed_java_options_are_pointed_out() -> None:
    (warning,) = differences(report(1), report(1, jvm=["-Xmx4G", "-XX:+UseZGC"]))
    assert "from '-Xmx10G' to '-Xmx4G -XX:+UseZGC'" in warning


def test_a_busy_computer_is_pointed_out() -> None:
    (warning,) = differences(report(1), report(1, busy_cpus_before=999.0))
    assert "busy before the latest run" in warning


def test_latest_jar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("QUESTY_DIR", str(tmp_path))
    with pytest.raises(SetupError, match="No Questy jar"):
        questy.latest_jar()

    libs, source = tmp_path / "questy-mod/build/libs", tmp_path / "questy-mod/src/main/A.java"
    for folder in (libs, source.parent):
        folder.mkdir(parents=True)
    source.touch()
    os.utime(source, (50, 50))
    for name, age in (("questy-0.2.0.jar", 100), ("questy-0.1.0.jar", 200), ("questy-0.2.0-sources.jar", 300)):
        (libs / name).touch()
        os.utime(libs / name, (age, age))
    assert questy.latest_jar().name == "questy-0.1.0.jar"
    assert "Warning" not in capsys.readouterr().out

    os.utime(source, (400, 400))
    questy.latest_jar()
    assert "source is newer" in capsys.readouterr().out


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
