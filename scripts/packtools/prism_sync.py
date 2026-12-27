"""just prism: writes a pack's exported files into its Prism instance, and keeps what the user changed there.

Prism's own import replaces every file of the pack and asks three questions, so this does not use it.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import shutil
import subprocess
import zipfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .build import archive_path, static
from .busy import hold
from .clients import require_unused
from .core import ROOT, Pack, SetupError, check, inside, place, say
from .instance import ClientFile, client_files, modrinth_files
from .jvm import CLIENT_FILE, CLIENT_MEMORY, read_options
from .prism import apply_options, find_instance, instance_folder, prism_is_open

# In the instance, next to instance.cfg: the files of the last sync.
STATE = ".packtools-sync.json"
# Where Prism keeps the list of files of a pack that it imported itself.
RECORDS = ("mrpack/modrinth.index.json", "flame/manifest.json")
# Prism's name for a mod or other file that is switched off.
OFF = ".disabled"
KEEP_BACKUPS = 3

# How Prism names the loaders in mmc-pack.json.
LOADERS = {
    "neoforge": "net.neoforged",
    "forge": "net.minecraftforge",
    "fabric": "net.fabricmc.fabric-loader",
    "quilt": "org.quiltmc.quilt-loader",
}
GAME = "net.minecraft"


@dataclass(frozen=True)
class Shipped:
    """A file of the pack. The hash is empty if only its name is known."""

    sha1: str
    project: str | None = None


@dataclass(frozen=True)
class Change:
    path: str
    # The file to write or delete, which differs from path for a mod that is switched off.
    target: str
    kind: str
    # The instance has its own version, which needs a backup.
    yours: bool = False


@dataclass
class Comparison:
    changes: list[Change] = field(default_factory=list)
    # Changed or deleted only in the instance.
    kept: list[str] = field(default_factory=list)
    # Mods and other archives that the user switched off or deleted.
    off: list[str] = field(default_factory=list)

    def of(self, *kinds: str) -> list[Change]:
        return [change for change in self.changes if change.kind in kinds]


def sync(pack: Pack, *, dry_run: bool = False, reset: Iterable[str] = ()) -> None:
    """Checks and exports the pack, and updates its instance, or makes one."""
    existing = find_instance(pack.slug)
    if existing:
        require_unused(game_folder(existing).resolve())
    with hold(pack.slug):
        static(pack)
        with client_files(pack) as files:
            if existing:
                _update(pack, existing, files, dry_run, list(reset))
            elif reset:
                raise SetupError(f"{pack.slug} is not in Prism yet, so there is nothing to reset.")
            else:
                _create(pack, files, dry_run)


def _create(pack: Pack, files: Mapping[str, ClientFile], dry_run: bool) -> None:
    target = instance_folder(pack.slug)
    if target.exists():
        raise SetupError(f"{target} exists, but is not an instance of Prism. Move it away first.")
    if dry_run:
        say(f"[{pack.slug}] would make the instance '{pack.slug}' in Prism, with {len(files)} files.")
        return
    # Prism ignores this folder, so it never shows half an instance.
    folder = target.parent / ".tmp" / f"packtools-{pack.slug}"
    shutil.rmtree(folder, ignore_errors=True)
    try:
        for path, file in files.items():
            file.write(inside(folder / "minecraft", path))
        # The same as for a pack that Prism imported from a file, so that both find the instance.
        settings = {
            "ConfigVersion": "1.3",
            "InstanceType": "OneSix",
            "ManagedPack": "true",
            "ManagedPackName": pack.slug,
            "ManagedPackType": "modrinth",
            "iconKey": "default",
            "name": pack.slug,
        }
        lines = ["[General]", *(f"{key}={value}" for key, value in settings.items())]
        (folder / "instance.cfg").write_text("\n".join(lines) + "\n")
        _finish(pack, folder, shipped_by(pack, files))
        folder.rename(target)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    say(f"[{pack.slug}] made the instance '{pack.slug}' in Prism, with {len(files)} files.")
    say(f"Play it from Prism, or with: just prism-launch {pack.slug}")


def _update(pack: Pack, instance: Path, files: Mapping[str, ClientFile], dry_run: bool, reset: list[str]) -> None:
    game = game_folder(instance)
    new = shipped_by(pack, files)
    result = compare(_last_sync(pack, instance), new, lambda path: _sha1(inside(game, path)), reset)
    # A pack can ship a world, but a played one is the user's.
    worlds = {world.name for world in (game / "saves").glob("*") if world.is_dir()}
    result.changes = [change for change in result.changes if not _in_world(change.path, worlds)]

    if dry_run:
        _list(result)
    else:
        # The export took a while, so a game may have been started meanwhile.
        require_unused(game.resolve())
        backup = _back_up(pack, game, result)
        _apply(game, files, result)
        _finish(pack, instance, new)
        if backup:
            _drop_old_backups(backup.parent)
            say(f"Backup of what was replaced: {_name(backup)}")
    _report(pack, instance, game, new, result, dry_run)


def shipped_by(pack: Pack, files: Mapping[str, ClientFile]) -> dict[str, Shipped]:
    projects = {sha1: project.raw.get("pakku_id") for project in pack.projects for sha1 in project.sha1s}
    return {path: Shipped(file.sha1, projects.get(file.sha1)) for path, file in files.items()}


def compare(
    old: Mapping[str, Shipped], new: Mapping[str, Shipped], sha1_of: Callable[[str], str | None], reset: Iterable[str]
) -> Comparison:
    """What to do with each file, from the last sync, the pack now, and the files in the instance."""
    result = Comparison()
    wanted = [item.strip("/") for item in reset]
    for item in wanted:
        if not any(_is_below(path, item) for path in new):
            raise SetupError(f"The pack ships no file '{item}'. Give a path like config/example.toml, or a folder.")

    # A new version of a mod usually has another file name, so its project tells what it replaces.
    replaced = {file.project: path for path, file in old.items() if file.project and path not in new}

    for path in sorted({*old, *new}):
        before, now = old.get(path), new.get(path)
        target, mine = path, sha1_of(path)
        if mine is None and _is_archive(path) and (sha1 := sha1_of(path + OFF)) is not None:
            target, mine = path + OFF, sha1

        if now is None:
            if mine is not None and before is not None:
                result.changes.append(Change(path, target, "remove", mine != before.sha1))
        elif any(_is_below(path, item) for item in wanted):
            if target != path:
                result.changes.append(Change(path, target, "remove", mine != now.sha1))
                result.changes.append(Change(path, path, "add"))
            elif mine is None:
                result.changes.append(Change(path, path, "add"))
            elif mine != now.sha1:
                result.changes.append(Change(path, path, "update", before is None or mine != before.sha1))
        elif mine is None:
            _compare_missing(result, path, before, now, replaced.get(now.project or ""), sha1_of)
        else:
            if target != path:
                result.off.append(path)
            if mine == now.sha1:
                continue
            if before is not None and before.sha1 == now.sha1:
                result.kept.append(target)
            else:
                result.changes.append(Change(path, target, "update", before is None or mine != before.sha1))
    return result


def _compare_missing(
    result: Comparison,
    path: str,
    before: Shipped | None,
    now: Shipped,
    replaces: str | None,
    sha1_of: Callable[[str], str | None],
) -> None:
    """A file of the pack that is not in the instance: new, or deleted by the user."""
    if before is not None:
        if _is_archive(path):
            result.off.append(path)
        elif before.sha1 == now.sha1:
            result.kept.append(path)
        else:
            result.changes.append(Change(path, path, "add"))
    elif replaces is None or sha1_of(replaces) is not None:
        result.changes.append(Change(path, path, "add"))
    else:
        result.off.append(path)
        if sha1_of(replaces + OFF) is not None:
            result.changes.append(Change(path, path + OFF, "add"))


def _is_archive(path: str) -> bool:
    return path.endswith((".jar", ".zip"))


def _is_below(path: str, item: str) -> bool:
    return path == item or path.startswith(f"{item}/")


def _in_world(path: str, worlds: set[str]) -> bool:
    top, _, rest = path.partition("/")
    return top == "saves" and rest.partition("/")[0] in worlds


# --- the last sync ------------------------------------------------------------------------------


def _last_sync(pack: Pack, instance: Path) -> dict[str, Shipped]:
    """The pack's files as they were last written, by this command or by an import in Prism."""
    file = instance / STATE
    if file.is_file():
        state = json.loads(file.read_text())
        # An import in Prism since then replaced the files.
        if state["record"] == _record(instance):
            return {path: Shipped(*entry) for path, entry in state["files"].items()}
    return _imported(pack, instance)


