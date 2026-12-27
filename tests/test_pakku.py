from __future__ import annotations

import contextlib
import json
import os
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import project

from packtools import busy, clean, cli, core, pakku
from packtools.core import CheckFailed, Pack, SetupError

MakePack = Callable[..., Pack]
Act = Callable[[Callable[[Path], None]], None]


@pytest.fixture
def act(monkeypatch: pytest.MonkeyPatch) -> Act:
    """Replaces Pakku by this change to the pack's folder."""

    def setup(change: Callable[[Path], None]) -> None:
        def run(slug: str, arguments: Any) -> int:
            change(core.PACKS / slug)
            return 0

        monkeypatch.setattr(pakku, "_pakku", run)

    return setup


def set_projects(*projects: dict[str, Any]) -> Callable[[Path], None]:
    def change(folder: Path) -> None:
        lock = json.loads((folder / "pakku-lock.json").read_text())
        (folder / "pakku-lock.json").write_text(json.dumps({**lock, "projects": list(projects)}))

    return change


def test_changes_are_listed_and_can_be_undone(
    make_pack: MakePack, act: Act, capsys: pytest.CaptureFixture[str]
) -> None:
    updated, one_platform = project("b"), project("c")
    pack = make_pack(project("a"), project("b"))
    before = (pack.dir / "pakku-lock.json").read_bytes()
    updated["files"] = [{**updated["files"][0], "file_name": "b-2.jar"}, updated["files"][1]]
    one_platform["files"] = one_platform["files"][1:]
    act(set_projects(updated, one_platform))
    assert pakku.run("demo", ["update", "-a"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:3] == [
        "  - removed a",
        "  * changed b: curseforge b.jar -> b-2.jar",
        "  + added c: c.jar from modrinth (NOT on curseforge)",
    ]
    subprocess.run(lines[3].removeprefix("To undo this: "), shell=True, check=True, cwd=core.PACKS.parent)
    assert (pack.dir / "pakku-lock.json").read_bytes() == before


@pytest.mark.parametrize("command", ["add", "rm", "link"])
def test_a_change_that_did_not_happen_fails(make_pack: MakePack, act: Act, command: str) -> None:
    make_pack()
    act(lambda folder: None)
    with pytest.raises(CheckFailed, match="changed nothing"):
        pakku.run("demo", [command, "jei"])
    assert pakku.run("demo", ["update", "-a"]) == 0
    assert pakku.run("demo", [command, "--help"]) == 0


def test_a_backup_is_made_when_pakku_is_interrupted(make_pack: MakePack, act: Act) -> None:
    make_pack(project("a"))

    def change(folder: Path) -> None:
        (folder / "pakku-lock.json").write_text("{")
        raise core.Cancelled

    act(change)
    with pytest.raises(core.Cancelled):
        pakku.run("demo", ["update"])
    assert "id-a" in (busy.state_dir("demo") / "undo" / "pakku-lock.json").read_text()


def test_pakku_gets_no_piped_answers(make_pack: MakePack, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make_pack()
    script = tmp_path / "bin" / "pakku"
    script.parent.mkdir()
    script.write_text(f'#!/bin/sh\ncat > "{tmp_path}/answers"\necho "$PACKTOOLS_DIRECT $*" > "{tmp_path}/arguments"\n')
    script.chmod(0o755)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    assert cli.main(["pakku", "demo", "-y", "update", "--", "x y"]) == 0
    assert (tmp_path / "answers").read_text() == ""
    assert (tmp_path / "arguments").read_text() == "1 demo -y update -- x y\n"


@contextlib.contextmanager
def another_command(seconds: float) -> Iterator[None]:
    """A process that uses the pack for this long."""
    read, write = os.pipe()
    child = os.fork()
    if child == 0:
        with busy.hold("demo"):
            os.write(write, b"x")
            time.sleep(seconds)
        os._exit(0)
    os.read(read, 1)
    try:
        yield
    finally:
        os.waitpid(child, 0)
        os.close(read)
        os.close(write)


def test_two_commands_take_turns(make_pack: MakePack, capsys: pytest.CaptureFixture[str]) -> None:
    make_pack()
    with another_command(0.5):
        with pytest.raises(SetupError, match="Another command is using packs/demo"), busy.hold("demo", wait=False):
            pass
        # A second hold by the same command does not wait for the first.
        with busy.hold("demo"), busy.hold("demo"):
            pass
    assert capsys.readouterr().out.count("Waiting for it") == 1


def test_clean_leaves_a_pack_in_use_alone(make_pack: MakePack, capsys: pytest.CaptureFixture[str]) -> None:
    cache = make_pack().dir / "build" / ".cache" / "a.jar"
    cache.parent.mkdir(parents=True)
    cache.touch()
    with another_command(0.5):
        clean.clean("demo", yes=True)
    assert cache.is_file() and "skipped" in capsys.readouterr().out
