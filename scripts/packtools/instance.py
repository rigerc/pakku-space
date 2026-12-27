"""Installs servers and clients into .run/ from a pack's exported files."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import urllib.request
import zipfile
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import IO, Any

from .build import archive_path, wanted
from .busy import hold
from .core import (
    CACHE,
    ROOT,
    RUN,
    USER_AGENT,
    Pack,
    Project,
    SetupError,
    check,
    download,
    extract,
    file_hash,
    inside,
    place,
    say,
    unpack,
)
from .jvm import SERVER_FILE

# Marks a folder as made by these scripts. No other folder is ever deleted.
MARKER = ".packtools"
VERSION_MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"


@contextlib.contextmanager
def locked(path: Path, busy: str = "") -> Iterator[IO[str]]:
    """Keeps two commands from using one folder at the same time."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SetupError(busy or f"Another command is using {path.parent.relative_to(ROOT)}.") from None
        yield stream


def prepare(folder: Path, fresh: bool) -> None:
    """Empties a folder these scripts made, or only its mods when the world has to stay."""
    check(folder.is_relative_to(RUN) and not folder.is_symlink(), f"Not a run folder: {folder}")
    if folder.exists():
        if any(folder.iterdir()) and not (folder / MARKER).is_file():
            raise SetupError(f"{folder} was not made by these scripts; not changing it.")
        shutil.rmtree(folder if fresh else folder / "mods", ignore_errors=not fresh)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / MARKER).write_text("Made by scripts/packtools. Safe to delete.\n")


def discard(folder: Path) -> None:
    """Deletes a folder these scripts made. Does nothing if there is none."""
    if folder.exists():
        check(folder.is_relative_to(RUN) and not folder.is_symlink(), f"Not a run folder: {folder}")
        check((folder / MARKER).is_file(), f"{folder} was not made by these scripts; not deleting it.")
        shutil.rmtree(folder)


# --- Java ----------------------------------------------------------------------------------------


def java_home(pack: Pack) -> Path:
    """The Java this Minecraft version asks for, from mise."""
    major = _java_major(pack.mc_version)
    for tool in ("java", f"java@temurin-{major}"):
        result = subprocess.run(
            ["mise", "-C", str(ROOT), "where", tool],
            env={**os.environ, "MISE_TRUSTED_CONFIG_PATHS": str(ROOT)},
            capture_output=True,
            text=True,
            check=False,
        )
        home = Path(result.stdout.strip())
        release = home / "release"
        if result.returncode == 0 and release.is_file() and f'JAVA_VERSION="{major}.' in release.read_text():
            return home
    raise SetupError(f"Minecraft {pack.mc_version} needs Java {major}. Run: mise install java@temurin-{major}")


def _java_major(mc_version: str) -> int:
    cached = CACHE / "java-versions.json"
    known: dict[str, int] = json.loads(cached.read_text()) if cached.is_file() else {}
    if mc_version not in known:
        versions = {v["id"]: v["url"] for v in _get_json(VERSION_MANIFEST)["versions"]}
        check(mc_version in versions, f"Mojang lists no Minecraft version {mc_version}.")
        known[mc_version] = _get_json(versions[mc_version])["javaVersion"]["majorVersion"]
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps(known))
    return known[mc_version]


def _get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


# --- HeadlessMC ----------------------------------------------------------------------------------


def hmc(*arguments: str, timeout: int = 600) -> str:
    result = subprocess.run(
        [str(ROOT / "bin" / "hmc"), *arguments],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=timeout,
        check=False,
    )
    check(result.returncode == 0, f"HeadlessMC failed: {' '.join(arguments)}\n{result.stdout[-3000:]}")
    return result.stdout


def _loader_files(pack: Pack) -> Path:
    """A server with only the loader installed, shared by all packs on the same versions."""
    name, version = pack.loader
    key = f"{name}-{pack.mc_version}-{version}"
    folder = CACHE / "servers" / key
    done = folder.with_name(f"{key}.done")
    folder.parent.mkdir(parents=True, exist_ok=True)
    with (folder.parent / ".lock").open("w") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        if not done.is_file():
            say(f"Installing the {name} {version} server (once, about a minute)...")
            shutil.rmtree(folder, ignore_errors=True)
            hmc("server", "add", "-f", "-n", key, "-d", str(folder), name, pack.mc_version, pack.loader_build)
            check(any(folder.iterdir()), f"HeadlessMC installed no files in {folder}.")
            done.touch()
    return folder


# --- server and client files ---------------------------------------------------------------------


def install_server(
    pack: Pack, folder: Path, port: int, settings: dict[str, str], *, fresh: bool, mods: Iterable[Path] = ()
) -> None:
    # Another command could be replacing the archive.
    with hold(pack.slug):
        _install_server(pack, folder, port, settings, fresh, mods)


def _install_server(
    pack: Pack, folder: Path, port: int, settings: dict[str, str], fresh: bool, mods: Iterable[Path]
) -> None:
    archive = archive_path(pack, "serverpack")
    check(archive.is_file(), f"{pack.slug} has no server pack yet. Run: just export {pack.slug}")
    prepare(folder, fresh)
    # The last run left its own version here.
    (folder / SERVER_FILE).unlink(missing_ok=True)
    for item in _loader_files(pack).iterdir():
        if item.is_dir():
            # Libraries are only read, so links save about 180 MB per server.
            shutil.copytree(item, folder / item.name, copy_function=_link, dirs_exist_ok=True)
        else:
            shutil.copyfile(item, folder / item.name)
    with zipfile.ZipFile(archive) as content:
        extract(content, "", folder)
    for mod in mods:
        place(mod, folder / "mods" / f"packtools-{mod.name.removesuffix('.jar')[:40]}.jar")
    # The repo owner accepted https://aka.ms/MinecraftEULA for every server these scripts start.
    (folder / "eula.txt").write_text("eula=true\n")
    _write_properties(folder / "server.properties", {"server-port": str(port), "server-ip": "127.0.0.1", **settings})


