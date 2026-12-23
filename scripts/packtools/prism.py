"""Imports a pack into Prism Launcher as players would, and launches it there."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path

from .build import archive_path, static
from .clients import only_client
from .core import Pack, SetupError, check, place, say

# Overrides for a Prism that is not found, or that keeps its data elsewhere.
BIN = "PRISM_BIN"
DATA = "PRISM_DIR"

# Prism passes the request to a copy that is already open and exits. Otherwise it stays open.
START_SECONDS = 5.0


def import_pack(pack: Pack) -> None:
    """Exports the pack and opens it in Prism, which then asks what to do with it."""
    if "modrinth" not in pack.platforms:
        raise SetupError(f"{pack.slug} has no Modrinth export, which 'just prism' needs.")
    command = prism_command()
    existing = find_instance(pack.slug)
    static(pack)
    # Prism finds the instance to update by the file name, so it must not contain the version.
    file = pack.run_dir("prism", f"{pack.slug}.mrpack")
    place(archive_path(pack, "modrinth"), file)
    _start([*command, "--import", str(file)])
    if existing:
        say(
            f"In Prism: click OK, then 'Update existing instance'. This replaces the pack's files in '{existing.name}'."
        )
    else:
        say(f"In Prism: click OK, and keep the name '{pack.slug}' so that later imports update this instance.")


def launch(pack: Pack) -> None:
    command = prism_command()
    instance = find_instance(pack.slug)
    if instance is None:
        raise SetupError(f"{pack.slug} is not in Prism yet. Run: just prism {pack.slug}")
    with only_client():
        _start([*command, "--launch", instance.name])
    say(f"Launching '{instance.name}' in Prism, as it was last imported. To update it: just prism {pack.slug}")


def prism_command() -> list[str]:
    command = shlex.split(os.environ.get(BIN, ""))
    if not command:
        installed = shutil.which("prismlauncher")
        images = sorted(
            (Path.home() / "Applications").glob("PrismLauncher*.AppImage"), key=lambda path: path.stat().st_mtime
        )
        if not installed and not images:
            raise SetupError(f"Prism Launcher was not found. Set {BIN} to its command.")
        command = [installed or str(images[-1])]
    if os.environ.get(DATA):
        command += ["--dir", str(_data_folder())]
    return command


def find_instance(slug: str) -> Path | None:
    """The instance made from this pack, also if it was renamed in Prism since."""
    folders = [path.parent for root in _instance_roots() for path in sorted(root.glob("*/instance.cfg"))]
    found = [folder for folder in folders if _settings(folder / "instance.cfg").get("ManagedPackName") == slug]
    if len(found) > 1:
        names = ", ".join(f"'{folder.name}'" for folder in found)
        raise SetupError(f"Prism has several instances of {slug}: {names}. Delete the ones you do not need in Prism.")
    if not found and any(folder.name == slug for folder in folders):
        # Prism also matches on the folder name, and would offer to overwrite this one.
        raise SetupError(f"Prism has another instance in a folder named '{slug}'. Rename that folder first.")
    return found[0] if found else None


def _data_folder() -> Path:
    if os.environ.get(DATA):
        return Path(os.environ[DATA]).expanduser().resolve()
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "PrismLauncher"


def _instance_roots() -> list[Path]:
    data = _data_folder()
    settings = _settings(data / "prismlauncher.cfg")
    more = settings.get("AdditionalInstanceDirs") or "[]"
    try:
        # A list with entries is written as a quoted string that holds JSON.
        parsed = json.loads(more)
        extra = json.loads(parsed) if isinstance(parsed, str) else parsed
    except ValueError as error:
        raise SetupError(f"Cannot read AdditionalInstanceDirs in {data / 'prismlauncher.cfg'}: {error}") from error
    # Joining an absolute path replaces the data folder.
    return [data / folder for folder in dict.fromkeys([settings.get("InstanceDir") or "instances", *extra])]


def _settings(file: Path) -> dict[str, str]:
    if not file.is_file():
        return {}
    lines = file.read_text(errors="replace").splitlines()
    return {
        key.strip(): value.strip() for key, separator, value in (line.partition("=") for line in lines) if separator
    }


def _start(command: list[str]) -> None:
    """Starts Prism on its own: it and the game stay open when this command ends."""
    try:
        child = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as error:
        raise SetupError(f"Cannot start Prism Launcher: {error}") from error
    try:
        code = child.wait(START_SECONDS)
    except subprocess.TimeoutExpired:
        return
    check(code == 0, f"Prism Launcher stopped with exit code {code}: {shlex.join(command)}")
