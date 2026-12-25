"""Calls the tools of headlessmc-mcp, as an agent does."""

from __future__ import annotations

import contextlib
import json
import queue
import re
import subprocess
import threading
import time
from pathlib import Path
from types import TracebackType
from typing import IO, Any, Self

from .core import ROOT, CheckFailed, check, tail

# Not shared between worktrees: it maps the name of a pack to one folder, which each checkout has for itself.
FILES = ROOT / ".cache" / "headlessmc-mcp"
COMMAND = [str(ROOT / "bin" / "hmc-mcp")]
PROTOCOL = "2025-06-18"


class Session:
    """One headlessmc-mcp process. Games started in it end with it."""

    def __init__(self, command: list[str] = COMMAND, log: Path = FILES / "packtools.log") -> None:
        self.command = command
        self.log = log
        self._messages: queue.SimpleQueue[dict[str, Any] | None] = queue.SimpleQueue()
        self._last_id = 0

    def __enter__(self) -> Self:
        self.log.parent.mkdir(parents=True, exist_ok=True)
        with self.log.open("wb") as errors:
            self._process = subprocess.Popen(
                self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, text=True
            )
        assert self._process.stdout is not None
        threading.Thread(target=self._read, args=(self._process.stdout,), daemon=True).start()
        try:
            client = {"name": "packtools", "version": "1"}
            self._ask("initialize", {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": client}, 30)
            self._send({"method": "notifications/initialized"})
        except BaseException:
            self._close()
            raise
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self._close()

    def tools(self) -> list[str]:
        return [tool["name"] for tool in self._ask("tools/list", {}, 30)["tools"]]

    def call(self, tool: str, timeout: float = 60, **arguments: Any) -> str:
        result = self._ask("tools/call", {"name": tool, "arguments": arguments}, timeout)
        text = "\n".join(part.get("text", "") for part in result.get("content", []))
        check(not result.get("isError"), f"{tool} failed: {text}")
        return text

    def start(self, tool: str, timeoutSeconds: int, **arguments: Any) -> str:
        """Starts a game with launch_client or start_server. Returns its instance id once it is ready."""
        try:
            answer = self.call(tool, timeoutSeconds + 60, timeoutSeconds=timeoutSeconds, **arguments)
        except CheckFailed as error:
            # The reason of a refusal is only in the log of the instance.
            number = re.search(r"instance (\d+)", str(error))
            if number is None:
                raise
            raise CheckFailed(f"{error}\n{self.call('instance_log', instance=number[1], lines=30)}") from error
        number = re.search(r"instance (\d+)", answer)
        check(number is not None, f"{tool} gave no instance: {answer}")
        assert number is not None
        return number[1]

    def hmc(self, command: str, timeout: int = 600) -> str:
        """Runs a HeadlessMC command, which reports a failure only in its text."""
        text = self.call("hmc", timeout + 10, command=command, timeoutSeconds=timeout)
        check("[exit code 0]" in text, f"HeadlessMC failed: {command}\n{text[-3000:]}")
        return text

    def _read(self, output: IO[str]) -> None:
        for line in output:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            # The NeoForge installer writes between the messages, also lines that are valid JSON, such as "null".
            if isinstance(message, dict):
                self._messages.put(message)
        self._messages.put(None)

    def _send(self, message: dict[str, Any]) -> None:
        assert self._process.stdin is not None
        try:
            self._process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
            self._process.stdin.flush()
        except OSError as error:
            raise CheckFailed(f"headlessmc-mcp stopped.\n{tail(self.log)}") from error

    def _ask(self, method: str, params: dict[str, Any], timeout: float) -> dict[str, Any]:
        self._last_id += 1
        self._send({"id": self._last_id, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        while True:
            try:
                message = self._messages.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                raise CheckFailed(f"headlessmc-mcp did not answer {method} within {timeout:.0f} s.") from None
            check(message is not None, f"headlessmc-mcp stopped.\n{tail(self.log)}")
            assert message is not None
            # Skips progress messages and late answers.
            if message.get("id") == self._last_id and "method" not in message:
                check("result" in message, f"headlessmc-mcp refused {method}: {message.get('error')}")
                return message["result"]

    def _close(self) -> None:
        """Lets it stop its games, which save their worlds first."""
        assert self._process.stdin is not None
        with contextlib.suppress(OSError):
            self._process.stdin.close()
        try:
            self._process.wait(60)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()
