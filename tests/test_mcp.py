from __future__ import annotations

import sys
from pathlib import Path

import pytest

from packtools.core import CheckFailed
from packtools.mcp import Session

# Answers like headlessmc-mcp, with the installer's lines and progress messages in between.
SERVER = """
import json, sys
for line in sys.stdin:
    message = json.loads(line)
    if "id" not in message:
        continue
    print("  Processing library\\nnull\\n12")
    print(json.dumps({"method": "notifications/progress", "params": {}}))
    arguments = message["params"].get("arguments", {})
    if arguments.get("command") == "crash":
        sys.exit("out of memory")
    if arguments.get("command") == "hang":
        continue
    text = f"ran {arguments.get('command')}\\n[exit code {1 if arguments.get('command') == 'wrong' else 0}]"
    result = {"content": [{"type": "text", "text": text}], "isError": arguments.get("command") == "refused"}
    print(json.dumps({"id": message["id"], "result": {**result, "tools": [{"name": "hmc"}]}}), flush=True)
"""


def session(tmp_path: Path) -> Session:
    return Session([sys.executable, "-c", SERVER], tmp_path / "mcp.log")


def test_reads_answers_between_other_output(tmp_path: Path) -> None:
    with session(tmp_path) as running:
        assert running.tools() == ["hmc"]
        assert running.hmc("profile list").startswith("ran profile list")


def test_failures_are_reported(tmp_path: Path) -> None:
    with session(tmp_path) as running:
        with pytest.raises(CheckFailed, match="hmc failed: ran refused"):
            running.hmc("refused")
        with pytest.raises(CheckFailed, match="HeadlessMC failed: wrong"):
            running.hmc("wrong")
        with pytest.raises(CheckFailed, match="did not answer"):
            running.call("hmc", 0.2, command="hang")
        assert running.hmc("still works")
        with pytest.raises(CheckFailed, match=r"(?s)stopped.*out of memory"):
            running.hmc("crash")
