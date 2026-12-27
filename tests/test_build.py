from __future__ import annotations

import json
import os
import subprocess
import zipfile
from collections.abc import Callable
from typing import Any

import pytest
from conftest import JAR, project

from packtools import build, cli
from packtools.build import (
    archive_path,
    export,
    export_if_changed,
    report,
    static,
    unexported,
    verify_archives,
    verify_lock,
)
from packtools.busy import state_dir
from packtools.core import CheckFailed, Pack

MakePack = Callable[..., Pack]


def write_archives(
    pack: Pack, server: tuple[str, ...], client: tuple[str, ...], extra: dict[str, bytes] | None = None
) -> None:
    """Archives like Pakku's: the platform ones refer to files, the server pack holds them."""
    sha1s = {p.name: next(iter(p.sha1s)) for p in pack.projects}
    index = {"files": [{"path": f"mods/{n}.jar", "hashes": {"sha1": sha1s[n]}} for n in client]}
    manifest = {"files": [{"projectID": 100, "fileID": 200} for _ in client]}
    content: dict[str, dict[str, bytes]] = {
        "modrinth": {"modrinth.index.json": json.dumps(index).encode()},
        "curseforge": {"manifest.json": json.dumps(manifest).encode()},
        "serverpack": {f"mods/{n}.jar": JAR + n.encode() for n in server} | (extra or {}),
    }
    for kind, files in content.items():
        path = archive_path(pack, kind)
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in files.items():
                archive.writestr(name, data)


