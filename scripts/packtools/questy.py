"""Finds the local Questy build and calls its tools on a running server."""

from __future__ import annotations

import http.client
import json
import os
import re
from pathlib import Path
from typing import Any

from .core import CheckFailed, Pack, SetupError, check, file_hash, say

SUPPORTED = ("1.21.1", "neoforge")
SOURCES = ("src/main", "build.gradle", "gradle.properties")


def supports(pack: Pack) -> bool:
    return (pack.mc_version, pack.loader[0]) == SUPPORTED


def latest_jar() -> Path:
    """The newest local build. It is never pinned; reports record which one was used."""
    project = Path(os.environ.get("QUESTY_DIR") or Path.home() / ".t3/projects/questy") / "questy-mod"
    # Only the plain jar: not -sources, -javadoc or similar.
    jars = [j for j in (project / "build/libs").glob("questy-*.jar") if re.fullmatch(r"questy-\d[\d.]*\.jar", j.name)]
    if not jars:
        raise SetupError(f"No Questy jar in {project / 'build/libs'}. Build Questy, or set QUESTY_DIR.")
    jar = max(jars, key=lambda path: path.stat().st_mtime)
    if _newest_source(project) > jar.stat().st_mtime:
        say(f"Warning: Questy's source is newer than {jar.name}. Build Questy to test your latest changes.")
    return jar


def _newest_source(project: Path) -> float:
    roots = [project / name for name in SOURCES]
    files = [p for root in roots for p in ([root] if root.is_file() else root.rglob("*")) if p.is_file()]
    return max((p.stat().st_mtime for p in files), default=0.0)


def describe(jar: Path) -> dict[str, str]:
    return {"file": jar.name, "sha256": file_hash(jar, "sha256")}


def configure(folder: Path, port: int, questpack: str = "") -> str:
    """Writes Questy's config for this server. Returns the log line that says it is ready."""
    path = folder / "config" / "questy-common.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'[mcp]\nenabled = true\nbind = "127.0.0.1"\nport = {port}\n\n[boundless]\npackId = "{questpack}"\n'
    )
    return f"Questy MCP server listening at http://127.0.0.1:{port}/mcp"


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
            raise CheckFailed(f"Questy does not answer on port {self.port}: {error}") from error
        return connection

    def finish(self, connection: http.client.HTTPConnection, method: str) -> dict[str, Any]:
        try:
            response = json.load(connection.getresponse())
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise CheckFailed(f"Questy {method} failed: {error}") from error
        finally:
            connection.close()
        check("result" in response, f"Questy {method} returned an error: {json.dumps(response.get('error'))}")
        return response["result"]

    def tools(self) -> list[dict[str, Any]]:
        return self.finish(self.start("tools/list", {}, 30), "tools/list")["tools"]

    def skill(self, name: str) -> str:
        """A guide for agents that the running Questy ships."""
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
