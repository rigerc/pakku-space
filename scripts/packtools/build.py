"""new, fetch, export and the static checks."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any, cast

from . import leaks, readme, requirements
from .busy import hold, state_dir
from .core import (
    DIRECT,
    PACKS,
    ROOT,
    TEMPLATE,
    TYPE_PATHS,
    Pack,
    Project,
    SetupError,
    check,
    check_slug,
    file_hash,
    say,
)

DEFAULT_MC = "1.21.1"
DEFAULT_LOADER = "neoforge=21.1.268"
DEFAULT_TARGET = "multiplatform"

EXPORTED_FOLDERS = ["config", "defaultconfigs", "kubejs"]
# In the pack folder, but in no archive.
NOT_EXPORTED = {"README.md", "NOTES.md"}
MANUAL_OVERRIDES = ("overrides", "server-overrides", "client-overrides")


def new(slug: str, mc: str, loader: str, target: str) -> None:
    loader_name, separator, loader_version = loader.partition("=")
    if not separator:
        raise SetupError(f"Give the loader with its version, such as {DEFAULT_LOADER}, not '{loader}'.")
    create(slug, mc, (loader_name, loader_version), target, name=slug, version="0.1.0")
    readme.write(Pack(slug))
    say(f"Add mods with: bin/pakku {slug} add <mod>")


def create(slug: str, mc: str, loader: tuple[str, str], target: str, *, name: str, version: str) -> None:
    directory = PACKS / check_slug(slug)
    if directory.exists():
        raise SetupError(f"packs/{slug} already exists.")
    command = [str(ROOT / "bin" / "pakku"), slug, "init", f"--name={name}", f"--version={version}"]
    command += [f"--mc-versions={mc}", f"--loaders={'='.join(loader)}", f"--target={target}"]
    try:
        shutil.copytree(TEMPLATE, directory)
        result = subprocess.run(
            command,
            env={**os.environ, DIRECT: "1"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=120,
            check=False,
        )
        if not (directory / "pakku-lock.json").is_file():
            raise SetupError(f"pakku init did not create a pack:\n{result.stdout}")
        pack = Pack(slug)
        # Pakku ignores a listed folder that does not exist.
        pack.write_config({**pack.config, "overrides": EXPORTED_FOLDERS})
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    say(f"Created packs/{slug}: Minecraft {mc}, {' '.join(loader)}, {target}.")


def static(pack: Pack) -> None:
    """Updates the readme, then downloads, exports and verifies the pack."""
    with hold(pack.slug):
        pack.reload()
        # First, so that a pack whose checks fail has a readme too.
        readme.write(pack)
        notes = verify_lock(pack)
        secrets, others = leaks.find(pack)
        _fail_on(secrets, f"{pack.slug}: these look like secrets or account data", leaks.advice(pack))
        fetch(pack)
        _fail_on(requirements.missing(pack), f"{pack.slug}: required mods are missing")
        export(pack)
        report(pack, notes, others + unexported(pack))


def report(pack: Pack, lock_notes: list[str], others: list[str]) -> None:
    """Prints the notes that the last commit did not have, and the result as the last line."""
    known = _committed_notes(pack)
    new = [note for note in lock_notes if note not in known] + others
    for note in new:
        say(f"  note: {note}")
    file = state_dir(pack.slug) / "notes.txt"
    file.write_text("".join(f"{note}\n" for note in lock_notes + others))
    hidden = len(lock_notes) + len(others) - len(new)
    more = f" Notes that the last commit had too: {hidden}, listed in {os.path.relpath(file, ROOT)}" if hidden else ""
    say(f"[{pack.slug}] PASSED. {len(pack.projects)} projects.{more}")


def _committed_notes(pack: Pack) -> set[str]:
    """The notes about the lock file in the last commit. None if there is no such file."""
    committed = Pack(pack.slug)
    for attribute, name in (("lock", "pakku-lock.json"), ("config", "pakku.json")):
        result = subprocess.run(
            ["git", "-C", str(pack.dir), "show", f"HEAD:./{name}"], capture_output=True, check=False
        )
        if result.returncode != 0:
            return set()
        setattr(committed, attribute, json.loads(result.stdout))
    return set(lock_findings(committed)[1])


def verify_lock(pack: Pack) -> list[str]:
    """Fails on projects without a file. Returns notes on mods that differ between platforms."""
    problems, notes = lock_findings(pack)
    _fail_on(problems, f"{pack.slug}: the lock file has problems")
    return notes


def lock_findings(pack: Pack) -> tuple[list[str], list[str]]:
    """Problems and notes about the projects in the lock file."""
    problems, notes = [], []
    for project in pack.projects:
        missing = [platform for platform in pack.platforms if not project.file_on(platform)]
        if not project.files:
            problems.append(f"{project.name}: no file for {pack.mc_version} {pack.loader[0]}")
        elif missing and project.exported:
            where = " or ".join(missing)
            notes.append(
                f"{project.name} was not found on {where}. Its file is bundled there: check its licence, "
                "or add it by hand if it has another name there."
            )
        elif len({f["file_name"] for f in project.files}) > 1:
            names = ", ".join(f"{f['type']}: {f['file_name']}" for f in project.files)
            notes.append(f"{project.name} has a different file on each platform ({names}).")
        if _address_is_wrong(project):
            notes.append(
                f"{project.name} has a wrong CurseForge address, by a bug in Pakku, so it cannot be downloaded there. "
                f"To take it from Modrinth alone, remove it and run: bin/pakku {pack.slug} add prj --mr=<name>"
            )
    return problems, notes


def _address_is_wrong(project: Project) -> bool:
    """CurseForge splits a file's number into thousands and the rest. Pakku splits it after four digits."""
    file = project.file_on("curseforge") or {}
    match = re.search(r"/files/(\d+)/(\d+)/", file.get("url") or "")
    return match is not None and (int(match[1]), int(match[2])) != divmod(int(file["id"]), 1000)


