"""Launch tests for the server and the client, and running either by hand."""

from __future__ import annotations

import contextlib
import json
import os
import shlex
import subprocess
import time
from collections.abc import Collection
from pathlib import Path

from .core import ROOT, CheckFailed, Pack, SetupError, check, pinned_mod, say, tail
from .instance import add_client_profile, install_client, install_server, locked
from .jvm import CLIENT_FILE, CLIENT_MEMORY, read_options, require_free_memory
from .process import Game, Server, free_port

TESTS = ("server", "client")
CLOSING_SECONDS = 30.0

# First-run screens and focus rules that would stop an unattended client.
CLIENT_OPTIONS = """\
onboardAccessibility:false
pauseOnLostFocus:false
narrator:0
tutorialStep:none
renderDistance:6
simulationDistance:5
soundCategory_master:0.0
"""

# A small world: this only tests starting. 'just profile' uses a normal one.
SMOKE_WORLD = {
    "online-mode": "false",
    "level-type": "minecraft\\:flat",
    "generate-structures": "false",
    "view-distance": "4",
    "simulation-distance": "4",
    "spawn-protection": "0",
    "max-tick-time": "-1",
}


# Some mods ship their developers' own GameTests. The test mod would run all of them, which can take hours.
NO_GAME_TESTS = "-DMcRuntimeGameTest=false"


class Skipped(Exception):
    """This test cannot run for this pack."""


class Client(Game):
    """The game client in a normal window, with the graphics card, as a player would run it."""

    def __init__(self, pack: Pack, profile: str, folder: Path, log: Path) -> None:
        options = read_options(pack.dir / CLIENT_FILE, CLIENT_MEMORY)
        require_free_memory(options)
        jvm = shlex.join([*options, NO_GAME_TESTS])
        # Offline, so that the test does not need a fresh login.
        super().__init__([str(ROOT / "bin" / "hmc"), "launch", "--offline", "--jvm", jvm, profile], folder, log, {})


def run_tests(pack: Pack, wanted: Collection[str] = TESTS) -> bool:
    """Runs these tests on the exported pack and prints a summary. True if none failed."""
    if "client" in wanted:
        require_display()
    results: dict[str, dict[str, object]] = {}
    logs = pack.run_dir("test", "logs")

    with locked(pack.run_dir("test", ".lock")):
        # One after the other: both at once would need twice the memory.
        for name, action in (("server", launch_server), ("client", launch_client)):
            if name not in wanted:
                continue
            started = time.monotonic()
            outcome, detail = "passed", ""
            try:
                action(pack, logs)
            except Skipped as reason:
                outcome, detail = "skipped", str(reason)
            except CheckFailed as error:
                outcome, detail = "failed", str(error)
            seconds = round(time.monotonic() - started, 1)
            results[name] = {"result": outcome, "seconds": seconds, "detail": detail}
            say(f"[{pack.slug}] {name}: {outcome} ({seconds} s){': ' + detail if detail else ''}")

    passed = all(result["result"] != "failed" for result in results.values())
    report = {"pack": pack.slug, "version": pack.version, "passed": passed, "tests": results}
    logs.parent.mkdir(parents=True, exist_ok=True)
    (logs.parent / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    say(f"[{pack.slug}] {'PASSED' if passed else 'FAILED'}. Logs: {logs.relative_to(ROOT)}")
    return passed


def require_display() -> None:
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise SetupError("The client test opens a game window, and there is no display. Use: --only server")


def launch_server(pack: Pack, logs: Path) -> None:
    """The server starts, answers a command and stops cleanly."""
    folder = pack.run_dir("test", "server")
    install_server(pack, folder, free_port(), SMOKE_WORLD, fresh=True)
    with Server(pack, folder, logs / "server.log") as server:
        server.wait_until_ready()
        server.run("list", "players online")
        server.stop()


def launch_client(pack: Pack, logs: Path) -> None:
    """The client starts, and the test mod creates a world, waits for chunks and quits."""
    mod = pinned_mod(pack, "mc-runtime-test")
    if mod is None:
        raise Skipped(f"testing/mods.json has no mc-runtime-test for {pack.mc_version} {pack.loader[0]}")
    folder = pack.run_dir("test", "client")
    install_client(pack, folder, fresh=True, mods=[mod])
    with (folder / "options.txt").open("a") as options:
        options.write(CLIENT_OPTIONS)
    profile = f"{pack.slug}-test-client"
    add_client_profile(pack, profile, folder)
    with Client(pack, profile, folder, logs / "client.log") as client:
        try:
            client.wait_for("Successfully finished", 420, "Client test")
        except CheckFailed:
            _require_rendering(client)
            raise
        _require_rendering(client)
        check("joined the game" in client.text(), f"The client never entered a world.\n{tail(client.log)}")
        # The test mod blocks the main thread while the world closes. A mod that needs that thread then never
        # finishes, such as Xaero's World Map. That cannot happen when a player quits, so it is no failure.
        with contextlib.suppress(CheckFailed):
            client.wait_for_exit(CLOSING_SECONDS, "Closing the client")
        if client.process.poll() is None:
            say(f"  note: the client did not close within {CLOSING_SECONDS:.0f} s, so the test stopped it.")
        client.require_no_crash()


def _require_rendering(client: Client) -> None:
    check(
        "forcing headless mode" not in client.text(),
        "HeadlessMC turned rendering off because nobody is logged in. Run once: bin/hmc account login",
    )


# --- by hand -------------------------------------------------------------------------------------


def play_server(pack: Pack, port: int) -> int:
    """The server in this terminal. Its world stays between runs."""
    folder = pack.run_dir("server")
    with locked(pack.run_dir(".server.lock")):
        # Offline mode lets the test player join; the server only listens on this computer.
        install_server(pack, folder, port, {"online-mode": "false"}, fresh=False)
        server = Server(pack, folder, folder / "unused.log")
        say(f"Server at 127.0.0.1:{port}. Type 'stop' to end it.")
        return subprocess.run(server.command, cwd=folder, env={**os.environ, **server.env}, check=False).returncode


def play_client(pack: Pack) -> int:
    """The client in a normal window, with the Microsoft account from 'bin/hmc account login'."""
    folder = pack.run_dir("client")
    with locked(pack.run_dir(".client.lock")):
        install_client(pack, folder, fresh=False)
        add_client_profile(pack, f"{pack.slug}-play", folder)
        jvm = shlex.join(read_options(pack.dir / CLIENT_FILE, CLIENT_MEMORY))
        command = [str(ROOT / "bin" / "hmc"), "launch", "--jvm", jvm, f"{pack.slug}-play"]
        code = subprocess.run(command, cwd=folder, check=False).returncode
    if code != 0:
        say("If it asked for an account, log in once with: bin/hmc account login")
    return code
