from __future__ import annotations

import json
import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import project

from packtools import core, importer
from packtools.core import CheckFailed, Pack, SetupError
from packtools.importer import import_pack, read_source
from packtools.jvm import CLIENT_FILE, CLIENT_MEMORY, SERVER_FILE, read_options

SHA1 = project("jei")["files"][0]["hashes"]["sha1"]
MODRINTH = {
    "name": "Cool: Pack / 2",
    "versionId": "1.4 beta",
    "dependencies": {"minecraft": "1.20.1", "fabric-loader": "0.16.0"},
    "files": [{"path": "mods/jei.jar", "hashes": {"sha1": SHA1}, "downloads": ["https://example.com/jei.jar"]}],
}
CURSEFORGE = {
    "minecraft": {
        "version": "1.20.1",
        "modLoaders": [{"id": "forge-1", "primary": False}, {"id": "neoforge-1.20.1-47.1.100", "primary": True}],
    },
    "overrides": "extra",
    "files": [{"projectID": 100, "fileID": 200}],
}
Make = Callable[..., list[dict[str, Any]]]


def archive(path: Path, manifest: str, content: dict[str, Any], *names: str) -> Path:
    with zipfile.ZipFile(path, "w") as file:
        file.writestr(manifest, json.dumps(content))
        for name in names:
            file.writestr(name, name)
    return path


@pytest.fixture
def pakku(make_pack: Callable[..., Pack], monkeypatch: pytest.MonkeyPatch) -> Make:
    """Replaces Pakku: its import finds the projects given here. Returns how each pack was created."""

    def setup(*found: dict[str, Any]) -> list[dict[str, Any]]:
        created: list[dict[str, Any]] = []

        def create(slug: str, mc: str, loader: tuple[str, str], target: str, **names: str) -> None:
            created.append({"mc": mc, "loader": loader, "target": target, **names})
            make_pack(overrides=["config"])
            shutil.copytree(core.TEMPLATE, core.PACKS / slug, dirs_exist_ok=True)

        def run(pack: Pack, *arguments: str) -> str:
            assert Path(arguments[-1]).name in (importer.MODRINTH, importer.CURSEFORGE)
            (pack.dir / "pakku-lock.json").write_text(json.dumps({**pack.lock, "projects": list(found)}))
            return "output of pakku"

        monkeypatch.setattr(importer, "create", create)
        monkeypatch.setattr(core.Pack, "pakku", run)
        return created

    return setup


def test_modrinth_pack(tmp_path: Path, pakku: Make) -> None:
    created = pakku(project("jei"))
    names = (
        "overrides/config/a.toml", "overrides/openloader/datapacks/b.txt", "overrides/options.txt",
        "overrides/resourcepacks/c.zip", "overrides/.hidden/d", "overrides/[x]/e", "server-overrides/server.properties",
    )  # fmt: skip
    import_pack("demo", archive(tmp_path / "a.mrpack", importer.MODRINTH, MODRINTH, *names), "multiplatform")
    assert created == [
        {"mc": "1.20.1", "loader": ("fabric", "0.16.0"), "target": "multiplatform"}
        | {"name": "Cool Pack 2", "version": "1.4-beta"}
    ]
    pack = Pack("demo")
    manual = ("options.txt", "resourcepacks/c.zip", ".hidden/d", "[x]/e")
    for name in ("config/a.toml", "openloader/datapacks/b.txt", *(f".pakku/overrides/{name}" for name in manual)):
        assert (pack.dir / name).is_file(), name
    assert (pack.dir / ".pakku/server-overrides/server.properties").is_file()
    assert pack.config["overrides"] == ["config", "openloader"]


def test_curseforge_pack(tmp_path: Path, pakku: Make) -> None:
    created = pakku(project("jei"))
    import_pack("demo", archive(tmp_path / "a.zip", importer.CURSEFORGE, CURSEFORGE, "extra/config/a"), "curseforge")
    assert created[0]["loader"] == ("neoforge", "47.1.100")
    assert (created[0]["name"], created[0]["version"]) == ("demo", "0.1.0")
    assert (Pack("demo").dir / "config/a").is_file()