def fetch(pack: Pack) -> None:
    with hold(pack.slug):
        pack.reload()
        _fetch(pack)


def _fetch(pack: Pack) -> None:
    # --shelve moves unknown files to .pakku/shelf. Without it Pakku deletes them.
    pack.pakku("fetch", "--shelve")
    problems = []
    for project in pack.projects:
        folder = pack.dir / pack.folder(project.type)
        paths = [path for f in project.files for path in folder.rglob(f["file_name"]) if path.is_file()]
        if not paths:
            why = " (Pakku has a wrong CurseForge address for it)" if _address_is_wrong(project) else ""
            problems.append(f"{project.name}: not downloaded{why}")
        elif not any(file_hash(path, "sha1") in project.sha1s for path in paths):
            problems.append(f"{project.name}: the file does not match the lock file")
    _fail_on(problems, f"{pack.slug}: the downloads have problems")
    say(f"{pack.slug}: {len(pack.projects)} projects downloaded and verified.")


def archive_path(pack: Pack, kind: str) -> Path:
    suffix = "mrpack" if kind == "modrinth" else "zip"
    return pack.dir / "build" / kind / f"{pack.config['name']}-{pack.version}.{suffix}"


def export(pack: Pack) -> None:
    with hold(pack.slug):
        pack.reload()
        _export(pack)


def export_if_changed(pack: Pack) -> None:
    """Like export, unless the pack and its archives are the same as after the last verified export."""
    with hold(pack.slug):
        pack.reload()
        record = _export_record(pack)
        if record.is_file() and record.read_text() == _fingerprint(pack, _inputs(pack)):
            say(f"{pack.slug}: nothing changed since the last export.")
        else:
            _export(pack)


def _export_record(pack: Pack) -> Path:
    return state_dir(pack.slug) / "exported.txt"


def _inputs(pack: Pack) -> str:
    """Changes with every file that an export is made from.

    Size and time stand for the contents of downloads, whose hashes `fetch` checks. Reading them would take seconds.
    """
    downloads = {pack.dir / pack.folder(project_type) for project_type in TYPE_PATHS}
    result = hashlib.sha256((ROOT / "mise.toml").read_bytes())  # has the version of Pakku
    for path in sorted(pack.dir.rglob("*")):
        name = path.relative_to(pack.dir).as_posix()
        if name.startswith(("build/", ".pakku/shelf/")) or name in NOT_EXPORTED or not path.is_file():
            continue
        content = _stamp(path) if downloads.intersection(path.parents) else file_hash(path, "sha256")
        result.update(f"{name}\0{content}\n".encode())
    return result.hexdigest()


def _fingerprint(pack: Pack, inputs: str) -> str:
    archives = [archive_path(pack, kind) for kind in [*pack.platforms, "serverpack"]]
    return "\n".join([inputs, *(f"{path.name} {_stamp(path)}" for path in archives)])


def _stamp(path: Path) -> str:
    if not path.is_file():
        return "missing"
    status = path.stat()
    return f"{status.st_size} {status.st_mtime_ns}"


def _export(pack: Pack) -> None:
    before = _inputs(pack)
    _export_record(pack).unlink(missing_ok=True)
    kinds = [*pack.platforms, "serverpack"]
    for kind in kinds:
        archive_path(pack, kind).unlink(missing_ok=True)
    output = pack.pakku("export")
    for kind in kinds:
        check(archive_path(pack, kind).is_file(), f"{pack.slug}: Pakku made no {kind} archive.\n{output}")
    verify_archives(pack)
    # A file that was edited during the export may or may not be in it.
    if _inputs(pack) == before:
        _export_record(pack).write_text(_fingerprint(pack, before))
    say(f"{pack.slug}: exported and verified: {', '.join(kinds)}.")


