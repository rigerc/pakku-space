"""Starts Minecraft servers and clients as child processes and always stops them again."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import time
from pathlib import Path
from types import TracebackType
from typing import Self

from .core import CheckFailed, Pack, check, tail
from .instance import java_home
from .jvm import SERVER_FILE, SERVER_MEMORY, read_options, require_free_memory, write_options

_running: set[subprocess.Popen[bytes]] = set()


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        # Connections of a server that just stopped linger, but do not keep the next one from starting.
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def cpu_seconds(process: int) -> float:
    """The CPU time that all threads of a process used so far."""
    # The name before it is in parentheses, and can have spaces.
    fields = Path(f"/proc/{process}/stat").read_text().rpartition(")")[2].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def kill_all() -> None:
    """Last resort, for anything still running when the command ends."""
    for process in list(_running):
        _signal(process, signal.SIGKILL)


def _signal(process: subprocess.Popen[bytes], number: int) -> None:
    try:
        os.killpg(process.pid, number)
    except ProcessLookupError:
        _running.discard(process)


BAD_DATA = "Failed to load datapacks, can't proceed with server load"


class Game:
    """A game process that writes to a log file and reads commands from stdin."""

    def __init__(self, command: list[str], folder: Path, log: Path, env: dict[str, str]) -> None:
        self.command = command
        self.folder = folder
        self.log = log
        self.env = env
        self._process: subprocess.Popen[bytes] | None = None

    @property
    def process(self) -> subprocess.Popen[bytes]:
        assert self._process is not None, "used outside its with block"
        return self._process

    def __enter__(self) -> Self:
        self.log.parent.mkdir(parents=True, exist_ok=True)
        with self.log.open("wb") as out:
            # A process group of its own, so stopping it also stops what it started.
            self._process = subprocess.Popen(
                self.command,
                cwd=self.folder,
                env={**os.environ, **self.env},
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        _running.add(self._process)
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        if self.process.poll() is None:
            self.ask_to_stop()
            self._end(20)
        # The group can outlive its first process, for example the game after its launcher.
        _signal(self.process, signal.SIGKILL)
        _running.discard(self.process)

    def ask_to_stop(self) -> None:
        _signal(self.process, signal.SIGTERM)

    def _end(self, grace: float) -> None:
        try:
            self.process.wait(grace)
        except subprocess.TimeoutExpired:
            _signal(self.process, signal.SIGKILL)
            self.process.wait(30)

    def send(self, line: str) -> None:
        stdin = self.process.stdin
        assert stdin is not None
        try:
            stdin.write(f"{line}\n".encode())
            stdin.flush()
        except OSError as error:
            raise CheckFailed(f"The game no longer reads commands.\n{tail(self.log)}") from error

    def text(self) -> str:
        return self.log.read_text(errors="replace")

    def wait_for(self, words: str, timeout: float, what: str, start: int = 0, every: float = 0.25) -> None:
        """Waits until the log contains these words after position start."""
        deadline = time.monotonic() + timeout
        while words not in (text := self.text()[start:]):
            # The mods can keep a server running that has given up.
            check(BAD_DATA not in text, f"{what}: Minecraft cannot load its data packs.\n{tail(self.log)}")
            exited = self.process.poll()
            check(exited is None, f"{what}: the game exited with code {exited}.\n{tail(self.log)}")
            check(time.monotonic() < deadline, f"{what}: nothing after {timeout:.0f} s.\n{tail(self.log)}")
            time.sleep(every)

    def wait_for_exit(self, timeout: float, what: str) -> int:
        try:
            return self.process.wait(timeout)
        except subprocess.TimeoutExpired:
            raise CheckFailed(f"{what}: still running after {timeout:.0f} s.\n{tail(self.log)}") from None

    def require_no_crash(self) -> None:
        reports = sorted((self.folder / "crash-reports").glob("*.txt"))
        check(not reports, f"Crash report: {reports[-1] if reports else ''}\n{tail(self.log)}")


class Server(Game):
    def __init__(self, pack: Pack, folder: Path, log: Path) -> None:
        java = java_home(pack)
        self.jvm = read_options(folder / SERVER_FILE, SERVER_MEMORY)
        require_free_memory(self.jvm)
        if (folder / "run.sh").is_file():
            write_options(folder / SERVER_FILE, self.jvm)
            command = ["sh", "run.sh", "nogui"]
        else:
            jars = sorted(folder.glob("*.jar"))
            check(len(jars) == 1, f"Cannot tell which jar starts the server: {[jar.name for jar in jars]}")
            command = [str(java / "bin" / "java"), *self.jvm, "-jar", jars[0].name, "nogui"]
        path = f"{java / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}"
        super().__init__(command, folder, log, {"JAVA_HOME": str(java), "PATH": path, "TERM": "dumb"})

    def ask_to_stop(self) -> None:
        try:
            self.send("stop")
        except CheckFailed:
            super().ask_to_stop()

    def wait_until_ready(self) -> float:
        started = time.monotonic()
        self.wait_for("Done (", 300, "Server start")
        return time.monotonic() - started

    def run(self, command: str, reply: str, timeout: float = 20, every: float = 0.25) -> None:
        """Runs a console command and waits for its reply."""
        start = len(self.text())
        self.send(command)
        self.wait_for(reply, timeout, f"Command '{command}'", start, every)

    def stop(self) -> None:
        """Stops with the console command and requires a clean exit."""
        self.send("stop")
        code = self.wait_for_exit(120, "Server stop")
        check(code == 0, f"The server exited with code {code} after 'stop'.\n{tail(self.log)}")
        self.require_no_crash()
