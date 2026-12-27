from __future__ import annotations

import io
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import project

from packtools.core import Pack
from packtools.requirements import DETAILS, missing

MakePack = Callable[..., Pack]


def jar(name: str, *needs: str, nested: dict[str, bytes] | None = None) -> bytes:
    """A mod. Each need is a mod ID, and can have more settings after a comma."""
    text = f'[[mods]]\nmodId = "{name}"\n'
    for need in needs:
        other, _, settings = need.partition(",")
        text += f'[[dependencies.{name}]]\nmodId = "{other}"\n{settings}\n'
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as file:
        file.writestr(DETAILS["neoforge"], text)
        for path, data in (nested or {}).items():
            file.writestr(path, data)
    return content.getvalue()


def put(folder: Path, name: str, content: bytes) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.jar").write_bytes(content)


def test_a_missing_library_is_found(make_pack: MakePack) -> None:
    pack = make_pack(project("rubberworks"))
    put(pack.dir / "mods", "rubberworks", jar("rubberworks", "titamlib", "neoforge", 'other,type = "optional"'))
    assert missing(pack) == ["rubberworks.jar: rubberworks needs the mod titamlib (server and client)"]
    put(pack.dir / ".pakku/overrides/mods", "own", jar("titamlib"))
    assert missing(pack) == []


def test_a_library_inside_another_jar_counts(make_pack: MakePack) -> None:
    pack = make_pack(project("a"))
    inner = jar("lib", "not_needed_here")
    put(pack.dir / "mods", "a", jar("a", "lib", nested={"META-INF/jars/lib.jar": inner}))
    assert missing(pack) == []


def test_sides(make_pack: MakePack) -> None:
    projects = project("a"), project("lib", side="SERVER"), project("c", side="CLIENT")
    pack = make_pack(*projects)
    put(pack.dir / "mods", "a", jar("a", "lib", 'gone,side = "CLIENT"'))
    put(pack.dir / "mods", "lib", jar("lib"))
    put(pack.dir / "mods", "c", jar("c"))
    assert missing(pack) == [
        "a.jar: a needs the mod lib, which is in the pack, but not on the client (client)",
        "a.jar: a needs the mod gone (client)",
    ]
    assert len(missing(make_pack(*projects, export_server_side_projects_to_client=True))) == 1


@pytest.mark.parametrize("content", [b"not a jar", jar("a", "gone,[[[ =")])
def test_unreadable_mods_are_left_to_the_loader(make_pack: MakePack, content: bytes) -> None:
    pack = make_pack(project("a"))
    put(pack.dir / "mods", "a", content)
    assert missing(pack) == []


def test_projects_that_are_not_exported_do_not_count(make_pack: MakePack) -> None:
    pack = make_pack(project("a"), projects={"a": {"export": False}})
    put(pack.dir / "mods", "a", jar("a", "gone"))
    assert missing(pack) == []
