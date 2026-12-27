"""just clean and just remove: deletes what the other commands leave behind and can make again.

Keeps worlds, quest edits, keys, measurements, logins and shared downloads, and names what it leaves for you.
"""

from __future__ import annotations

import contextlib
import shutil
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from . import core
from .build import archive_path
from .busy import hold
from .clients import game_in
from .core import TYPE_PATHS, Pack, SetupError, check, check_slug, say
from .instance import MARKER, locked

# Installed anew by every run, with the lock that the run holds. Results and logs are kept elsewhere.
REBUILT = {
    "test/server": "test/.lock",
    "test/client": "test/.lock",
    "test/join": "test/.lock",
    "profile": ".profile.lock",
    "profile-client": ".profile.lock",
    "profile-spark": ".profile-spark.lock",
}
# What Pakku downloads and makes in a pack. Worlds are not in it: "saves" can hold the user's own.
GENERATED = ("build", *(folder for kind, (_, folder) in TYPE_PATHS.items() if kind != "WORLD"))
PAKKU = (".pakku/parent", ".pakku/remote", ".pakku/shelf")


@dataclass(frozen=True)
class Leftover:
    path: Path
    why: str
    lock: Path | None = None


def clean(slug: str | None, yes: bool) -> None:
    """Lists the leftovers of a pack, or of every pack and removed pack, and deletes them with yes."""
    if slug is not None and not any((p / check_slug(slug)).is_dir() for p in (core.PACKS, core.RUN, core.WORLDS)):
        raise SetupError(f"There is nothing of a pack {slug}.")
    slugs = [slug] if slug else _slugs()
    _delete([leftover for name in slugs for leftover in find(name)], yes, "just clean" + (f" {slug}" if slug else ""))
    for name in slugs:
        for note in kept(name):
            say(f"  kept: {note}")


def remove(slug: str, yes: bool) -> None:
    """Deletes a pack: its files in Git, which stay in the history, and its leftovers."""
    folder = core.PACKS / check_slug(slug)
    if not is_pack(slug):
        raise SetupError(f"There is no pack {slug}. For what a removed pack left behind: just clean {slug}")
    changed = _git("status", "--porcelain", "--untracked-files=all", "--", str(folder))
    if changed:
        raise SetupError(f"packs/{slug} has changes that are not in Git. Commit or undo them first:\n{changed}")
    leftovers = [*find(slug, removed=True)]
    if not yes:
        say(f"Would remove packs/{slug} from Git, as a change for you to commit.")
        _delete(leftovers, False, f"just remove {slug}")
        return
    with hold(slug, wait=False):
        _git("rm", "-r", "--quiet", "--", str(folder))
    _delete(leftovers, True, "")
    for note in kept(slug):
        say(f"  kept: {note}")
    say(f"Removed packs/{slug}. Commit it, and run `just sites` to remove its page from site/.")


def is_pack(slug: str) -> bool:
    return (core.PACKS / slug / "pakku-lock.json").is_file()


def find(slug: str, *, removed: bool | None = None) -> Iterator[Leftover]:
    folder = core.PACKS / slug
    if removed if removed is not None else not is_pack(slug):
        for name in (*GENERATED, *PAKKU):
            if (folder / name).is_dir() and not (folder / name).is_symlink():
                yield Leftover(folder / name, "download or export of a removed pack")
    else:
        pack = Pack(slug)
        if (folder / "build" / ".cache").is_dir():
            yield Leftover(folder / "build" / ".cache", "Pakku's copy of the exports")
        for kind in ("curseforge", "modrinth", "serverpack"):
            current = archive_path(pack, kind)
            for file in sorted(current.parent.glob(f"*{current.suffix}")):
                if file != current:
                    yield Leftover(file, "export of another version")
    for scene in sorted((core.RUN / slug).glob("scene-*")):
        if (scene / MARKER).is_file():
            why = "world of the client profile. The next one can differ, so its baseline needs a new run"
            yield Leftover(scene, why, core.RUN / slug / ".profile.lock")
    for name, lock in REBUILT.items():
        if (core.RUN / slug / name / MARKER).is_file():
            yield Leftover(core.RUN / slug / name, "installed again by every run", core.RUN / slug / lock)


def kept(slug: str) -> Iterator[str]:
    """What only the user can judge."""
    folder = core.PACKS / slug
    if is_pack(slug):
        shelf = folder / ".pakku" / "shelf"
        if shelf.is_dir() and any(shelf.rglob("*.*")):
            yield f"{_name(shelf)} ({_size(shelf)}): files that were in the pack's folders but not in its lock file"
        return
    if folder.is_dir():
        yield f"{_name(folder)} ({_size(folder)}): of a removed pack, but not a download"
    if (core.RUN / slug).is_dir():
        yield f"{_name(core.RUN / slug)} ({_size(core.RUN / slug)}): of a removed pack, can hold worlds and quest edits"
    if (core.WORLDS / slug).is_dir():
        yield f"{_name(core.WORLDS / slug)} ({_size(core.WORLDS / slug)}): worlds made for a removed pack"


def _slugs() -> list[str]:
    places = [
        path
        for place in (core.PACKS, core.RUN, core.WORLDS)
        if place.is_dir()
        for path in place.iterdir()
        if path.is_dir()
    ]
    return sorted({path.name for path in places if core.SLUG.fullmatch(path.name)})


def _delete(leftovers: list[Leftover], yes: bool, command: str) -> None:
    if not leftovers:
        say("Nothing to clean up.")
        return
    total = 0
    for leftover in leftovers:
        size = _bytes(leftover.path)
        line = f"{_text(size):>8}  {_name(leftover.path)}  ({leftover.why})"
        if yes:
            try:
                _delete_one(leftover)
            except SetupError as error:
                say(f"  skipped {_name(leftover.path)}: {error}")
                continue
        total += size
        say(line)
    if yes:
        say(f"Deleted {_text(total)}.")
    else:
        say(f"{_text(total)} in total. Nothing is deleted yet. To delete this: {command} --yes")


def _delete_one(leftover: Leftover) -> None:
    path = leftover.path
    check(path.is_relative_to(core.PACKS) or path.is_relative_to(core.RUN), f"Not a leftover: {path}")
    in_pack = path.relative_to(core.PACKS).parts[0] if path.is_relative_to(core.PACKS) else None
    with (
        locked(leftover.lock) if leftover.lock else contextlib.nullcontext(),
        hold(in_pack, wait=False) if in_pack else contextlib.nullcontext(),
    ):
        if game_in(path):
            raise SetupError("a game is running in it")
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    # Git does not remove the folder of a removed pack while something is in it.
    parent = path.parent
    while parent not in (core.PACKS, core.RUN) and not any(parent.iterdir()):
        parent.rmdir()
        parent = parent.parent


def _git(*arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(core.PACKS.parent), *arguments], capture_output=True, text=True, check=False
    )
    check(result.returncode == 0, f"git {arguments[0]} failed: {result.stderr.strip()}")
    return result.stdout.rstrip()


def _name(path: Path) -> Path:
    root = core.PACKS.parent
    return path.relative_to(root) if path.is_relative_to(root) else path


def _bytes(path: Path) -> int:
    """The size of the files. Deleting can free less, when the file system shares their contents."""
    files = path.rglob("*") if path.is_dir() else [path]
    return sum(file.lstat().st_size for file in files if file.is_symlink() or file.is_file())


def _size(path: Path) -> str:
    return _text(_bytes(path))


def _text(size: int) -> str:
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{size / 1e6:.0f} MB"
