"""Checks a game that headlessmc-mcp starts, and then becomes that game. See bin/guard/bin/java."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .clients import CLIENT_ARGUMENTS, only_client, require_unused
from .core import SetupError
from .instance import MARKER
from .jvm import CLIENT_FILE, CLIENT_MEMORY, SERVER_FILE, read_options, require_free_memory


def start(java: str, arguments: list[str]) -> None:
    """Only returns by raising an error: the game takes over this process, so headlessmc-mcp can stop it."""
    folder = Path.cwd()
    if not (folder / MARKER).is_file():
        raise SetupError(f"{folder} is not a prepared pack. Run: just prepare <slug>")
    # headlessmc-mcp calls a server stopped while it still saves, which can take ten seconds or more.
    require_unused(folder)
    if CLIENT_ARGUMENTS.isdisjoint(arguments):
        # run.sh passes this file itself, and `just prepare` already applied PACK_SERVER_MEMORY to it.
        require_free_memory(read_options(folder / SERVER_FILE, ""))
        os.execv(java, [java, *arguments])
    with only_client() as lock:
        # First, so that options given to launch_client win.
        arguments = [*read_options(folder / CLIENT_FILE, CLIENT_MEMORY), *arguments]
        require_free_memory(arguments)
        # The game inherits the lock, so the place for a client is free again exactly when the game ends.
        os.set_inheritable(lock.fileno(), True)
        os.execv(java, [java, *arguments])


if __name__ == "__main__":
    try:
        start(sys.argv[1], sys.argv[2:])
    except SetupError as error:
        sys.exit(f"Refused: {error}")