def _link(source: str, target: str) -> None:
    Path(target).unlink(missing_ok=True)
    os.link(source, target)


def _write_properties(path: Path, values: dict[str, str]) -> None:
    """Sets these properties and keeps the others, which may come from the pack."""
    lines = path.read_text().splitlines() if path.is_file() else []
    kept = [line for line in lines if line.partition("=")[0].strip() not in values]
    path.write_text("\n".join([*kept, *(f"{key}={value}" for key, value in values.items())]) + "\n")


def install_client(pack: Pack, folder: Path, *, fresh: bool, mods: Iterable[Path] = ()) -> None:
    with hold(pack.slug):
        _install_client(pack, folder, fresh, mods)


def _install_client(pack: Pack, folder: Path, fresh: bool, mods: Iterable[Path]) -> None:
    prepare(folder, fresh)
    with client_files(pack) as files:
        for path, file in files.items():
            file.write(inside(folder, path))
    for mod in mods:
        place(mod, folder / "mods" / f"packtools-{mod.name.removesuffix('.jar')[:40]}.jar")


@dataclass(frozen=True)
class ClientFile:
    """One file that the exported pack installs in a client."""

    sha1: str
    # Downloads or unpacks the file to this path, only when it is needed.
    write: Callable[[Path], None]


@contextlib.contextmanager
def client_files(pack: Pack) -> Iterator[dict[str, ClientFile]]:
    """What the exported pack installs in a client, by path. They can be written while the context is open."""
    kind = "modrinth" if "modrinth" in pack.platforms else "curseforge"
    archive = archive_path(pack, kind)
    check(archive.is_file(), f"{pack.slug} has no export yet. Run: just export {pack.slug}")
    with zipfile.ZipFile(archive) as content:
        if kind == "modrinth":
            files = modrinth_files(content)
        else:
            files = _curseforge_files(pack) | _bundled(content, "overrides/")
        yield files


def modrinth_files(archive: zipfile.ZipFile) -> dict[str, ClientFile]:
    files = {}
    for entry in json.loads(archive.read("modrinth.index.json"))["files"]:
        if (entry.get("env") or {}).get("client") != "unsupported":
            files[entry["path"]] = ClientFile(entry["hashes"]["sha1"], partial(_download_to, entry))
    return files | _bundled(archive, "overrides/") | _bundled(archive, "client-overrides/")


def _download_to(entry: dict, target: Path) -> None:
    place(download(entry["downloads"][0], "sha512", entry["hashes"]["sha512"]), target)


def _curseforge_files(pack: Pack) -> dict[str, ClientFile]:
    """A CurseForge zip only names files by id. Their contents are the ones Pakku fetched."""
    files = {}
    for project in pack.projects:
        file_info = project.file_on("curseforge")
        if file_info and wanted(pack, project, "curseforge"):
            path = f"{pack.folder(project.type)}/{file_info['file_name']}"
            source = _fetched(pack, project, file_info)
            files[path] = ClientFile(file_hash(source, "sha1"), partial(place, source))
    return files


def _fetched(pack: Pack, project: Project, file_info: dict[str, Any]) -> Path:
    """Pakku can save a file under the name that it has on the other platform."""
    folder, sha1 = pack.dir / pack.folder(project.type), (file_info.get("hashes") or {}).get("sha1")
    same = [file for file in project.files if sha1 and (file.get("hashes") or {}).get("sha1") == sha1]
    path = next((folder / f["file_name"] for f in (file_info, *same) if (folder / f["file_name"]).is_file()), None)
    if path is None:
        raise SetupError(f"{file_info['file_name']} is not downloaded. Run: just check {pack.slug}")
    return path


def _bundled(archive: zipfile.ZipFile, prefix: str) -> dict[str, ClientFile]:
    files = {}
    for item in archive.infolist():
        if not item.is_dir() and item.filename.startswith(prefix):
            sha1 = hashlib.sha1(archive.read(item)).hexdigest()
            files[item.filename.removeprefix(prefix)] = ClientFile(sha1, partial(unpack, archive, item))
    return files


def add_client_profile(pack: Pack, name: str, folder: Path) -> None:
    """Installs the game if needed, and registers this folder as a profile that HeadlessMC can launch."""
    versions = CACHE / "headlessmc" / "minecraft" / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    with (CACHE / ".client.lock").open("w") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        remove_broken_version(versions, pack.mc_version)
        hmc("profile", "add", "-f", "-n", name, "-d", str(folder), pack.loader[0], pack.mc_version, pack.loader_build)


def remove_broken_version(versions: Path, mc_version: str) -> None:
    """Removes a game jar that an interrupted download left incomplete, so that it is installed again.

    HeadlessMC accepts any jar that exists, and hides that NeoForge then cannot install on top of it.
    """
    folder = versions / mc_version
    jar = folder / f"{mc_version}.jar"
    if not jar.is_file():
        return
    with contextlib.suppress(OSError, ValueError, KeyError):
        manifest = json.loads((folder / f"{mc_version}.json").read_text())
        if file_hash(jar, "sha1") == manifest["downloads"]["client"]["sha1"]:
            return
    say(f"The Minecraft {mc_version} download is incomplete. Installing it again...")
    for path in versions.glob("*/*.json"):
        with contextlib.suppress(OSError, ValueError):
            if json.loads(path.read_text()).get("inheritsFrom") == mc_version:
                shutil.rmtree(path.parent)
    shutil.rmtree(folder)
