from __future__ import annotations

import hashlib
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import project

from packtools import prism, prism_sync
from packtools.core import Pack, SetupError
from packtools.instance import client_files
from packtools.prism_sync import STATE, Shipped, compare

MODS = "mods/a-1.jar", "mods/a-2.jar"


def sha1(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


def outcome(
    old: dict[str, str], new: dict[str, str], mine: dict[str, str], reset: tuple[str, ...] = ()
) -> tuple[list[tuple[str, str, bool]], list[str], list[str]]:
    """The comparison of files given as path and content. Every jar belongs to one project."""

    def shipped(files: dict[str, str]) -> dict[str, Shipped]:
        return {path: Shipped(text, "a" if path.endswith(".jar") else None) for path, text in files.items()}

    result = compare(shipped(old), shipped(new), mine.get, reset)
    return [(change.kind, change.target, change.yours) for change in result.changes], result.kept, result.off


@pytest.mark.parametrize(
    ("old", "new", "mine", "expected"),
    [
        ("1", "1", "1", ([], [], [])),
        ("1", "1", "mine", ([], ["config/a"], [])),
        ("1", "1", None, ([], ["config/a"], [])),
        ("1", "2", "1", ([("update", "config/a", False)], [], [])),
        ("1", "2", "2", ([], [], [])),
        ("1", "2", "mine", ([("update", "config/a", True)], [], [])),
        ("1", "2", None, ([("add", "config/a", False)], [], [])),
        ("1", None, "1", ([("remove", "config/a", False)], [], [])),
        ("1", None, "mine", ([("remove", "config/a", True)], [], [])),
        ("1", None, None, ([], [], [])),
        (None, "1", None, ([("add", "config/a", False)], [], [])),
        (None, "1", "mine", ([("update", "config/a", True)], [], [])),
        # Only the name of the old file is known.
        ("", "1", "mine", ([("update", "config/a", True)], [], [])),
    ],
)
def test_a_config(old: str | None, new: str | None, mine: str | None, expected: object) -> None:
    files = [{} if text is None else {"config/a": text} for text in (old, new, mine)]
    assert outcome(files[0], files[1], files[2]) == expected


def test_a_new_version_of_a_mod_replaces_the_old_one() -> None:
    old, new = MODS
    changes, _, off = outcome({old: "1"}, {new: "2"}, {old: "1"})
    assert changes == [("remove", old, False), ("add", new, False)]
    assert not off


def test_a_mod_that_is_switched_off_stays_off() -> None:
    old, new = MODS
    off = f"{old}.disabled"
    assert outcome({old: "1"}, {old: "1"}, {off: "1"}) == ([], [], [old])
    assert outcome({old: "1"}, {old: "2"}, {off: "1"}) == ([("update", off, False)], [], [old])
    changes = [("remove", off, False), ("add", f"{new}.disabled", False)]
    assert outcome({old: "1"}, {new: "2"}, {off: "1"}) == (changes, [], [new])


def test_a_deleted_mod_stays_deleted() -> None:
    old, new = MODS
    assert outcome({old: "1"}, {old: "2"}, {}) == ([], [], [old])
    assert outcome({old: "1"}, {new: "2"}, {}) == ([], [], [new])


def test_reset_takes_the_version_of_the_pack() -> None:
    files = {"config/a": "1", "config/b/c": "1", "mods/a-1.jar": "1"}
    mine = {"config/a": "mine", "config/b/c": "mine", "mods/a-1.jar.disabled": "1"}
    assert outcome(files, files, mine, ("config/b",))[0] == [("update", "config/b/c", True)]
    changes = [("remove", "mods/a-1.jar.disabled", False), ("add", "mods/a-1.jar", False)]
    assert outcome(files, files, mine, ("mods/a-1.jar",))[0] == changes
    assert outcome(files, files, {}, ("config/a",))[0] == [("add", "config/a", False)]
    with pytest.raises(SetupError, match="ships no file"):
        outcome(files, files, mine, ("config/typo",))


# --- with files ---------------------------------------------------------------------------------


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "prism"
    folder.mkdir()
    monkeypatch.setenv(prism.DATA, str(folder))
    # An open Prism does not stop a sync.
    monkeypatch.setattr(prism, "prism_is_open", lambda: True)
    monkeypatch.setattr(prism_sync, "require_unused", lambda folder: None)
    # The archives are made by export_files.
    monkeypatch.setattr(prism_sync, "static", lambda pack: None)
    return folder


def export_files(pack: Pack, files: dict[str, str], archive: Path | None = None) -> None:
    archive = archive or prism_sync.archive_path(pack, "modrinth")
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "w") as content:
        content.writestr("modrinth.index.json", json.dumps({"files": [], "names": list(files)}))
        for path, text in files.items():
            content.writestr(f"overrides/{path}", text)