def test_complete_archives_pass(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"))
    write_archives(pack, server=("jei",), client=("jei",))
    verify_archives(pack)


def test_missing_project_fails(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"))
    write_archives(pack, server=(), client=("jei",))
    with pytest.raises(CheckFailed, match="serverpack: jei is missing"):
        verify_archives(pack)


def test_unknown_jar_fails(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"))
    write_archives(pack, ("jei",), ("jei",), {"mods/packops-0.1.0.jar": b"not in the lock file"})
    with pytest.raises(CheckFailed, match=r"unexpected file mods/packops-0\.1\.0\.jar"):
        verify_archives(pack)


def test_manual_override_is_expected(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"))
    own = pack.dir / ".pakku/server-overrides/mods/own.jar"
    own.parent.mkdir(parents=True)
    own.write_bytes(b"own")
    write_archives(pack, ("jei",), ("jei",), {"mods/own.jar": b"own"})
    verify_archives(pack)


@pytest.mark.parametrize(("side", "server", "client"), [("CLIENT", (), ("a",)), ("SERVER", ("a",), ())])
def test_sides(make_pack: MakePack, side: str, server: tuple[str, ...], client: tuple[str, ...]) -> None:
    pack = make_pack(project("a", side=side))
    write_archives(pack, server, client)
    verify_archives(pack)


def test_project_with_export_off_must_stay_out(make_pack: MakePack) -> None:
    pack = make_pack(project("spark"), projects={"spark": {"export": False}})
    write_archives(pack, ("spark",), ())
    with pytest.raises(CheckFailed, match="although its export is off"):
        verify_archives(pack)


def test_lock_without_a_file_fails(make_pack: MakePack) -> None:
    with pytest.raises(CheckFailed, match="jei: no file"):
        verify_lock(make_pack(project("jei", files=[])))


def test_project_on_one_platform_gets_a_licence_note(make_pack: MakePack) -> None:
    raw: dict[str, Any] = project("ferrite-core")
    raw["files"] = [f for f in raw["files"] if f["type"] == "modrinth"]
    (note,) = verify_lock(make_pack(raw))
    assert "not found on curseforge" in note and "licence" in note


def test_folders_that_are_in_no_export_are_pointed_out(make_pack: MakePack) -> None:
    pack = make_pack()
    for name in ("config/a.toml", "kubejs/x.js", "mods/a.jar", ".pakku/overrides/lib/mods/b.txt", "config/draft.toml"):
        (pack.dir / name).parent.mkdir(parents=True, exist_ok=True)
        (pack.dir / name).touch()
    write_archives(pack, (), (), {"config/a.toml": b""})
    folder, manual = unexported(pack)
    assert folder.startswith("kubejs/ is in no export") and '"overrides"' in folder
    assert manual.startswith(".pakku/overrides/lib/mods/b.txt is in no export")


def test_files_in_a_client_override_folder_count_as_exported(make_pack: MakePack) -> None:
    pack = make_pack(lock={"target": "modrinth"})
    write_archives(pack, (), ())
    with zipfile.ZipFile(archive_path(pack, "modrinth"), "a") as archive:
        archive.writestr("client-overrides/options.txt", "")
    (pack.dir / ".pakku/client-overrides").mkdir(parents=True)
    (pack.dir / ".pakku/client-overrides/options.txt").touch()
    assert unexported(pack) == []


@pytest.mark.parametrize(("folder", "wrong"), [("1030/4302", True), ("10304/302", False)])
def test_a_wrong_curseforge_address_is_noted(make_pack: MakePack, folder: str, wrong: bool) -> None:
    raw = project("advanced-weather")
    raw["files"][0] |= {"id": "10304302", "url": f"https://edge.forgecdn.net/files/{folder}/a.jar"}
    notes = verify_lock(make_pack(raw))
    assert ["wrong CurseForge address" in note for note in notes] == [True] * wrong


def test_the_report_hides_notes_that_the_last_commit_had(
    make_pack: MakePack, capsys: pytest.CaptureFixture[str]
) -> None:
    def on_modrinth(name: str) -> dict[str, Any]:
        raw = project(name)
        return {**raw, "files": raw["files"][1:]}

    pack = make_pack(on_modrinth("old"))
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false")
    for command in (("init", "-q"), ("add", "."), (*identity, "commit", "-qm", "x")):
        subprocess.run(["git", "-C", str(pack.dir), *command], check=True)
    pack = make_pack(on_modrinth("old"), on_modrinth("new"))
    report(pack, verify_lock(pack), ["other"])
    first, second, last = capsys.readouterr().out.splitlines()
    assert first.startswith("  note: new was not found on curseforge") and second == "  note: other"
    assert last.startswith("[demo] PASSED. 2 projects. Notes that the last commit had too: 1, listed in ")
    assert "old was not found" in (state_dir("demo") / "notes.txt").read_text()


def test_a_check_reads_the_pack_after_its_turn_came(make_pack: MakePack) -> None:
    pack = make_pack(project("old"))
    assert pack.projects
    make_pack(project("new", files=[]))
    with pytest.raises(CheckFailed, match="new: no file"):
        static(pack)


def test_the_last_line_of_a_failed_check_says_so(make_pack: MakePack, capsys: pytest.CaptureFixture[str]) -> None:
    make_pack(project("jei", files=[]))
    assert cli.main(["check", "demo"]) == 1
    output = capsys.readouterr()
    assert output.out.splitlines()[-1] == "[demo] FAILED." and "jei: no file" in output.err


@pytest.fixture
def exports(make_pack: MakePack, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """A pack with a few files, and the times that Pakku exported it."""
    calls: list[str] = []

    def pakku(self: Pack, *arguments: str) -> str:
        calls.append(arguments[0])
        write_archives(self, ("jei",), ("jei",))
        return ""

    monkeypatch.setattr(Pack, "pakku", pakku)
    pack = make_pack(project("jei"))
    for name in ("mods/jei.jar", "config/a.toml", ".pakku/overrides/b.txt", "NOTES.md", "build/site-meta.json"):
        (pack.dir / name).parent.mkdir(parents=True, exist_ok=True)
        (pack.dir / name).write_text("old")
    return calls


def test_an_unchanged_pack_is_exported_once(exports: list[str]) -> None:
    pack = Pack("demo")
    export_if_changed(pack)
    export_if_changed(pack)
    assert len(exports) == 1
    # These are in no archive.
    (pack.dir / "NOTES.md").write_text("new")
    (pack.dir / "build/site-meta.json").write_text("new")
    export_if_changed(pack)
    assert len(exports) == 1
    export(pack)
    assert len(exports) == 2


@pytest.mark.parametrize(
    "name", ["mods/jei.jar", "mods/new.jar", "config/a.toml", ".pakku/overrides/b.txt", "pakku.json", "pakku-lock.json"]
)
def test_any_change_exports_again(exports: list[str], name: str) -> None:
    pack = Pack("demo")
    export_if_changed(pack)
    file = pack.dir / name
    file.write_text((file.read_text() if file.is_file() else "") + " ")
    export_if_changed(pack)
    assert len(exports) == 2


def test_an_edit_that_keeps_the_time_of_a_config_exports_again(exports: list[str]) -> None:
    pack = Pack("demo")
    export_if_changed(pack)
    file = pack.dir / "config/a.toml"
    before = file.stat()
    file.write_text("new")
    os.utime(file, ns=(before.st_atime_ns, before.st_mtime_ns))
    export_if_changed(pack)
    assert len(exports) == 2


def test_a_removed_or_replaced_archive_is_exported_again(exports: list[str]) -> None:
    pack = Pack("demo")
    export_if_changed(pack)
    archive_path(pack, "serverpack").unlink()
    export_if_changed(pack)
    archive_path(pack, "modrinth").write_bytes(b"broken")
    export_if_changed(pack)
    assert len(exports) == 3


def test_a_file_edited_during_the_export_is_not_trusted(exports: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    pack = Pack("demo")
    verify = build.verify_archives

    def edit(pack: Pack) -> None:
        verify(pack)
        (pack.dir / "config/a.toml").write_text(str(len(exports)))

    monkeypatch.setattr(build, "verify_archives", edit)
    export_if_changed(pack)
    monkeypatch.setattr(build, "verify_archives", verify)
    export_if_changed(pack)
    export_if_changed(pack)
    assert len(exports) == 2


def test_an_export_with_problems_is_tried_again(exports: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    pack = Pack("demo")
    export_if_changed(pack)

    def fail(pack: Pack) -> None:
        raise CheckFailed("broken")

    with monkeypatch.context() as patch:
        patch.setattr(build, "verify_archives", fail)
        with pytest.raises(CheckFailed):
            export(pack)
    export_if_changed(pack)
    assert len(exports) == 3
