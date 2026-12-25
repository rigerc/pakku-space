from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from packtools import clients, prism
from packtools.core import CheckFailed, Pack, SetupError


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty Prism data folder, and a stand-in for Prism that is never the real one."""
    folder = tmp_path / "prism"
    folder.mkdir()
    monkeypatch.setenv(prism.DATA, str(folder))
    monkeypatch.setenv(prism.BIN, "fake-prism")
    return folder


@pytest.fixture
def started(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    commands: list[list[str]] = []
    monkeypatch.setattr(prism, "_start", commands.append)
    # Not the real ones: a game may be running while the tests run.
    monkeypatch.setattr(clients, "CACHE", tmp_path)
    monkeypatch.setattr(clients, "running_clients", list)
    return commands


def add_instance(root: Path, folder: str, managed_name: str) -> Path:
    path = root / folder
    path.mkdir(parents=True)
    (path / "instance.cfg").write_text(f"[General]\nManagedPackName={managed_name}\nname=Any name\n")
    return path


def test_import_uses_a_file_name_without_the_version(
    make_pack: Callable[..., Pack], data: Path, started: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def export(pack: Pack) -> None:
        archive = prism.archive_path(pack, "modrinth")
        archive.parent.mkdir(parents=True, exist_ok=True)
        archive.write_text(pack.version)

    monkeypatch.setattr(prism, "static", export)
    for version in ("1.0", "2.0"):
        pack = make_pack(version=version)
        prism.import_pack(pack)
        file = pack.run_dir("prism", "demo.mrpack")
        assert file.read_text() == version
        assert started.pop() == ["fake-prism", "--dir", str(data), "--import", str(file)]


def test_a_pack_without_modrinth_is_refused(
    make_pack: Callable[..., Pack], data: Path, started: list[list[str]]
) -> None:
    with pytest.raises(SetupError, match="no Modrinth export"):
        prism.import_pack(make_pack(lock={"target": "curseforge"}))
    assert not started


def test_launch_finds_a_renamed_instance(make_pack: Callable[..., Pack], data: Path, started: list[list[str]]) -> None:
    add_instance(data / "instances", "other", "other")
    add_instance(data / "instances", "My demo", "demo")
    prism.launch(make_pack())
    assert started == [["fake-prism", "--dir", str(data), "--launch", "My demo"]]


def test_launch_needs_an_import_first(make_pack: Callable[..., Pack], data: Path, started: list[list[str]]) -> None:
    with pytest.raises(SetupError, match="just prism demo"):
        prism.launch(make_pack())
    assert not started


def test_unclear_instances_are_refused(data: Path) -> None:
    add_instance(data / "instances", "demo", "")
    with pytest.raises(SetupError, match="another instance"):
        prism.find_instance("demo")
    add_instance(data / "instances", "demo-1", "demo")
    assert prism.find_instance("demo") == data / "instances" / "demo-1"
    add_instance(data / "instances", "demo-2", "demo")
    with pytest.raises(SetupError, match="several instances"):
        prism.find_instance("demo")


def test_instances_in_other_folders_are_found(data: Path, tmp_path: Path) -> None:
    more = json.dumps(json.dumps([str(tmp_path / "more")]))
    (data / "prismlauncher.cfg").write_text(f"[General]\nAdditionalInstanceDirs={more}\nInstanceDir=moved\n")
    first = add_instance(data / "moved", "first", "first")
    second = add_instance(tmp_path / "more", "second", "second")
    assert [prism.find_instance(name) for name in ("first", "second")] == [first, second]


def test_a_prism_that_fails_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    prism._start(["true"])
    with pytest.raises(CheckFailed, match="exit code 1"):
        prism._start(["false"])
    with pytest.raises(SetupError, match="Cannot start"):
        prism._start(["/no/such/prism"])
    monkeypatch.setattr(prism, "START_SECONDS", 0.05)
    prism._start(["sleep", "0.3"])
