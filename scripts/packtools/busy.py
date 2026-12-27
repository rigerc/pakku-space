"""One command at a time for each pack: for its lock file, its downloads and its exports."""

from __future__ import annotations

import contextlib
import fcntl
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import IO

from . import core
from .core import SetupError, check_slug, say

# Longer than any one command needs: a Pakku command stops after 15 minutes.
WAIT_SECONDS = 1800.0

_held: set[str] = set()


def state_dir(slug: str) -> Path:
    """What these scripts remember about a pack. Not a pack name, so that 'just clean' leaves it alone."""
    folder = core.RUN / ".pakku" / check_slug(slug)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


@contextlib.contextmanager
def hold(slug: str, *, wait: bool = True) -> Iterator[None]:
    """Keeps other commands from using this pack's files. Waits for them first, or fails without wait."""
    if slug in _held:
        yield
        return
    # Opened for appending: a command that has to wait must not empty the file.
    with (state_dir(slug) / "in-use").open("a+") as stream:
        _take(stream, slug, wait)
        _held.add(slug)
        try:
            stream.truncate(0)
            stream.write(" ".join(sys.argv[1:]))
            stream.flush()
            yield
        finally:
            _held.discard(slug)


def _take(stream: IO[str], slug: str, wait: bool) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    told = False
    while True:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            stream.seek(0)
            other = f"Another command is using packs/{slug}: {stream.read() or 'unknown'}."
        if not wait or time.monotonic() > deadline:
            raise SetupError(other)
        if not told:
            say(f"{other} Waiting for it...")
            told = True
        time.sleep(0.2)
