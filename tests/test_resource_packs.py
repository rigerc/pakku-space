from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from packtools import resource_packs
from packtools.core import Pack

CHOSEN = {"resourcePacks": '["vanilla","file/A: b.zip"]', "incompatibleResourcePacks": '["file/A: b.zip"]'}


def client(folder: Path, packs: str = '["vanilla", "file/A: b.zip"]') -> Path:
    """A client as the pack installs it."""
    for name in ("config", "resourcepacks", "mods"):
        (folder / name).mkdir(parents=True)
    (folder / resource_packs.CONFIG).write_text(f"defaultResourcePacks = {packs}\n")
    (folder / "resourcepacks" / "A: b.zip").write_text("pack")
    return folder


def play(folder: Path) -> None:
    (folder / resource_packs.JOURNAL).write_text(json.dumps({"journal": [{"id": "resource-packs"}]}, indent=2))
    lines = ["lang:nl_nl", *(f"{name}:{value}" for name, value in CHOSEN.items())]
    (folder / "options.txt").write_text("\n".join(lines))


def test_the_second_client_starts_with_the_choice_of_the_first(make_pack: Callable[..., Pack], tmp_path: Path) -> None:
    pack = make_pack()
    first, second = client(tmp_path / "1"), client(tmp_path / "2")
    assert resource_packs.reuse(pack, first) == {}
    assert not (first / resource_packs.JOURNAL).exists()
    play(first)
    resource_packs.keep(pack, first)
    assert resource_packs.reuse(pack, second) == CHOSEN
    journal = json.loads((second / resource_packs.JOURNAL).read_text())
    assert journal == {"journal": [{"id": "resource-packs"}]}


def test_a_pack_that_a_new_mod_can_bring_is_not_forgotten(make_pack: Callable[..., Pack], tmp_path: Path) -> None:
    pack = make_pack()
    names = '["new", "vanilla", "from_a_mod", "file/A: b.zip", "last"]'
    first, second = client(tmp_path / "1", names), client(tmp_path / "2", names)
    play(first)
    resource_packs.keep(pack, first)
    (second / "mods" / "new.jar").touch()
    options = resource_packs.reuse(pack, second)
    assert options["resourcePacks"] == '["new","vanilla","from_a_mod","file/A: b.zip","last"]'


@pytest.mark.parametrize("change", ["config", "pack"])
def test_other_packs_are_chosen_again(make_pack: Callable[..., Pack], tmp_path: Path, change: str) -> None:
    pack = make_pack()
    first = client(tmp_path / "1")
    play(first)
    resource_packs.keep(pack, first)
    second = client(tmp_path / "2", '["vanilla"]' if change == "config" else '["vanilla", "file/A: b.zip"]')
    if change == "pack":
        (second / "resourcepacks" / "A: b.zip").write_text("another")
    assert resource_packs.reuse(pack, second) == {}
    assert not (second / resource_packs.JOURNAL).exists()


def test_nothing_is_kept_without_a_choice(make_pack: Callable[..., Pack], tmp_path: Path) -> None:
    pack = make_pack()
    without = tmp_path / "1"
    without.mkdir()
    resource_packs.keep(pack, without)
    # A game that stopped before Default Options was done.
    early = client(tmp_path / "2")
    (early / "options.txt").touch()
    resource_packs.keep(pack, early)
    assert resource_packs.reuse(pack, early) == {}