@pytest.mark.parametrize(
    ("manifest", "content", "expected"),
    [
        (importer.MODRINTH, MODRINTH, "mods/jei.jar, from https://example.com/jei.jar: not imported"),
        (importer.CURSEFORGE, CURSEFORGE, "file 200 of https://www.curseforge.com/projects/100: not imported"),
    ],
)
def test_mods_that_pakku_leaves_out_fail_the_import(
    tmp_path: Path, pakku: Make, manifest: str, content: dict[str, Any], expected: str
) -> None:
    other = project("other")
    other["files"][0]["id"] = "999"
    pakku(other)
    with pytest.raises(CheckFailed, match=expected):
        import_pack("demo", archive(tmp_path / "a", manifest, content), "multiplatform")
    assert Pack("demo").projects


def test_bundled_jars_and_git_folders_are_listed_and_not_copied(tmp_path: Path, pakku: Make) -> None:
    pakku(project("jei"))
    names = ("overrides/mods/own.jar", "overrides/config/.git/config")
    with pytest.raises(CheckFailed, match=r"(?s)mods/own\.jar: bundled.*\.git/config"):
        import_pack("demo", archive(tmp_path / "a", importer.MODRINTH, MODRINTH, *names), "multiplatform")
    assert not [path for path in Pack("demo").dir.rglob("*") if path.name in ("own.jar", ".git")]


def test_a_failed_import_leaves_no_pack(tmp_path: Path, pakku: Make) -> None:
    pakku()
    with pytest.raises(CheckFailed, match="output of pakku"):
        import_pack("demo", archive(tmp_path / "a", importer.MODRINTH, MODRINTH), "multiplatform")
    assert not (core.PACKS / "demo").exists()


def test_unsafe_paths_stop_the_import(tmp_path: Path, pakku: Make) -> None:
    pakku(project("jei"))
    with pytest.raises(CheckFailed, match="Unsafe"):
        import_pack("demo", archive(tmp_path / "a", importer.MODRINTH, MODRINTH, "overrides/../../../x"), "modrinth")
    assert not (tmp_path / "x").exists() and not (core.PACKS / "demo").exists()


def test_other_files_are_refused(tmp_path: Path) -> None:
    with pytest.raises(SetupError, match="Cannot read"):
        import_pack("demo", tmp_path / "missing.zip", "modrinth")
    with zipfile.ZipFile(archive(tmp_path / "a", "manifest.json", {"other": 1})) as file, pytest.raises(SetupError):
        read_source(file)


@pytest.mark.parametrize(("recommended", "heap"), [(None, "10G"), (8960, "10G"), (12288, "12288M")])
def test_recommended_memory(tmp_path: Path, pakku: Make, recommended: int | None, heap: str) -> None:
    pakku(project("jei"))
    content = {**CURSEFORGE, "minecraft": {**CURSEFORGE["minecraft"], "recommendedRam": recommended}}
    import_pack("demo", archive(tmp_path / "a", importer.CURSEFORGE, content), "curseforge")
    assert read_options(Pack("demo").dir / CLIENT_FILE, CLIENT_MEMORY) == [f"-Xmx{heap}"]


def test_java_options_of_the_archive_replace_the_default(tmp_path: Path, pakku: Make) -> None:
    pakku(project("jei"))
    source = archive(tmp_path / "a", importer.MODRINTH, MODRINTH, f"overrides/{SERVER_FILE}")
    import_pack("demo", source, "modrinth")
    assert (Pack("demo").dir / ".pakku/server-overrides" / SERVER_FILE).read_text() == f"overrides/{SERVER_FILE}"


def test_secrets_of_the_archive_fail_the_import(
    tmp_path: Path, pakku: Make, capsys: pytest.CaptureFixture[str]
) -> None:
    pakku(project("jei"))
    source = archive(tmp_path / "a", importer.MODRINTH, MODRINTH)
    with zipfile.ZipFile(source, "a") as file:
        file.writestr("overrides/config/web.json", '{"password": "hunter22"}')
    with pytest.raises(CheckFailed, match="has secrets"):
        import_pack("demo", source, "modrinth")
    output = capsys.readouterr().out
    assert "config/web.json: password" in output and "hunter22" not in output