def verify_archives(pack: Pack) -> None:
    """Every archive holds the projects it should, with the locked files, and no other jar."""
    allowed = {sha1 for project in pack.projects for sha1 in project.sha1s} | _own_files(pack)
    problems = []
    for kind in [*pack.platforms, "serverpack"]:
        with zipfile.ZipFile(archive_path(pack, kind)) as archive:
            content = ArchiveContent(kind, archive)
        problems += content.problems
        problems += [f"{kind}: unexpected file {name}" for name, sha1 in content.jars.items() if sha1 not in allowed]
        for project in pack.projects:
            present = content.has(project)
            if wanted(pack, project, kind) and not present:
                problems.append(f"{kind}: {project.name} is missing (may it be redistributed?)")
            if present and not project.exported:
                problems.append(f"{kind}: {project.name} is included although its export is off")
    _fail_on(problems, f"{pack.slug}: the exports have problems")


def unexported(pack: Pack) -> list[str]:
    """Notes on the pack's own files that are in no export."""
    shipped: set[str] = set()
    for kind in [*pack.platforms, "serverpack"]:
        with zipfile.ZipFile(archive_path(pack, kind)) as archive:
            for name in archive.namelist():
                top, _, rest = name.partition("/")
                shipped.add(rest if top in MANUAL_OVERRIDES else name)

    def files_in(folder: Path, base: Path) -> list[str]:
        files = [path for path in sorted(folder.rglob("*")) if path.is_file() and path.name != ".gitkeep"]
        return [path.relative_to(base).as_posix() for path in files]

    notes = []
    managed = {"build", *(pack.folder(project_type).split("/")[0] for project_type in TYPE_PATHS)}
    for folder in sorted(pack.dir.iterdir()):
        if folder.is_dir() and not folder.name.startswith(".") and folder.name not in managed:
            files = files_in(folder, pack.dir)
            # A folder that is partly exported has its exceptions set in pakku.json.
            if files and shipped.isdisjoint(files):
                notes.append(
                    f"{folder.name}/ is in no export (files: {len(files)}). "
                    f'To ship it, add "{folder.name}" to "overrides" in packs/{pack.slug}/pakku.json.'
                )
    for name in MANUAL_OVERRIDES:
        folder = pack.dir / ".pakku" / name
        notes += [
            f".pakku/{name}/{path} is in no export. "
            "Pakku skips files here that are below a nested folder with a name like mods or datapacks."
            for path in files_in(folder, folder)
            if path not in shipped
        ]
    return notes


class ArchiveContent:
    """What an exported archive installs: files it bundles and files it points to."""

    def __init__(self, kind: str, archive: zipfile.ZipFile) -> None:
        self.kind = kind
        self.problems: list[str] = []
        self.sha1s: set[str] = set()
        self.curseforge_files: set[tuple[str, str]] = set()
        self.jars: dict[str, str] = {}
        for item in archive.infolist():
            if item.is_dir():
                continue
            # Reading a member also checks its CRC.
            with archive.open(item) as stream:
                digest = hashlib.file_digest(cast(io.BufferedReader, stream), "sha1").hexdigest()
            self._add(item.filename, digest)
        if kind == "modrinth":
            for entry in self._manifest(archive, "modrinth.index.json"):
                self._add(entry["path"], entry["hashes"]["sha1"])
        if kind == "curseforge":
            for entry in self._manifest(archive, "manifest.json"):
                self.curseforge_files.add((str(entry["projectID"]), str(entry["fileID"])))

    def _add(self, name: str, sha1: str) -> None:
        self.sha1s.add(sha1)
        if name.endswith(".jar"):
            self.jars[name] = sha1

    def _manifest(self, archive: zipfile.ZipFile, name: str) -> list[dict[str, Any]]:
        if name not in archive.namelist():
            self.problems.append(f"{self.kind}: {name} is missing")
            return []
        return json.loads(archive.read(name)).get("files", [])

    def has(self, project: Project) -> bool:
        if self.sha1s & project.sha1s:
            return True
        file = project.file_on("curseforge")
        if file is None:
            return False
        return (str(project.raw["id"].get("curseforge")), str(file["id"])) in self.curseforge_files


def wanted(pack: Pack, project: Project, kind: str) -> bool:
    if not project.exported:
        return False
    if kind == "serverpack":
        return project.side != "CLIENT"
    return project.side != "SERVER" or bool(pack.config.get("export_server_side_projects_to_client"))


def _own_files(pack: Pack) -> set[str]:
    """SHA-1 of the files the pack ships itself, from .pakku/*overrides."""
    folders = [pack.dir / ".pakku" / name for name in MANUAL_OVERRIDES]
    return {file_hash(path, "sha1") for folder in folders for path in folder.rglob("*") if path.is_file()}


def _fail_on(problems: list[str], title: str, advice: str = "") -> None:
    check(not problems, f"{title}:\n  " + "\n  ".join(problems) + advice)
