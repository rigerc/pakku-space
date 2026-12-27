from __future__ import annotations

import subprocess
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from packtools.core import CheckFailed, Pack, SetupError, extract
from packtools.instance import MARKER, _write_properties, prepare
from packtools.process import BAD_DATA, Game

ECHO = 'echo \'Done (1s)\'; while read line; do echo "got $line"; [ "$line" = stop ] && exit 0; done'


def game(tmp_path: Path, script: str) -> Game:
    return Game(["sh", "-c", script], tmp_path, tmp_path / "logs" / "game.log", {})


def test_commands_reach_the_game(tmp_path: Path) -> None:
    with game(tmp_path, ECHO) as running:
        running.wait_for("Done (", 5, "start")
        running.send("list")
        running.wait_for("got list", 5, "list")
        running.send("stop")
        assert running.wait_for_exit(5, "stop") == 0


def test_an_early_exit_is_reported_with_the_log(tmp_path: Path) -> None:
    with (
        game(tmp_path, "echo 'missing dependency'; exit 3") as running,
        pytest.raises(CheckFailed, match=r"(?s)exited with code 3.*missing dependency"),
    ):
        running.wait_for("Done (", 5, "start")


def test_waiting_ends(tmp_path: Path) -> None:
    with game(tmp_path, "sleep 30") as running, pytest.raises(CheckFailed, match="nothing after"):
        running.wait_for("Done (", 0.5, "start")


def test_does_not_wait_for_a_server_that_gave_up(tmp_path: Path) -> None:
    script = f'echo "{BAD_DATA}. Reset to vanilla"; sleep 30'
    with game(tmp_path, script) as running, pytest.raises(CheckFailed, match="cannot load its data packs"):
        running.wait_for("Done (", 5, "start")


def test_nothing_is_left_running(tmp_path: Path) -> None:
    with game(tmp_path, "sleep 987 & echo $!; wait") as running:
        running.wait_for("\n", 5, "start")
        child = running.text().strip()
    time.sleep(0.2)
    state = subprocess.run(["ps", "-o", "stat=", "-p", child], capture_output=True, text=True, check=False).stdout
    assert state.strip() in ("", "Z")


def test_crash_report_fails(tmp_path: Path) -> None:
    (tmp_path / "crash-reports").mkdir()
    (tmp_path / "crash-reports" / "crash-1.txt").touch()
    with pytest.raises(CheckFailed, match=r"crash-1\.txt"):
        game(tmp_path, "true").require_no_crash()


def test_prepare_keeps_the_world_but_not_the_mods(make_pack: Callable[..., Pack]) -> None:
    folder = make_pack().run_dir("server")
    for name in ("mods", "world"):
        (folder / name).mkdir(parents=True)
    (folder / MARKER).touch()
    prepare(folder, fresh=False)
    assert (folder / "world").is_dir() and not (folder / "mods").exists()
    prepare(folder, fresh=True)
    assert not (folder / "world").exists()


def test_prepare_leaves_other_folders_alone(make_pack: Callable[..., Pack]) -> None:
    folder = make_pack().run_dir("server")
    (folder / "world").mkdir(parents=True)
    with pytest.raises(SetupError, match="not made by"):
        prepare(folder, fresh=True)
    assert (folder / "world").is_dir()


def test_properties_are_merged(tmp_path: Path) -> None:
    path = tmp_path / "server.properties"
    path.write_text("motd=Hello\nserver-port=1\n")
    _write_properties(path, {"server-port": "2"})
    assert path.read_text() == "motd=Hello\nserver-port=2\n"


def test_extract_refuses_to_leave_the_folder(tmp_path: Path) -> None:
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as archive:
        archive.writestr("overrides/../../evil", "x")
    with zipfile.ZipFile(tmp_path / "a.zip") as archive, pytest.raises(CheckFailed, match="Unsafe"):
        extract(archive, "overrides/", tmp_path / "out")