def written(folder: Path) -> dict[str, str]:
    return {path.relative_to(folder).as_posix(): path.read_text() for path in folder.rglob("*") if path.is_file()}


def test_a_new_instance_is_found_and_updated(
    make_pack: Callable[..., Pack], data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pack = make_pack()
    export_files(pack, {"config/a": "1", "config/b": "1", "config/old/c": "1", "saves/w/level.dat": "new"})
    prism_sync.sync(pack, dry_run=True)
    assert not (data / "instances").exists()
    prism_sync.sync(pack)
    instance = data / "instances" / "demo"
    game = instance / "minecraft"
    assert prism.find_instance("demo") == instance
    assert "MaxMemAlloc=10240" in (instance / "instance.cfg").read_text()
    assert len(written(game)) == 4
    assert not list((data / "instances" / ".tmp").iterdir())

    (game / "config/a").write_text("mine")
    (game / "config/b").write_text("mine")
    (game / "saves/w/level.dat").write_text("played")
    (game / "options.txt").write_text("mine")
    export_files(pack, {"config/a": "1", "config/b": "2", "config/d": "2", "saves/w/level.dat": "newer"})
    before = written(instance)
    prism_sync.sync(pack, dry_run=True)
    assert written(instance) == before
    prism_sync.sync(pack)
    assert written(game) == {
        "config/a": "mine",
        "config/b": "2",
        "config/d": "2",
        "saves/w/level.dat": "played",
        "options.txt": "mine",
    }
    assert not (game / "config/old").exists()
    (backup,) = pack.run_dir("prism-backup").iterdir()
    assert written(backup) == {"config/b": "mine"}

    before = written(instance)
    capsys.readouterr()
    prism_sync.sync(pack)
    assert written(instance) == before
    assert "added 0, updated 0, removed 0" in capsys.readouterr().out


def test_an_interrupted_sync_is_repaired_by_the_next(
    make_pack: Callable[..., Pack], data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pack = make_pack(project("a"), project("b"))
    export_files(pack, {"mods/a-1.jar": "the locked jara", "config/a": "1"})
    prism_sync.sync(pack)
    export_files(pack, {"mods/a-2.jar": "the locked jarb", "config/a": "2"})
    unlink = Path.unlink

    def stop(path: Path, missing_ok: bool = False) -> None:
        if path.name == "a-1.jar":
            raise KeyboardInterrupt
        unlink(path, missing_ok)

    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(Path, "unlink", stop)
        prism_sync.sync(pack)
    prism_sync.sync(pack)
    game = data / "instances" / "demo" / "minecraft"
    assert written(game) == {"mods/a-2.jar": "the locked jarb", "config/a": "2"}


@pytest.mark.parametrize("archive_is_there", [True, False])
def test_an_instance_that_prism_imported(make_pack: Callable[..., Pack], data: Path, archive_is_there: bool) -> None:
    pack = make_pack()
    last = pack.run_dir("prism", "demo.mrpack")
    export_files(pack, {"config/a": "1", "config/gone": "1"}, last)
    instance = data / "instances" / "Renamed"
    game = instance / "minecraft"
    (game / "config").mkdir(parents=True)
    (instance / "instance.cfg").write_text("[General]\nManagedPackName=demo\n")
    prism_sync._write_record(last, instance / "mrpack")
    for path, text in {"config/a": "mine", "config/gone": "1", "config/own": "mine"}.items():
        (game / path).write_text(text)
    if not archive_is_there:
        last.unlink()
    export_files(pack, {"config/a": "1"})
    prism_sync.sync(pack)
    # Without the archive nobody knows who changed the file.
    assert written(game) == {"config/a": "mine" if archive_is_there else "1", "config/own": "mine"}

    # A later import in Prism makes the state of the last sync useless.
    assert prism_sync._last_sync(pack, instance) == {"config/a": Shipped(sha1("1"))}
    (instance / "mrpack" / "modrinth.index.json").write_text('{"files": []}')
    (instance / "mrpack" / "overrides.txt").write_text("config/z\n")
    assert prism_sync._last_sync(pack, instance) == {"config/z": Shipped("")}
    assert (instance / STATE).is_file()


def test_only_the_last_backups_are_kept(tmp_path: Path) -> None:
    for name in ("20260101-000000", "20260102-000000", "20260103-000000", "20260104-000000", "mine"):
        (tmp_path / name).mkdir()
    prism_sync._drop_old_backups(tmp_path)
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "20260102-000000",
        "20260103-000000",
        "20260104-000000",
        "mine",
    ]


def test_a_curseforge_pack_gets_what_its_export_names(make_pack: Callable[..., Pack], data: Path) -> None:
    pack = make_pack(
        project("both"),
        project("server", side="SERVER"),
        project("off", pakku_id="off"),
        lock={"target": "curseforge"},
        projects={"off": {"export": False}},
    )
    (pack.dir / "mods").mkdir()
    for name in ("both", "server", "off"):
        (pack.dir / "mods" / f"{name}.jar").write_text(name)
    archive = prism_sync.archive_path(pack, "modrinth").parents[1] / "curseforge" / "demo-1.0.zip"
    archive.parent.mkdir(parents=True)
    with zipfile.ZipFile(archive, "w") as content:
        content.writestr("overrides/config/a", "1")
    prism_sync.sync(pack)
    game = data / "instances" / "demo" / "minecraft"
    assert written(game) == {"mods/both.jar": "both", "config/a": "1"}
    pack.write_config({**pack.config, "export_server_side_projects_to_client": True})
    pack.reload()
    prism_sync.sync(pack)
    assert written(game) == {"mods/both.jar": "both", "mods/server.jar": "server", "config/a": "1"}


def test_finds_a_jar_that_pakku_saved_under_its_other_name(make_pack: Callable[..., Pack]) -> None:
    def file(platform: str, name: str, sha1: str) -> dict[str, Any]:
        return {"type": platform, "file_name": name, "hashes": {"sha1": sha1}}

    renamed = project("a", files=[file("curseforge", "a-1.jar", "1"), file("modrinth", "a+1.jar", "1")])
    pack = make_pack(renamed, lock={"target": "curseforge"})
    (pack.dir / "mods").mkdir()
    (pack.dir / "mods" / "a+1.jar").write_text("a")
    archive = prism_sync.archive_path(pack, "curseforge")
    archive.parent.mkdir(parents=True)
    zipfile.ZipFile(archive, "w").close()
    with client_files(pack) as files:
        assert list(files) == ["mods/a-1.jar"]
    # Another version is not the same file.
    other = project("a", files=[file("curseforge", "a-1.jar", "1"), file("modrinth", "a+1.jar", "2")])
    pack = make_pack(other, lock={"target": "curseforge"})
    with pytest.raises(SetupError, match=r"a-1\.jar is not downloaded"), client_files(pack):
        pass


def test_versions_are_only_written_if_they_changed(tmp_path: Path) -> None:
    file = tmp_path / "mmc-pack.json"
    assert prism_sync.set_versions(file, "1.21.1", ("neoforge", "21.1.268"))
    assert not prism_sync.set_versions(file, "1.21.1", ("neoforge", "21.1.268"))
    content = json.loads(file.read_text())
    content["components"] += [{"uid": "org.lwjgl3", "dependencyOnly": True}, {"uid": "own.agent"}]
    file.write_text(json.dumps(content))
    assert not prism_sync.set_versions(file, "1.21.1", ("neoforge", "21.1.268"))
    assert prism_sync.set_versions(file, "1.21.1", ("fabric", "0.17"))
    assert [component["uid"] for component in json.loads(file.read_text())["components"]] == [
        "net.minecraft",
        "net.fabricmc.fabric-loader",
        "own.agent",
    ]
    with pytest.raises(SetupError, match="does not know"):
        prism_sync.set_versions(file, "1.21.1", ("other", "1"))
