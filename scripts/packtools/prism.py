"""Imports a pack into Prism Launcher as players would, and launches it there."""

from __future__ import annotations

import contextlib
import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path

from .build import archive_path, static
from .clients import only_client
from .core import Pack, SetupError, check, place, say
from .jvm import CLIENT_FILE, CLIENT_MEMORY, heap_mb, read_options

# Overrides for a Prism that is not found, or that keeps its data elsewhere.
BIN = "PRISM_BIN"
DATA = "PRISM_DIR"

# Prism passes the request to a copy that is already open and exits. Otherwise it stays open.
START_SECONDS = 5.0

# Prism's own default for the memory that the game starts with.
START_MB = 512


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
    options = read_options(pack.dir / CLIENT_FILE, CLIENT_MEMORY)
    with only_client():
        if _apply_options(instance / "instance.cfg", options):
            say(f"Set the memory and Java options of '{instance.name}' to those in {CLIENT_FILE}.")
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


def prism_is_open(processes: Path = Path("/proc")) -> bool:
    for process in processes.glob("[0-9]*"):
        # A process can end while it is read.
        with contextlib.suppress(OSError):
            if (process / "comm").read_text().strip() == "prismlauncher":
                return True
    return False


def _apply_options(file: Path, options: list[str]) -> bool:
    """Puts the pack's Java options in the instance, as an .mrpack cannot hold them. False if they were there."""
    limit = heap_mb(options)
    start = heap_mb(options, "-Xms") if any(option.startswith("-Xms") for option in options) else START_MB
    # Prism adds its own memory options after the others, so these only count as its memory settings.
    others = [option for option in options if not option.startswith(("-Xmx", "-Xms"))]
    wanted = {
        "OverrideJavaArgs": "true",
        "JvmArgs": _ini_value(shlex.join(others)),
        "OverrideMemory": "true",
        "MaxMemAlloc": str(limit),
        # Prism swaps the two if the start size is the larger one.
        "MinMemAlloc": str(min(start, limit)),
    }
    lines = file.read_text().splitlines()
    if "[General]" not in lines:
        raise SetupError(f"Cannot change {file}: it has no [General] section.")
    first = lines.index("[General]") + 1
    end = next((index for index in range(first, len(lines)) if lines[index].startswith("[")), len(lines))
    if {f"{key}={value}" for key, value in wanted.items()} <= set(lines[first:end]):
        return False
    if prism_is_open():
        raise SetupError(
            f"The Java options in Prism differ from the pack's {CLIENT_FILE}, and an open Prism would undo the change. "
            "Close Prism and run this again."
        )
    kept = [line for line in lines[first:end] if line.partition("=")[0].strip() not in wanted]
    added = [f"{key}={value}" for key, value in wanted.items()]
    # Replaced in one step, so that an interruption cannot leave Prism with half a file.
    new = file.with_name(f"{file.name}.new")
    new.write_text("\n".join([*lines[:first], *added, *kept, *lines[end:]]) + "\n")
    new.replace(file)
    return True


def _ini_value(text: str) -> str:
    """Written the way Prism does, so that an unchanged value compares equal."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"' if any(character in text for character in ";,=") else escaped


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
