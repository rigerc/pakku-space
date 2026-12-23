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

from .core import CheckFailed, Pack, SetupError, check, tail
from .instance import java_home

_running: set[subprocess.Popen[bytes]] = set()


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def memory(name: str, default: str) -> str:
    value = os.environ.get(name) or default
    if value[-1:].upper() not in ("M", "G") or not value[:-1].isdigit():
        raise SetupError(f"{name} must look like 1536M or 4G, not '{value}'.")
    return value


def require_free_memory(heap: str) -> None:
    """Refuses to start a game that would push the computer into swap."""
    needed = int(heap[:-1]) * (1024 if heap[-1].upper() == "G" else 1) + 1024
    try:
        lines = Path("/proc/meminfo").read_text().splitlines()
        free = next(int(line.split()[1]) // 1024 for line in lines if line.startswith("MemAvailable:"))
    except (OSError, StopIteration):
        return
    if free < needed:
        raise SetupError(
            f"This needs about {needed} MB of free memory and only {free} MB is free. Close something, "
            "or set PACK_SERVER_MEMORY / PACK_CLIENT_MEMORY to less."
        )


def kill_all() -> None:
    """Last resort, for anything still running when the command ends."""
    for process in list(_running):
        _signal(process, signal.SIGKILL)


def _signal(process: subprocess.Popen[bytes], number: int) -> None:
    try:
        os.killpg(process.pid, number)
    except ProcessLookupError:
        _running.discard(process)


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
        # The group can outlive its first process, for example Xvfb after a client.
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

    def wait_for(self, words: str, timeout: float, what: str, start: int = 0) -> None:
        """Waits until the log contains these words after position start."""
        deadline = time.monotonic() + timeout
        while words not in self.text()[start:]:
            exited = self.process.poll()
            check(exited is None, f"{what}: the game exited with code {exited}.\n{tail(self.log)}")
            check(time.monotonic() < deadline, f"{what}: nothing after {timeout:.0f} s.\n{tail(self.log)}")
            time.sleep(0.25)

    def wait_for_exit(self, timeout: float, what: str) -> int:
        try:
            return self.process.wait(timeout)
        except subprocess.TimeoutExpired:
            raise CheckFailed(f"{what}: still running after {timeout:.0f} s.\n{tail(self.log)}") from None

    def require_no_crash(self) -> None:
        reports = sorted((self.folder / "crash-reports").glob("*.txt"))
        check(not reports, f"Crash report: {reports[-1] if reports else ''}\n{tail(self.log)}")


class Server(Game):
    def __init__(self, pack: Pack, folder: Path, log: Path, env: dict[str, str] | None = None) -> None:
        java = java_home(pack)
        heap = memory("PACK_SERVER_MEMORY", "3G")
        require_free_memory(heap)
        if (folder / "run.sh").is_file():
            (folder / "user_jvm_args.txt").write_text(f"-Xmx{heap}\n")
            command = ["sh", "run.sh", "nogui"]
        else:
            jars = sorted(folder.glob("*.jar"))
            check(len(jars) == 1, f"Cannot tell which jar starts the server: {[jar.name for jar in jars]}")
            command = [str(java / "bin" / "java"), f"-Xmx{heap}", "-jar", jars[0].name, "nogui"]
        path = f"{java / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}"
        super().__init__(command, folder, log, {"JAVA_HOME": str(java), "PATH": path, "TERM": "dumb", **(env or {})})

    def ask_to_stop(self) -> None:
        try:
            self.send("stop")
        except CheckFailed:
            super().ask_to_stop()

    def wait_until_ready(self) -> float:
        started = time.monotonic()
        self.wait_for("Done (", 300, "Server start")
        return time.monotonic() - started

    def run(self, command: str, reply: str, timeout: float = 20) -> None:
        """Runs a console command and waits for its reply."""
        start = len(self.text())
        self.send(command)
        self.wait_for(reply, timeout, f"Command '{command}'", start)

    def stop(self) -> None:
        """Stops with the console command and requires a clean exit."""
        self.send("stop")
        code = self.wait_for_exit(120, "Server stop")
        check(code == 0, f"The server exited with code {code} after 'stop'.\n{tail(self.log)}")
        self.require_no_crash()
