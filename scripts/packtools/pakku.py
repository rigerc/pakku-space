"""bin/pakku: runs Pakku on a pack, shows what it changed, and fails if a change did not happen."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Sequence
from typing import Any

from . import core
from .busy import hold, state_dir
from .core import CheckFailed, Project, check_slug, say

LOCK_FILE = "pakku-lock.json"
FILES = (LOCK_FILE, "pakku.json")

# These only look, so they need not wait for another command.
READS = {"ls", "status", "insp", "diff", "credentials"}
# Without a change, these did not do what they were asked to. Pakku exits with 0 then.
MUST_CHANGE = {"add", "rm", "link"}

Files = dict[str, bytes]


def run(slug: str, arguments: Sequence[str]) -> int:
    check_slug(slug)
    command = next((argument for argument in arguments if not argument.startswith("-")), "")
    if not command or command in READS or not {"-h", "--help"}.isdisjoint(arguments):
        return _pakku(slug, arguments)
    with hold(slug):
        before = _read(slug)
        try:
            code = _pakku(slug, arguments)
        finally:
            # Also after Ctrl-C, when Pakku may have written one of the files.
            after = _read(slug)
            if after != before:
                _back_up(slug, before)
        if after != before:
            for line in changes(before, after):
                say(line)
            say(f"To undo this: cp {_backup(slug)}/*.json packs/{slug}/")
        elif code == 0 and command in MUST_CHANGE:
            raise CheckFailed(
                f"'pakku {command}' changed nothing. If Pakku asked a question above: it got no answer, because "
                f"nobody can type one here. Repeat it as 'bin/pakku {slug} -y {command} ...', which says yes to all, "
                "and read the list of changes."
            )
        elif command == "update":
            say("Nothing changed.")
        return code


def changes(before: Files, after: Files) -> list[str]:
    """What is different, one line for each project."""
    old, new = _parse(before, LOCK_FILE), _parse(after, LOCK_FILE)
    platforms = ["curseforge", "modrinth"] if new.get("target") == "multiplatform" else []
    old_projects, new_projects = _projects(old), _projects(new)
    lines = [f"  - removed {project.name}" for key, project in old_projects.items() if key not in new_projects]
    for key, project in new_projects.items():
        previous = old_projects.get(key)
        if previous is None:
            lines.append(f"  + added {project.name}: {_files(project, platforms)}")
        elif project.raw != previous.raw:
            lines.append(f"  * changed {project.name}: {_difference(previous, project)}")
    lines += [f"  * {LOCK_FILE}: {key} changed" for key in _changed_keys(old, new) if key != "projects"]
    config = _parse(before, "pakku.json"), _parse(after, "pakku.json")
    lines += [f"  * pakku.json: {key} changed" for key in _changed_keys(*config)]
    return lines


def _projects(lock: dict[str, Any]) -> dict[str, Project]:
    return {raw["pakku_id"]: Project(raw, {}) for raw in lock.get("projects", [])}


def _files(project: Project, platforms: list[str]) -> str:
    found = ", ".join(f"{file['file_name']} from {file['type']}" for file in project.files) or "no file"
    missing = [platform for platform in platforms if not project.file_on(platform)]
    return found + (f" (NOT on {' or '.join(missing)})" if missing else "")


def _difference(old: Project, new: Project) -> str:
    parts = []
    for platform in sorted({file["type"] for file in [*old.files, *new.files]}):
        names = [(file or {}).get("file_name", "no file") for file in (old.file_on(platform), new.file_on(platform))]
        if names[0] != names[1]:
            parts.append(f"{platform} {names[0]} -> {names[1]}")
    return ", ".join(parts) or f"its {', '.join(_changed_keys(old.raw, new.raw))}"


def _changed_keys(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    return [key for key in dict.fromkeys([*old, *new]) if old.get(key) != new.get(key)]


def _parse(files: Files, name: str) -> dict[str, Any]:
    try:
        return json.loads(files.get(name) or b"{}")
    except ValueError as error:
        raise CheckFailed(f"Pakku left a broken {name}: {error}") from error


def _read(slug: str) -> Files:
    folder = core.PACKS / slug
    return {name: (folder / name).read_bytes() for name in FILES if (folder / name).is_file()}


def _backup(slug: str) -> str:
    return os.path.relpath(state_dir(slug) / "undo", core.PACKS.parent)


def _back_up(slug: str, files: Files) -> None:
    folder = state_dir(slug) / "undo"
    folder.mkdir(exist_ok=True)
    for name in FILES:
        (folder / name).unlink(missing_ok=True)
    for name, content in files.items():
        (folder / name).write_bytes(content)


def _pakku(slug: str, arguments: Sequence[str]) -> int:
    # Only a person at a terminal can answer. Anything else that is piped in would answer the wrong question.
    stdin = None if sys.stdin.isatty() else subprocess.DEVNULL
    command = [str(core.ROOT / "bin" / "pakku"), slug, *arguments]
    return subprocess.run(command, stdin=stdin, env={**os.environ, core.DIRECT: "1"}, check=False).returncode