def _record(instance: Path) -> list[str | None]:
    return [_sha1(instance / name) for name in RECORDS]


def _imported(pack: Pack, instance: Path) -> dict[str, Shipped]:
    index = instance / RECORDS[0]
    if not index.is_file():
        say("There is no record of the pack's last version in Prism, so every file that differs is replaced.")
        return {}
    projects = {project.raw.get("id", {}).get("modrinth"): project.raw.get("pakku_id") for project in pack.projects}
    known = {}
    for entry in json.loads(index.read_text())["files"]:
        match = re.match(r"https://cdn\.modrinth\.com/data/([^/]+)/", entry["downloads"][0])
        known[entry["path"]] = Shipped(entry["hashes"]["sha1"], projects.get(match[1]) if match else None)
    # Prism only keeps the names of the other files. Their contents are in the archive, if it is still there.
    for archive in (pack.run_dir("prism", f"{pack.slug}.mrpack"), archive_path(pack, "modrinth")):
        with contextlib.suppress(OSError, zipfile.BadZipFile), zipfile.ZipFile(archive) as content:
            if content.read("modrinth.index.json") == index.read_bytes():
                return {path: Shipped(file.sha1) for path, file in modrinth_files(content).items()} | known
    say("The archive of the last import is gone, so every config that differs from the pack is replaced.")
    for name in ("overrides", "client-overrides"):
        with contextlib.suppress(FileNotFoundError):
            lines = (index.parent / f"{name}.txt").read_text().splitlines()
            known |= {line: Shipped("") for line in lines if line}
    return known


