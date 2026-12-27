from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import project

from packtools import cli, client_perf, core, scene
from packtools.core import CheckFailed, Pack, SetupError

MakePack = Callable[..., Pack]


@pytest.fixture
def builds(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The loads that a world was built for."""
    made: list[int] = []

    def build(pack: Pack, factor: int) -> Path:
        made.append(factor)
        world = pack.run_dir("profile", "world")
        world.mkdir(parents=True)
        (world / "level.dat").write_text(str(len(made)))
        return world

    monkeypatch.setattr(scene, "build", build)
    return made


def test_a_world_is_built_once(make_pack: MakePack, builds: list[int]) -> None:
    pack = make_pack(project("jei"))
    first = scene.get(pack, 1)
    assert scene.get(pack, 1) == first
    assert builds == [1]
    assert first.world == core.RUN / "demo" / "scene-1" / "world"


def test_a_changed_pack_keeps_its_world_and_names_the_changes(
    make_pack: MakePack, builds: list[int], capsys: pytest.CaptureFixture[str]
) -> None:
    first = scene.get(make_pack(project("old"), project("same")), 1)
    capsys.readouterr()
    assert scene.get(make_pack(project("new"), project("same"), project("hud", side="CLIENT")), 1) == first
    output = capsys.readouterr().out
    assert "Added since that world was made (1): new\n" in output
    assert "Removed since that world was made (1): old\n" in output
    assert "--new-scene" in output and "hud" not in output


def test_other_settings_and_new_scene_build_another_world(make_pack: MakePack, builds: list[int]) -> None:
    scene.get(make_pack(), 1)
    scene.get(make_pack(), 3)
    assert builds == [1, 3]
    scene.get(make_pack(lock={"mc_versions": ["1.21.4"]}), 1)
    assert builds == [1, 3, 1]
    newest = scene.get(make_pack(lock={"mc_versions": ["1.21.4"]}), 1, new=True)
    assert builds == [1, 3, 1, 1]
    assert (newest.world / "level.dat").read_text() == "4"


def test_a_failed_build_keeps_the_old_world(
    make_pack: MakePack, builds: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    first = scene.get(make_pack(), 1)

    def fail(pack: Pack, factor: int) -> Path:
        raise CheckFailed("crashed")

    monkeypatch.setattr(scene, "build", fail)
    with pytest.raises(CheckFailed):
        scene.get(make_pack(), 1, new=True)
    assert scene.get(make_pack(), 1) == first


def test_an_incomplete_world_is_built_again(make_pack: MakePack, builds: list[int]) -> None:
    first = scene.get(make_pack(), 1)
    (first.world.parent / scene.RECORD).unlink()
    scene.get(make_pack(), 1)
    assert builds == [1, 1]


@pytest.mark.parametrize("extra", [[], ["--client", "--world", "/w"]])
def test_new_scene_needs_the_client_without_a_played_world(
    extra: list[str], make_pack: MakePack, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*arguments: Any) -> None:
        raise AssertionError

    monkeypatch.setattr(client_perf, "profile", never)
    make_pack()
    with pytest.raises(SetupError, match="--new-scene goes with --client"):
        cli._run(cli._parser().parse_args(["profile", "demo", "--new-scene", *extra]))
