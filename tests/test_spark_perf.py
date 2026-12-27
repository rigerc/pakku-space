from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

from packtools import cli, client_perf, perf, spark, spark_perf, worldgen
from packtools.core import CheckFailed, SetupError
from packtools.mcp import Session


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every sleep passes at once."""
    now = [0.0]
    monkeypatch.setattr("packtools.spark_perf.time.monotonic", lambda: now[0])
    monkeypatch.setattr("packtools.spark_perf.time.sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))


class Game:
    """A session whose server answers in its log before the call returns."""

    def __init__(self, folder: Path, exit_text: str = "Process exited with code 0") -> None:
        self.log = folder / "logs" / "latest.log"
        self.log.parent.mkdir()
        self.log.write_text("Data has been written to: an older one\n")
        self.exit_text = exit_text
        self.calls: list[dict[str, Any]] = []

    def call(self, tool: str, timeout: float = 60, **arguments: Any) -> str:
        self.calls.append({"tool": tool, **arguments})
        if tool == "wait_for":
            return self.exit_text
        if "spark" in arguments["command"]:
            with self.log.open("a") as log:
                log.write("Data has been written to: new\n")
        return ""


@pytest.fixture
def console(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., spark_perf.Console]:
    def make(running: bool = True, **options: str) -> spark_perf.Console:
        monkeypatch.setattr(spark_perf, "game_in", lambda folder: 1 if running else None)
        return spark_perf.Console(cast(Session, Game(tmp_path, **options)), "3", tmp_path)

    return make


def test_run_finds_a_reply_that_came_at_once(console: Callable[..., spark_perf.Console]) -> None:
    server = console()
    server.run(f"spark {spark.STOP}", "Data has been written to")
    assert cast(Game, server.session).calls == [
        {"tool": "server_command", "instance": "3", "command": f"spark {spark.STOP}", "waitSeconds": 0}
    ]


def test_a_client_gets_its_own_spark_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(spark_perf, "game_in", lambda folder: True)
    game = Game(tmp_path)
    (tmp_path / spark.SAVED).mkdir(parents=True)
    (tmp_path / spark.SAVED / "profile-1.sparkprofile").write_text("content")
    target = tmp_path / "results" / "a.sparkprofile"
    spark_perf.ClientConsole(cast(Session, game), "3", tmp_path).save_spark(target)
    assert game.calls == [{"tool": "game_command", "instance": "3", "command": "/sparkc profiler stop --save-to-file"}]
    assert target.read_text() == "content"


def test_run_ignores_older_replies(console: Callable[..., spark_perf.Console]) -> None:
    with pytest.raises(CheckFailed, match="nothing after 20 s"):
        console().run("seed", "Data has been written to")


def test_run_fails_when_the_server_stopped(console: Callable[..., spark_perf.Console]) -> None:
    with pytest.raises(CheckFailed, match="the game stopped"):
        console(running=False).run("seed", "Seed")


def test_stop_requires_a_clean_exit(console: Callable[..., spark_perf.Console], tmp_path: Path) -> None:
    server = console()
    server.stop()
    (tmp_path / "crash-reports").mkdir()
    (tmp_path / "crash-reports" / "crash.txt").touch()
    with pytest.raises(CheckFailed, match="did not stop cleanly"):
        server.stop()


def test_stop_reports_an_exit_code(console: Callable[..., spark_perf.Console]) -> None:
    with pytest.raises(CheckFailed, match="did not stop cleanly: Process exited with code 1"):
        console(exit_text="Process exited with code 1").stop()


def test_profiles_are_never_uploaded() -> None:
    assert "--save-to-file" in spark.STOP
    assert "--timeout" not in spark.START


@pytest.mark.parametrize("extra", [["--save-baseline"], ["--seconds", "29"], ["--client", "--save-baseline"]])
def test_options_that_do_not_go_with_spark(extra: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    for module in (spark_perf, client_perf):
        monkeypatch.setattr(module, "profile", lambda *arguments: pytest.fail("ran"))
    with pytest.raises(SetupError, match=r"--spark (takes 30 seconds or more|has no baseline)"):
        cli._run(cli._parser().parse_args(["profile", "a", "--spark", *extra]))


def test_worldgen_is_not_measured_with_spark() -> None:
    assert perf.TickTest.spark_is_free
    assert not worldgen.WorldgenTest.spark_is_free