# --- changing the instance ----------------------------------------------------------------------


def game_folder(instance: Path) -> Path:
    """The same choice as Prism makes."""
    hidden, normal = instance / ".minecraft", instance / "minecraft"
    return hidden if hidden.exists() and not normal.exists() else normal


def _back_up(pack: Pack, game: Path, result: Comparison) -> Path | None:
    """Copies what the user would lose, and the worlds if mods change. None if there is nothing to keep."""
    yours = [change.target for change in result.changes if change.yours]
    mods = any(change.path.startswith("mods/") for change in result.changes)
    worlds = mods and any((game / "saves").glob("*/level.dat"))
    if not yours and not worlds:
        return None
    folder = pack.run_dir("prism-backup", datetime.now().strftime("%Y%m%d-%H%M%S"))
    for path in yours:
        place(inside(game, path), inside(folder, path))
    if worlds:
        folder.mkdir(parents=True, exist_ok=True)
        # Shares the contents until one of them changes, so this takes no space, or fails where that is not possible.
        command = ["cp", "--archive", "--reflink=always", str(game / "saves"), str(folder / "saves")]
        if subprocess.run(command, capture_output=True, check=False).returncode != 0:
            shutil.rmtree(folder / "saves", ignore_errors=True)
            say("Your worlds were not copied: the file system cannot do that without using space.")
            if not yours:
                folder.rmdir()
                return None
    return folder


def _drop_old_backups(folder: Path) -> None:
    backups = sorted(path for path in folder.iterdir() if re.fullmatch(r"\d{8}-\d{6}", path.name))
    for path in backups[:-KEEP_BACKUPS]:
        shutil.rmtree(path)


def _apply(game: Path, files: Mapping[str, ClientFile], result: Comparison) -> None:
    # New files first. If this is interrupted between the two, the old version of a mod is still there,
    # and the next sync does not take it for one that the user deleted.
    for change in result.of("add", "update"):
        target = inside(game, change.target)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Not ending in .jar, so that neither Prism nor the game takes half a file for a mod.
        partial = target.with_name(f"{target.name}.packtools")
        try:
            files[change.path].write(partial)
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
    for change in result.of("remove"):
        target = inside(game, change.target)
        target.unlink(missing_ok=True)
        if target.parent.parent != game:
            # Only works on an empty folder.
            with contextlib.suppress(OSError):
                target.parent.rmdir()


def _finish(pack: Pack, instance: Path, new: Mapping[str, Shipped]) -> None:
    """Sets the versions and Java options, and last of all remembers this sync."""
    if set_versions(instance / "mmc-pack.json", pack.mc_version, pack.loader):
        say(f"Set Minecraft {pack.mc_version} with {' '.join(pack.loader)}.")
    # Prism reads this file again before each launch, but an open settings page would write the old values back.
    if apply_options(instance / "instance.cfg", read_options(pack.dir / CLIENT_FILE, CLIENT_MEMORY), while_open=True):
        say(f"Set the memory and Java options to those in {CLIENT_FILE}.")
        if prism_is_open():
            say("Prism is open. If the game starts with the old memory, restart Prism.")
    if "modrinth" in pack.platforms:
        _write_record(archive_path(pack, "modrinth"), instance / "mrpack")
    state = {"record": _record(instance), "files": {path: [file.sha1, file.project] for path, file in new.items()}}
    _replace(instance / STATE, json.dumps(state))


