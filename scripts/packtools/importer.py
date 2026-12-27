"""just import: makes a pack from a Modrinth .mrpack or a CurseForge .zip.

Pakku's own import adds the mods and nothing else. This also copies the other files, and reports what was left out.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from . import leaks, readme
from .build import create, lock_findings
from .busy import hold
from .core import TYPE_PATHS, CheckFailed, Pack, SetupError, check, inside, say, unpack
from .jvm import CLIENT_FILE, DEFAULT_HEAP, SERVER_FILE, heap_mb

MODRINTH = "modrinth.index.json"
CURSEFORGE = "manifest.json"
MODRINTH_LOADERS = {"neoforge": "neoforge", "forge": "forge", "fabric-loader": "fabric", "quilt-loader": "quilt"}

# Folders with a plain name can sit in the pack folder and be listed in pakku.json, where names are patterns.
PLAIN_NAME = re.compile(r"\w[\w .-]*")
RESERVED = {"build", *(folder for _, folder in TYPE_PATHS.values())}


@dataclass(frozen=True)
class Source:
    """What the archive's manifest says."""

    manifest: str
    content: dict[str, Any]
    mc_version: str
    loader: tuple[str, str]
    version: str
    # Folder in the archive, and its counterpart in .pakku.
    folders: dict[str, str]

    @property
    def name(self) -> str:
        return self.content.get("name") or ""

    @property
    def recommended_mb(self) -> int | None:
        """The memory that some CurseForge packs recommend for the client."""
        return (self.content.get("minecraft") or {}).get("recommendedRam")

    @property
    def files(self) -> list[dict[str, Any]]:
        return self.content.get("files") or []

    def missing_from(self, pack: Pack) -> list[str]:
        """The files that the manifest names and the pack's lock file does not have."""
        if self.manifest == MODRINTH:
            sha1s = {sha1 for project in pack.projects for sha1 in project.sha1s}
            return [
                f"{entry['path']}, from {next(iter(entry.get('downloads') or []), 'an unknown address')}"
                for entry in self.files
                if entry["hashes"]["sha1"] not in sha1s
            ]
        locked = {
            (str(project.raw["id"].get("curseforge")), str(file["id"]))
            for project in pack.projects
            if (file := project.file_on("curseforge"))
        }
        return [
            f"CurseForge file {entry['fileID']} of https://www.curseforge.com/projects/{entry['projectID']}"
            for entry in self.files
            if (str(entry["projectID"]), str(entry["fileID"])) not in locked
        ]


def import_pack(slug: str, file: Path, target: str) -> None:
    try:
        archive = zipfile.ZipFile(file.expanduser())
    except (OSError, zipfile.BadZipFile) as error:
        raise SetupError(f"Cannot read {file}: {error}") from error
    with archive, hold(slug):
        source = read_source(archive)
        name = re.sub(r'[\\/:*?"<>|\s]+', " ", source.name).strip(" .-") or slug
        version = re.sub(r"[^\w.+-]+", "-", source.version).strip(".-") or "0.1.0"
        create(slug, source.mc_version, source.loader, target, name=name, version=version)
        pack = Pack(slug)
        try:
            _add_projects(pack, source)
            copied, bundled = copy_files(archive, source, pack)
            _set_client_memory(pack, source.recommended_mb)
        except BaseException:
            shutil.rmtree(pack.dir)
            raise
    readme.write(Pack(slug))
    _report(Pack(slug), source, copied, bundled)


def read_source(archive: zipfile.ZipFile) -> Source:
    names = archive.namelist()
    if MODRINTH in names:
        content = json.loads(archive.read(MODRINTH))
        versions = content["dependencies"]
        loaders = [(MODRINTH_LOADERS[key], value) for key, value in versions.items() if key in MODRINTH_LOADERS]
        mc_version, version = versions["minecraft"], content.get("versionId") or ""
        folders = {f"{name}/": name for name in ("overrides", "server-overrides", "client-overrides")}
        manifest = MODRINTH
    elif CURSEFORGE in names and "minecraft" in (content := json.loads(archive.read(CURSEFORGE))):
        mc_version, version = content["minecraft"]["version"], content.get("version") or ""
        listed = sorted(content["minecraft"].get("modLoaders") or [], key=lambda loader: not loader.get("primary"))
        ids = [loader["id"].partition("-") for loader in listed[:1]]
        # Some old packs write neoforge-1.20.1-47.1.100.
        loaders = [(loader, build.removeprefix(f"{mc_version}-")) for loader, _, build in ids]
        folders = {f"{(content.get('overrides') or 'overrides').strip('/')}/": "overrides"}
        manifest = CURSEFORGE
    else:
        raise SetupError("This is not a modpack: it has no Modrinth index and no CurseForge manifest.")
    if len(loaders) != 1:
        raise SetupError(f"This pack has {len(loaders)} mod loaders; the scripts support exactly one.")
    return Source(manifest, content, mc_version, loaders[0], version, folders)


