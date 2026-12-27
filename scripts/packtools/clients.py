"""Keeps a second game client from starting while one is already running, from any launcher."""

from __future__ import annotations

import contextlib
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import IO

from .core import CACHE, SetupError
from .instance import locked

# Every launcher gives the client one of these. Prism sends the other arguments through stdin.
CLIENT_ARGUMENTS = {"--assetIndex", "org.prismlauncher.EntryPoint", "org.multimc.EntryPoint"}


def running_clients(processes: Path = Path("/proc")) -> list[str]:
    """The running game clients. Names only their id and folder: their arguments hold the login token."""
    found = []
    for process in processes.glob("[0-9]*"):
        # A process can end while it is read, and those of other users are not readable.
        with contextlib.suppress(OSError):
            arguments = (process / "cmdline").read_bytes().decode(errors="replace").split("\0")
            if Path(arguments[0]).name in ("java", "javaw") and not CLIENT_ARGUMENTS.isdisjoint(arguments):
                found.append(f"process {process.name} in {(process / 'cwd').readlink()}")
    return sorted(found)


def game_in(folder: Path, processes: Path = Path("/proc")) -> bool:
    """True if a client or server runs in this folder."""
    return game_pid(folder, processes) is not None


def game_pid(folder: Path, processes: Path = Path("/proc")) -> int | None:
    """The process of the client or server that runs in this folder."""
    for process in processes.glob("[0-9]*"):
        with contextlib.suppress(OSError):
            name = Path((process / "cmdline").read_bytes().decode(errors="replace").split("\0")[0]).name
            if name in ("java", "javaw") and (process / "cwd").readlink() == folder:
                return int(process.name)
    return None


def require_unused(folder: Path) -> None:
    if game_in(folder):
        raise SetupError(f"A game is running in {folder}. Stop it first, or wait until it has saved.")


def require_no_client() -> None:
    clients = running_clients()
    if clients:
        raise SetupError(
            f"A Minecraft client is already running: {', '.join(clients)}. "
            "It may be the user's own game, so do not stop it. Wait until it is closed."
        )


@contextlib.contextmanager
def only_client() -> Iterator[IO[str]]:
    """Holds the one place for a client, also while it is still being installed."""
    # In the shared cache, so that it also counts for the other worktrees.
    with locked(
        CACHE / ".playing.lock", "Another command is testing or running a client. Wait until it is done."
    ) as lock:
        require_no_client()
        yield lock


if __name__ == "__main__":
    # For bin/hmc, which can also start a client directly.
    try:
        require_no_client()
    except SetupError as error:
        sys.exit(f"Cannot run: {error}")
