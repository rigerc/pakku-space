"""Java options for servers and clients: which file they come from, and how much memory they allow."""

from __future__ import annotations

import os
import re
import shlex
from pathlib import Path

from .core import SetupError

DEFAULT_HEAP = "10G"

# In .pakku/server-overrides, so it is part of the server pack. Its run.sh reads it.
SERVER_FILE = "user_jvm_args.txt"
# In the pack folder and in no export: neither platform has a place for it.
CLIENT_FILE = "client_jvm_args.txt"

SERVER_MEMORY = "PACK_SERVER_MEMORY"
CLIENT_MEMORY = "PACK_CLIENT_MEMORY"


def read_options(file: Path, variable: str) -> list[str]:
    """The options in this file. The environment variable replaces its memory settings."""
    try:
        options = shlex.split(file.read_text(), comments=True) if file.is_file() else []
    except ValueError as error:
        raise SetupError(f"Cannot read {file}: {error}") from error
    heap = os.environ.get(variable)
    if heap:
        if not re.fullmatch(r"\d+[MG]", heap, re.IGNORECASE):
            raise SetupError(f"{variable} must look like 1536M or 4G, not '{heap}'.")
        # A start size above the new limit would stop Java from starting.
        options = [option for option in options if not option.startswith(("-Xmx", "-Xms"))]
    if not any(option.startswith("-Xmx") for option in options):
        options.append(f"-Xmx{heap or DEFAULT_HEAP}")
    return options


def write_options(file: Path, options: list[str]) -> None:
    """Writes the options the way Java reads them from a file."""

    def quoted(option: str) -> str:
        if not re.search(r"[\s\"'#\\]", option):
            return option
        return '"' + option.replace("\\", "\\\\").replace('"', '\\"') + '"'

    file.write_text("".join(f"{quoted(option)}\n" for option in options))


def heap_mb(options: list[str], flag: str = "-Xmx") -> int:
    """The memory limit, or the start size with -Xms. Like Java, this takes the last one."""
    limit = [option for option in options if option.startswith(flag)][-1]
    match = re.fullmatch(rf"{flag}(\d+)([kmg])", limit, re.IGNORECASE)
    if match is None:
        raise SetupError(f"Write the memory limit like {flag}10G or {flag}1536M, not '{limit}'.")
    amount, unit = int(match[1]), match[2].lower()
    return {"k": amount // 1024, "m": amount, "g": amount * 1024}[unit]


def require_free_memory(options: list[str]) -> None:
    """Refuses to start a game that could push the computer into swap."""
    needed = heap_mb(options) + 1024
    try:
        lines = Path("/proc/meminfo").read_text().splitlines()
        free = next(int(line.split()[1]) // 1024 for line in lines if line.startswith("MemAvailable:"))
    except (OSError, StopIteration):
        return
    if free < needed:
        raise SetupError(
            f"This may use {needed} MB of memory and only {free} MB is free. Close something, "
            f"or allow less for one run with {SERVER_MEMORY}=4G or {CLIENT_MEMORY}=4G."
        )