def _add_projects(pack: Pack, source: Source) -> None:
    if not source.files:
        return
    with tempfile.TemporaryDirectory() as folder:
        # Pakku tells the formats apart by file name, so hand it the manifest and not the archive.
        manifest = Path(folder) / source.manifest
        manifest.write_text(json.dumps(source.content))
        output = pack.pakku("-y", "import", str(manifest))
    check(Pack(pack.slug).projects, f"Pakku imported nothing:\n{output}")


def copy_files(archive: zipfile.ZipFile, source: Source, pack: Pack) -> tuple[int, list[str]]:
    """Copies the archive's own files. Returns how many, and the names of those left out."""
    copied, left_out, folders = 0, [], set()
    for item in archive.infolist():
        prefix = next((prefix for prefix in source.folders if item.filename.startswith(prefix)), None)
        if item.is_dir() or prefix is None:
            continue
        path = PurePosixPath(item.filename.removeprefix(prefix).replace("\\", "/"))
        kind = "server-overrides" if str(path) == SERVER_FILE else source.folders[prefix]
        if path.suffix.lower() == ".jar" or ".git" in path.parts:
            left_out.append(str(path))
            continue
        top = path.parts[0]
        base = pack.dir / ".pakku" / kind
        # Pakku drops files from .pakku/overrides that are below a nested folder named mods or datapacks, for example.
        if kind == "overrides" and len(path.parts) > 1 and top not in RESERVED and PLAIN_NAME.fullmatch(top):
            base = pack.dir
            folders.add(top)
        unpack(archive, item, inside(base, str(path)))
        copied += 1
    config = pack.config
    config["overrides"] += sorted(folders - set(config["overrides"]))
    pack.write_config(config)
    return copied, left_out


def _set_client_memory(pack: Pack, recommended_mb: int | None) -> None:
    if not recommended_mb:
        return
    heap = DEFAULT_HEAP
    if recommended_mb > heap_mb([f"-Xmx{DEFAULT_HEAP}"]):
        heap = f"{recommended_mb}M"
        file = pack.dir / CLIENT_FILE
        file.write_text(file.read_text().replace(f"-Xmx{DEFAULT_HEAP}", f"-Xmx{heap}"))
    say(f"The pack recommends {recommended_mb} MB of memory. {CLIENT_FILE} allows {heap}.")


def _report(pack: Pack, source: Source, copied: int, bundled: list[str]) -> None:
    missing = source.missing_from(pack)
    say(f"Imported {len(source.files) - len(missing)} of {len(source.files)} listed files and copied {copied} others.")
    problems, notes = lock_findings(pack)
    for note in notes:
        say(f"  note: {note}")
    problems += [f"{entry}: not imported" for entry in missing]
    problems += [f"{path}: bundled in the archive, not copied" for path in bundled]
    secrets, others = leaks.find(pack)
    for note in others:
        say(f"  note: {note}")
    if secrets:
        found = "\n  ".join(secrets)
        say(f"These look like secrets or account data, so do not commit them yet:\n  {found}{leaks.advice(pack)}")
    if problems:
        raise CheckFailed(
            f"packs/{pack.slug} was created, but is not complete:\n  "
            + "\n  ".join(problems)
            + f"\nAdd what you need with: bin/pakku {pack.slug} add <name>\n"
            "If Pakku cannot add it, for example because it is made for another Minecraft version, put the file in "
            f"packs/{pack.slug}/.pakku/overrides/mods/ or resourcepacks/ there, if its licence allows that."
        )
    check(not secrets, f"packs/{pack.slug} was created, but has secrets or account data. See above.")
    say(f"Next: just check {pack.slug}")
