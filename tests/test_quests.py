from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import project

from packtools import core, quests
from packtools.core import Pack, SetupError
from packtools.quests import EMBERS, QUESTPACKS, Session

MakePack = Callable[..., Pack]
CHAPTER = EMBERS / "books/main/chapters/tech"
BOUNDLESS = {"files": [{"type": "modrinth", "file_name": "boundless-1.21.1-neo-12.2.jar"}]}


def put(root: Path, name: Path, content: str) -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(content)


def run(pack: Pack, questpack: str | None = None, fresh: bool = False) -> Session:
    """What inspect does, with a server that extracts the pack over the old folder."""
    session, edits = quests.start(pack, questpack, fresh)
    for path in (pack.dir / "config").rglob("*"):
        if path.is_file():
            put(session.server, path.relative_to(pack.dir), path.read_text())
    session.sync(edits)
    return session


@pytest.fixture
def pack(make_pack: MakePack) -> Pack:
    pack = make_pack()
    for name in ("a", "b", "c"):
        put(pack.dir, CHAPTER / f"{name}.json", f"{name} 1\n")
    return pack


def text(root: Path) -> dict[str, str]:
    return {path.name: path.read_text() for path in sorted((root / CHAPTER).glob("*"))}


def edit(session: Session) -> None:
    """Changes a, deletes b and adds d."""
    put(session.server, CHAPTER / "a.json", "a edited\n")
    (session.server / CHAPTER / "b.json").unlink()
    put(session.server, CHAPTER / "d.json", "d new\n")


EDITED = {"a.json": "a edited\n", "c.json": "c 1\n", "d.json": "d new\n"}


def test_edits_survive_a_restart_and_the_pack_updates_the_rest(pack: Pack) -> None:
    edit(run(pack))
    put(pack.dir, CHAPTER / "c.json", "c 2\n")
    session = run(pack)
    assert text(session.server) == {**EDITED, "c.json": "c 2\n"}
    assert [path.name for path in session.edits()] == ["a.json", "b.json", "d.json"]


def test_a_start_without_edits_removes_quests_the_pack_deleted(pack: Pack) -> None:
    run(pack)
    (pack.dir / CHAPTER / "b.json").unlink()
    assert text(run(pack).server) == {"a.json": "a 1\n", "c.json": "c 1\n"}


def test_a_fresh_start_saves_the_edits_first(pack: Pack) -> None:
    edit(run(pack))
    session = run(pack, fresh=True)
    assert text(session.server) == text(pack.dir)
    assert session.edits() == {}
    (saved,) = (session.folder / "pulls").iterdir()
    assert b"d new" in (saved / "changes.patch").read_bytes()


def test_the_patch_applies_to_the_pack_and_is_then_done(pack: Pack, tmp_path: Path) -> None:
    session = run(pack)
    edit(session)
    out = session.pull()
    assert out is not None
    report = json.loads((out / "pull.json").read_text())
    assert [Path(name).name for kind in ("added", "changed", "deleted") for name in report[kind]] == [
        "d.json", "a.json", "b.json",
    ]  # fmt: skip
    assert report["also_changed_in_pack"] == []
    # tmp_path holds packs/, like the repository root.
    subprocess.run(["git", "apply", str(out / "changes.patch")], cwd=tmp_path, check=True)
    assert text(pack.dir) == EDITED
    assert session.pull() is None
    assert text(run(pack).server) == EDITED


def test_a_file_changed_on_both_sides_is_reported(pack: Pack, capsys: pytest.CaptureFixture[str]) -> None:
    edit(run(pack))
    put(pack.dir, CHAPTER / "a.json", "a 2\n")
    # Also after a restart, which must not take the pack's version as the starting point of the edit.
    run(pack)
    quests.pull(pack)
    output = capsys.readouterr().out
    assert "The patch would undo that:\n  config/embersquesting/books/main/chapters/tech/a.json\n" in output


def test_files_the_mod_makes_itself_are_left_alone(pack: Pack) -> None:
    session = run(pack)
    put(session.server, EMBERS / "problems.txt", "none")
    put(session.server, EMBERS / "pack/pack.mcmeta", "{}")
    assert session.pull() is None
    assert (run(pack).server / EMBERS / "problems.txt").is_file()


def test_pull_needs_a_session(pack: Pack) -> None:
    with pytest.raises(SetupError, match="no quest session"):
        quests.pull(pack)


def test_the_only_questpack_is_chosen(make_pack: MakePack) -> None:
    pack = make_pack(project("boundless", **BOUNDLESS))
    assert Session(pack).choose_questpack(None) == ""
    put(pack.dir, QUESTPACKS / "main/quests/a.json", "{}")
    assert Session(pack).choose_questpack(None) == "main"
    put(pack.dir, QUESTPACKS / "side/quests/a.json", "{}")
    assert Session(pack).choose_questpack(None) == ""
    assert Session(pack).choose_questpack("side") == "side"
    with pytest.raises(SetupError, match="not a valid questpack"):
        Session(pack).choose_questpack("../main")


def test_a_new_questpack_is_remembered(make_pack: MakePack) -> None:
    pack = make_pack(project("boundless", **BOUNDLESS))
    session = run(pack, "fresh")
    assert (session.server / QUESTPACKS / "fresh").is_dir()
    put(session.server, QUESTPACKS / "fresh/quests/a.json", "{}")
    # Not chosen by anyone, such as a sample that Boundless writes itself.
    put(session.server, QUESTPACKS / "sample/quests/a.json", "{}")
    session = run(pack)
    assert session.questpack == "fresh"
    assert list(session.edits()) == [QUESTPACKS / "fresh/quests/a.json"]


def test_a_questpack_needs_boundless(pack: Pack) -> None:
    with pytest.raises(SetupError, match="does not have Boundless"):
        Session(pack).choose_questpack("main")


def test_paths_are_shown_from_the_repository_root() -> None:
    assert quests._relative(core.ROOT / ".run/x") == Path(".run/x")
