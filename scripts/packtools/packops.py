"""Finds the local Packops build and calls its tools on a running server."""

from __future__ import annotations

import http.client
import json
import os
import re
import tomllib
from pathlib import Path
from typing import Any

from .core import CheckFailed, Pack, SetupError, check, file_hash, say
from .process import free_port, is_free

SUPPORTED = ("1.21.1", "neoforge")
SOURCES = ("src/main", "build.gradle", "gradle.properties")
# Also in .agnostic-ai/mcps/packops.yaml. Not Packops's default of 8765, which a game being played may use:
# agents would then edit quests there.
INSPECT_PORT = 8766
CONFIG = Path("config/packops-common.toml")


def supports(pack: Pack) -> bool:
    return (pack.mc_version, pack.loader[0]) == SUPPORTED


def latest_jar() -> Path:
    """The newest local build. It is never pinned; reports record which one was used."""
    project = Path(os.environ.get("PACKOPS_DIR") or Path.home() / ".t3/projects/packops") / "packops-mod"
    # Only the plain jar: not -sources, -javadoc or similar.
    jars = [j for j in (project / "build/libs").glob("packops-*.jar") if re.fullmatch(r"packops-\d[\d.]*\.jar", j.name)]
    if not jars:
        raise SetupError(f"No Packops jar in {project / 'build/libs'}. Build Packops, or set PACKOPS_DIR.")
    jar = max(jars, key=lambda path: path.stat().st_mtime)
    if _newest_source(project) > jar.stat().st_mtime:
        say(f"Warning: Packops's source is newer than {jar.name}. Build Packops to test your latest changes.")
    return jar


def _newest_source(project: Path) -> float:
    roots = [project / name for name in SOURCES]
    files = [p for root in roots for p in ([root] if root.is_file() else root.rglob("*")) if p.is_file()]
    return max((p.stat().st_mtime for p in files), default=0.0)


def describe(jar: Path) -> dict[str, str]:
    return {"file": jar.name, "sha256": file_hash(jar, "sha256")}


def configure(folder: Path, port: int, questpack: str = "") -> str:
    """Writes Packops's config for this game. Returns the log line that says it is ready."""
    path = folder / CONFIG
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'[mcp]\nenabled = true\nbind = "127.0.0.1"\nport = {port}\n\n[boundless]\npackId = "{questpack}"\n'
    )
    return f"Packops MCP server listening at http://127.0.0.1:{port}/mcp"


def configured_port(folder: Path) -> int | None:
    path = folder / CONFIG
    return tomllib.loads(path.read_text())["mcp"]["port"] if path.is_file() else None


def remove_config(folder: Path) -> None:
    """For a game without Packops, so that nothing looks for it there."""
    (folder / CONFIG).unlink(missing_ok=True)


def inspect_port() -> int:
    """The port agents have in their MCP config, or any free one if another server has it."""
    wanted = os.environ.get("PACKOPS_PORT") or str(INSPECT_PORT)
    if not re.fullmatch(r"\d{1,5}", wanted) or not 0 < int(wanted) < 65536:
        raise SetupError(f"PACKOPS_PORT must be a port number, not '{wanted}'.")
    if is_free(int(wanted)):
        return int(wanted)
    say(f"Warning: port {wanted} is in use, so the packops MCP tools of agents do not reach this server.")
    say("Use bin/packops for it instead.")
    return free_port()


class Client:
    def __init__(self, port: int) -> None:
        self.port = port

    def start(self, method: str, params: dict[str, Any], timeout: float) -> http.client.HTTPConnection:
        """Sends a request without waiting for the answer. finish() reads it."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        try:
            connection.request("POST", "/mcp", body, {"Content-Type": "application/json"})
        except OSError as error:
            raise CheckFailed(f"Packops does not answer on port {self.port}: {error}") from error
        return connection

    def finish(self, connection: http.client.HTTPConnection, method: str) -> dict[str, Any]:
        try:
            response = json.load(connection.getresponse())
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise CheckFailed(f"Packops {method} failed: {error}") from error
        finally:
            connection.close()
        check("result" in response, f"Packops {method} returned an error: {json.dumps(response.get('error'))}")
        return response["result"]

    def tools(self) -> list[dict[str, Any]]:
        return self.finish(self.start("tools/list", {}, 30), "tools/list")["tools"]

    def skill(self, name: str) -> str:
        """A guide for agents that the running Packops ships."""
        result = self.finish(self.start("resources/read", {"uri": f"skill://{name}/SKILL.md"}, 30), "resources/read")
        return "\n".join(part["text"] for part in result["contents"])

    def begin(self, tool: str, timeout: float = 120, **arguments: Any) -> http.client.HTTPConnection:
        return self.start("tools/call", {"name": tool, "arguments": arguments}, timeout)

    def end(self, connection: http.client.HTTPConnection, tool: str) -> dict[str, Any]:
        result = self.finish(connection, tool)
        content = result.get("structuredContent") or {}
        failed = result.get("isError") or content.get("success") is False
        check(not failed, f"{tool} failed: {json.dumps(content or result, indent=2, ensure_ascii=False)}")
        return content.get("data", content)

    def call(self, tool: str, timeout: float = 120, **arguments: Any) -> dict[str, Any]:
        return self.end(self.begin(tool, timeout, **arguments), tool)