def _write_record(archive: Path, folder: Path) -> None:
    """What Prism writes after an import, so that importing by hand still removes the right files."""
    folder.mkdir(exist_ok=True)
    with zipfile.ZipFile(archive) as content:
        (folder / "modrinth.index.json").write_bytes(content.read("modrinth.index.json"))
        for name in ("overrides", "client-overrides"):
            paths = [item.filename for item in content.infolist() if not item.is_dir()]
            lines = [path.removeprefix(f"{name}/") + "\n" for path in paths if path.startswith(f"{name}/")]
            (folder / f"{name}.txt").write_text("".join(lines))


def set_versions(file: Path, mc_version: str, loader: tuple[str, str]) -> bool:
    """Sets the versions of the game and the loader. False if they were right."""
    name, version = loader
    if name not in LOADERS:
        raise SetupError(f"Prism does not know the loader {name}.")
    content: dict[str, Any] = json.loads(file.read_text()) if file.is_file() else {"components": [], "formatVersion": 1}
    wanted = {GAME: mc_version, LOADERS[name]: version}
    versions = {component["uid"]: component.get("version") for component in content["components"]}
    if {uid: versions[uid] for uid in (GAME, *LOADERS.values()) if uid in versions} == wanted:
        return False
    # Prism adds what these need, such as LWJGL. What it added for the old versions may not fit.
    kept = [
        component
        for component in content["components"]
        if component["uid"] not in (GAME, *LOADERS.values()) and not component.get("dependencyOnly")
    ]
    game = {"uid": GAME, "version": mc_version, "important": True}
    content["components"] = [game, {"uid": LOADERS[name], "version": version}, *kept]
    _replace(file, json.dumps(content, indent=4) + "\n")
    return True


def _replace(file: Path, text: str) -> None:
    new = file.with_name(f"{file.name}.new")
    new.write_text(text)
    new.replace(file)


def _sha1(path: Path) -> str | None:
    try:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha1").hexdigest()
    except (FileNotFoundError, NotADirectoryError):
        return None
    except IsADirectoryError:
        check(False, f"{path} is a folder, but the pack has a file there.")
        raise


# --- output -------------------------------------------------------------------------------------


def _list(result: Comparison) -> None:
    for change in result.changes:
        say(f"  {change.kind:<6}  {change.target}")
    for path in result.kept:
        say(f"  keep    {path}  (changed only by you)")


def _report(
    pack: Pack, instance: Path, game: Path, new: Mapping[str, Shipped], result: Comparison, dry_run: bool
) -> None:
    replaced = [change.target for change in result.changes if change.yours]
    if replaced:
        say("Changed by you too, and replaced or removed as in the pack:")
        for path in replaced:
            say(f"  {path}")
    if result.off:
        say("Switched off or deleted by you, and left so:")
        for path in result.off:
            say(f"  {path}")
    leaving = {change.target for change in result.of("remove")}
    jars = [f"mods/{jar.name}" for jar in sorted((game / "mods").glob("*.jar"))]
    if own := [path for path in jars if path not in new and path not in leaving]:
        say("Mods that only this instance has:")
        for path in own:
            say(f"  {path}")
    defaults = ("config/defaultoptions/keybindings.txt", "config/defaultoptions/options.txt")
    if any(change.path in defaults for change in result.changes):
        say("The pack's default keys or options changed. This instance keeps its own: they only reach new ones.")

    counts = {kind: len(result.of(kind)) for kind in ("add", "update", "remove")}
    done = "would add {add}, update {update} and remove {remove}" if dry_run else "added {add}, updated {update}, "
    done += "" if dry_run else "removed {remove}"
    kept = f" Kept {len(result.kept)} that only you changed." if result.kept else ""
    end = " Nothing is changed yet." if dry_run else ""
    say(f"[{pack.slug}] '{instance.name}' in Prism: {done.format(**counts)} files.{kept}{end}")


def _name(path: Path) -> Path:
    return path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
