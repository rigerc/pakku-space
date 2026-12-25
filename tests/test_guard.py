from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from packtools import clients, guard
from packtools.core import ROOT, SetupError
from packtools.instance import MARKER

CLIENT = ["-cp", "libs", "Main", "--assetIndex", "17"]
SERVER = ["@user_jvm_args.txt", "nogui"]

# Runs the guard as headlessmc-mcp does, but apart from the real lock and the games on this computer.
RUN_GUARD = """
import sys
from pathlib import Path
from packtools import clients, guard
clients.CACHE = Path(sys.argv[1])
clients.running_clients = list
guard.start(sys.argv[2], sys.argv[3:])
"""


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "game"
    folder.mkdir()
    (folder / MARKER).touch()
    (folder / "client_jvm_args.txt").write_text("-Xmx1M\n-XX:+UseZGC\n")
    (folder / "user_jvm_args.txt").write_text("-Xmx1M\n")
    monkeypatch.chdir(folder)
    monkeypatch.setattr(clients, "CACHE", tmp_path)
    monkeypatch.setattr(clients, "running_clients", list)
    for variable in ("PACK_CLIENT_MEMORY", "PACK_SERVER_MEMORY"):
        monkeypatch.delenv(variable, raising=False)
    return folder


def fake_java(tmp_path: Path, script: str) -> str:
    java = tmp_path / "fake-java"
    java.write_text(f"#!/bin/sh\n{script}\n")
    java.chmod(0o755)
    return str(java)


def test_the_game_holds_the_place_for_a_client_until_it_ends(folder: Path, tmp_path: Path) -> None:
    java = fake_java(tmp_path, 'echo "$@"; read line')
    command = [sys.executable, "-c", RUN_GUARD, str(tmp_path), java, *CLIENT, "-Xmx2M"]
    with subprocess.Popen(
        command,
        cwd=folder,
        env={"PYTHONPATH": str(ROOT / "scripts"), "PATH": "/usr/bin:/bin"},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as game:
        assert game.stdout is not None
        # The pack's options come first, because Java takes the last one.
        assert game.stdout.readline().split() == ["-Xmx1M", "-XX:+UseZGC", *CLIENT, "-Xmx2M"]
        with pytest.raises(SetupError, match="Another command"):
            guard.start(java, CLIENT)
        game.communicate("\n")
    with clients.only_client():
        pass


def test_refuses_next_to_another_client(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clients, "running_clients", lambda: ["process 1 in /games/1"])
    with pytest.raises(SetupError, match="already running"):
        guard.start("java", CLIENT)


@pytest.mark.parametrize(("arguments", "file"), [(CLIENT, "client_jvm_args.txt"), (SERVER, "user_jvm_args.txt")])
def test_refuses_without_enough_memory(folder: Path, arguments: list[str], file: str) -> None:
    (folder / file).write_text("-Xmx900000G\n")
    with pytest.raises(SetupError, match="only"):
        guard.start("java", arguments)


def test_refuses_a_folder_that_was_not_prepared(folder: Path) -> None:
    (folder / MARKER).unlink()
    with pytest.raises(SetupError, match="just prepare"):
        guard.start("java", CLIENT)


def test_refuses_while_the_last_game_still_saves(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clients, "game_in", lambda path: path == folder)
    with pytest.raises(SetupError, match="A game is running"):
        guard.start("java", SERVER)


def test_other_java_programs_are_not_checked(tmp_path: Path) -> None:
    (tmp_path / "bin").mkdir()
    java = tmp_path / "bin" / "java"
    java.write_text('#!/bin/sh\necho "real $@"\n')
    java.chmod(0o755)
    wrapper = str(ROOT / "bin/guard/bin/java")
    environment = {"PACKTOOLS_JAVA": str(tmp_path), "PATH": "/usr/bin:/bin"}
    result = subprocess.run([wrapper, "-jar", "a b.jar"], env=environment, capture_output=True, text=True, check=True)
    assert result.stdout == "real -jar a b.jar\n"
