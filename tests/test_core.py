from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import project

from packtools.core import CheckFailed, Pack, SetupError, inside


@pytest.mark.parametrize("path", ["../x", "mods/../../x", "/etc/x", "C:/x", "..\\x"])
def test_inside_refuses_paths_that_leave_the_folder(path: str) -> None:
    with pytest.raises(CheckFailed):
        inside(Path("/base"), path)


def test_inside_keeps_normal_paths() -> None:
    assert inside(Path("/base"), "mods/a.jar") == Path("/base/mods/a.jar")


@pytest.mark.parametrize(
    ("mc", "loader", "version", "build"),
    [
        ("1.21.1", "neoforge", "21.1.268", "268"),
        ("1.21", "neoforge", "21.0.167", "0.167"),
        ("26.1.2", "neoforge", "26.1.2.130", "130"),
        ("26.4.1", "neoforge", "26.4.1.5-beta", "5-beta"),
        ("1.21.1", "fabric", "0.20.1", "0.20.1"),
    ],
)
def test_loader_build(make_pack: Callable[..., Pack], mc: str, loader: str, version: str, build: str) -> None:
    assert make_pack(lock={"mc_versions": [mc], "loaders": {loader: version}}).loader_build == build


def test_settings_from_pakku_json_win(make_pack: Callable[..., Pack]) -> None:
    pack = make_pack(project("jei"), projects={"jei": {"side": "CLIENT", "export": False}})
    assert (pack.projects[0].side, pack.projects[0].exported) == ("CLIENT", False)


@pytest.mark.parametrize("slug", ["", "Bad", "a b", "../x", "-x"])
def test_bad_pack_names(slug: str) -> None:
    with pytest.raises(SetupError):
        Pack(slug)
