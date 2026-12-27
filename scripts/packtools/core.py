"""Paths, errors, downloads and the pack model shared by every command."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import urllib.request
import uuid
import zipfile
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path, PurePosixPath
from typing import Any


def main_checkout(root: Path) -> Path:
    """The checkout that a Git worktree belongs to, or root itself. bin/ asks Git for the same."""
    link = root / ".git"
    if link.is_file():
        # The file says "gitdir: <main>/.git/worktrees/<name>".
        folder = (root / link.read_text().partition("gitdir:")[2].strip()).resolve()
        if folder.parent.name == "worktrees" and folder.parents[1].name == ".git":
            return folder.parents[2]
    return root


ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "packs"
RUN = ROOT / ".run"
# Finished worlds of just pregen, by pack. Git ignores them.
WORLDS = ROOT / "worlds"
# Worktrees share the downloads, the installed games and the login of the main checkout.
CACHE = main_checkout(ROOT) / ".cache"
PERF = ROOT / ".perf"
TEMPLATE = ROOT / "templates" / "pack"
PINNED_MODS = ROOT / "testing" / "mods.json"

SLUG = re.compile(r"[a-z0-9][a-z0-9-]*")
USER_AGENT = "modpack-workspace"
# Set for bin/pakku by these scripts: run Pakku itself, without the lock and the report of pakku.py.
DIRECT = "PACKTOOLS_DIRECT"

# Pakku's key in pakku.json "paths" and its default folder, for each project type.
TYPE_PATHS = {
    "MOD": ("mods", "mods"),
    "RESOURCE_PACK": ("resource_packs", "resourcepacks"),
    "DATA_PACK": ("data_packs", "datapacks"),
    "WORLD": ("worlds", "saves"),
    "SHADER": ("shader_packs", "shaderpacks"),
}


class SetupError(Exception):
    """The command cannot run: something is missing or has to be changed first."""


class CheckFailed(Exception):
    """A check or test failed."""


class Cancelled(Exception):
    """Ctrl-C or SIGTERM. The signal handler in cli.py raises it."""


def check(condition: object, message: str) -> None:
    if not condition:
        raise CheckFailed(message)


def say(text: str) -> None:
    print(text, flush=True)


def file_hash(path: Path, algorithm: str) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def inside(base: Path, relative: str) -> Path:
    """base/relative, refusing paths from archives and manifests that would leave base."""
    path = PurePosixPath(relative.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or ":" in relative:
        raise CheckFailed(f"Unsafe path in an archive: {relative}")
    return base / path


def download(url: str, algorithm: str, digest: str) -> Path:
    """The file with this hash from .cache/files, downloaded first if needed."""
    target = CACHE / "files" / digest[:2] / digest
    if target.is_file():
        return target
    check(url.startswith("https://"), f"Refusing a download that is not https: {url}")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Several commands may download at once, so each writes a file of its own.
    temporary = target.with_name(f"{digest}.{uuid.uuid4().hex}.part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        try:
            with urllib.request.urlopen(request, timeout=60) as response, temporary.open("wb") as out:
                shutil.copyfileobj(response, out)
        except OSError as error:
            raise CheckFailed(f"Could not download {url}: {error}") from error
        actual = file_hash(temporary, algorithm)
        check(actual == digest, f"{url} has {algorithm} {actual}, expected {digest}.")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def place(source: Path, target: Path) -> None:
    """Copies a file. Not a link: a game that edits its copy must not change the cache."""
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def extract(archive: zipfile.ZipFile, prefix: str, target: Path) -> None:
    """Extracts what is below prefix into target."""
    for item in archive.infolist():
        if item.is_dir() or not item.filename.startswith(prefix):
            continue
        unpack(archive, item, inside(target, item.filename.removeprefix(prefix)))


def unpack(archive: zipfile.ZipFile, item: zipfile.ZipInfo, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with archive.open(item) as stream, destination.open("wb") as out:
        shutil.copyfileobj(stream, out)


def tail(log: Path, lines: int = 40) -> str:
    try:
        text = log.read_text(errors="replace").splitlines()
    except OSError:
        return f"(no log at {log})"
    return "\n".join([f"--- end of {log} ---", *text[-lines:]])


@dataclass(frozen=True)
class Project:
    """One project from pakku-lock.json, with its settings from pakku.json."""

    raw: dict[str, Any]
    config: dict[str, Any]

    @property
    def name(self) -> str:
        names = [*self.raw.get("slug", {}).values(), *self.raw.get("name", {}).values()]
        return names[0] if names else self.raw.get("pakku_id", "?")

    @property
    def type(self) -> str:
        return self.config.get("type") or self.raw["type"]

    @property
    def side(self) -> str:
        return self.config.get("side") or self.raw.get("side") or "BOTH"

    @property
    def exported(self) -> bool:
        return self.config.get("export", self.raw.get("export")) is not False

    @property
    def files(self) -> list[dict[str, Any]]:
        return self.raw.get("files") or []

    @property
    def sha1s(self) -> set[str]:
        return {f["hashes"]["sha1"] for f in self.files if (f.get("hashes") or {}).get("sha1")}

    def file_on(self, platform: str) -> dict[str, Any] | None:
        return next((f for f in self.files if f["type"] == platform), None)


class Pack:
    def __init__(self, slug: str) -> None:
        self.slug = check_slug(slug)
        self.dir = PACKS / slug
        if not (self.dir / "pakku-lock.json").is_file():
            raise SetupError(f"No pack at packs/{slug}. Create one with: just new {slug}")

    @cached_property
    def lock(self) -> dict[str, Any]:
        return json.loads((self.dir / "pakku-lock.json").read_text())

    @cached_property
    def config(self) -> dict[str, Any]:
        return json.loads((self.dir / "pakku.json").read_text())

    def reload(self) -> None:
        """Reads the files again: the command that this one waited for may have changed them."""
        for name in ("lock", "config", "projects"):
            self.__dict__.pop(name, None)

    def write_config(self, config: dict[str, Any]) -> None:
        (self.dir / "pakku.json").write_text(json.dumps(config, indent=4, ensure_ascii=False) + "\n")

    @property
    def version(self) -> str:
        return self.config["version"]

    @property
    def mc_version(self) -> str:
        return self.lock["mc_versions"][0]

    @property
    def loader(self) -> tuple[str, str]:
        loaders = self.lock["loaders"]
        if len(loaders) != 1:
            raise SetupError(f"{self.slug} has {len(loaders)} loaders; the scripts support exactly one.")
        return next(iter(loaders.items()))

    @property
    def loader_build(self) -> str:
        """The build as HeadlessMC names it: NeoForge 21.1.268 for Minecraft 1.21.1 is '268'."""
        name, version = self.loader
        if name == "neoforge":
            for prefix in (self.mc_version, self.mc_version.removeprefix("1.")):
                if version.startswith(f"{prefix}."):
                    return version[len(prefix) + 1 :]
        return version

    @property
    def platforms(self) -> list[str]:
        target = self.lock["target"]
        return ["curseforge", "modrinth"] if target == "multiplatform" else [target]

    @cached_property
    def projects(self) -> list[Project]:
        settings: dict[str, dict[str, Any]] = self.config.get("projects") or {}

        def settings_for(raw: dict[str, Any]) -> dict[str, Any]:
            keys = {raw.get("pakku_id")}
            for field in ("slug", "name", "id"):
                keys |= set(raw.get(field, {}).values())
            return next((value for key, value in settings.items() if key in keys), {})

        return [Project(raw, settings_for(raw)) for raw in self.lock.get("projects", [])]

    def folder(self, project_type: str) -> str:
        key, default = TYPE_PATHS[project_type]
        return (self.config.get("paths") or {}).get(key, default)

    def run_dir(self, *parts: str) -> Path:
        return RUN.joinpath(self.slug, *parts)

    def pakku(self, *arguments: str) -> str:
        """Runs Pakku. It exits with 0 after some failures, so callers also check the result."""
        result = subprocess.run(
            [str(ROOT / "bin" / "pakku"), self.slug, *arguments],
            env={**os.environ, DIRECT: "1"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=900,
            check=False,
        )
        check(result.returncode == 0, f"pakku {' '.join(arguments)} failed:\n{result.stdout}")
        return result.stdout


def check_slug(slug: str) -> str:
    if not SLUG.fullmatch(slug):
        raise SetupError(f"'{slug}' is not a valid pack name: use lowercase letters, digits and dashes.")
    return slug


def _pinned(pack: Pack, name: str) -> dict[str, str] | None:
    return json.loads(PINNED_MODS.read_text()).get(f"{pack.mc_version}-{pack.loader[0]}", {}).get(name)


def pinned_file_name(pack: Pack, name: str) -> str:
    entry = _pinned(pack, name)
    assert entry is not None
    return PurePosixPath(entry["url"]).name


def pinned_mod(pack: Pack, name: str) -> Path | None:
    """A pinned test mod for this pack's Minecraft version and loader, or None if there is none."""
    entry = _pinned(pack, name)
    if entry is None:
        return None
    algorithm = "sha512" if "sha512" in entry else "sha256"
    return download(entry["url"], algorithm, entry[algorithm])
