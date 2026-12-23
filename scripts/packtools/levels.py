"""Test levels 1 to 4, and running the server or client by hand."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from .build import static
from .core import ROOT, CheckFailed, Pack, check, pinned_mod, say, tail
from .instance import add_client_profile, install_client, install_server, locked
from .jvm import CLIENT_FILE, CLIENT_MEMORY, read_options, require_free_memory
from .process import Game, Server, free_port

LEVELS = {1, 2, 3, 4}
Level = Callable[[str, Callable[[], None]], bool]
PLAYER_STAYS = 10.0

# First-run screens and focus rules that would stop an unattended client.
CLIENT_OPTIONS = """\
onboardAccessibility:false
pauseOnLostFocus:false
skipMultiplayerWarning:true
joinedFirstServer:true
narrator:0
tutorialStep:none
renderDistance:6
simulationDistance:5
soundCategory_master:0.0
"""

# A small world: these levels test starting and joining. Level 5 uses a normal one.
SMOKE_WORLD = {
    "online-mode": "false",
    "level-type": "minecraft\\:flat",
    "generate-structures": "false",
    "view-distance": "4",
    "simulation-distance": "4",
    "spawn-protection": "0",
    "max-tick-time": "-1",
}


class Skipped(Exception):
    """This level cannot run for this pack."""


class Client(Game):
    """The game client on a virtual display, with an offline player."""

    def __init__(self, pack: Pack, profile: str, folder: Path, log: Path, *arguments: str) -> None:
        options = read_options(pack.dir / CLIENT_FILE, CLIENT_MEMORY)
        require_free_memory(options)
        jvm = shlex.join([*options, "-Djava.awt.headless=true"])
        screen = "-screen 0 1280x720x24 +extension GLX +render -noreset"
        command = ["xvfb-run", "-a", "-s", screen, str(ROOT / "bin" / "hmc")]
        command += ["launch", "--offline", "--jvm", jvm, *arguments, profile]
        # Software rendering, and never the desktop's own Wayland display.
        env = {
            "WAYLAND_DISPLAY": "",
            "XDG_SESSION_TYPE": "x11",
            "LIBGL_ALWAYS_SOFTWARE": "1",
            "__GLX_VENDOR_LIBRARY_NAME": "mesa",
            "ALSOFT_DRIVERS": "null",
        }
        super().__init__(command, folder, log, env)


def run_levels(pack: Pack, wanted: set[int]) -> bool:
    """Runs these levels in order and prints a summary. True if none failed."""
    results: dict[str, dict[str, object]] = {}
    logs = pack.run_dir("test", "logs")

    def level(name: str, action: Callable[[], None]) -> bool:
        started = time.monotonic()
        outcome, detail = "passed", ""
        try:
            action()
        except Skipped as reason:
            outcome, detail = "skipped", str(reason)
        except CheckFailed as error:
            outcome, detail = "failed", str(error)
        seconds = round(time.monotonic() - started, 1)
        results[name] = {"result": outcome, "seconds": seconds, "detail": detail}
        say(f"[{pack.slug}] {name}: {outcome} ({seconds} s){': ' + detail if detail else ''}")
        return outcome != "failed"

    with locked(pack.run_dir("test", ".lock")):
        ready = level("1 static", lambda: static(pack)) if 1 in wanted else True
        if ready and wanted & {2, 4}:
            _server_levels(pack, wanted, logs, level)
        if ready and 3 in wanted:
            level("3 client", lambda: single_player(pack, logs))

    passed = all(r["result"] != "failed" for r in results.values())
    report = {"pack": pack.slug, "version": pack.version, "passed": passed, "levels": results}
    logs.parent.mkdir(parents=True, exist_ok=True)
    (logs.parent / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    say(f"[{pack.slug}] {'PASSED' if passed else 'FAILED'}. Logs: {logs.relative_to(ROOT)}")
    return passed


def _server_levels(pack: Pack, wanted: set[int], logs: Path, level: Level) -> None:
    """Levels 2 and 4 share one server, because starting it is the slow part."""
    folder = pack.run_dir("test", "server")
    port = free_port()

    def install() -> None:
        install_server(pack, folder, port, SMOKE_WORLD, fresh=True)

    def ready() -> None:
        server.wait_until_ready()
        server.run("list", "players online")

    if not level("2 server install", install):
        return
    with Server(pack, folder, logs / "server.log") as server:
        if not level("2 server start", ready):
            return
        if 4 in wanted:
            level("4 join", lambda: join(pack, server, port, logs))
        level("2 server stop", server.stop)


def single_player(pack: Pack, logs: Path) -> None:
    """Level 3: the test mod creates a world, waits for chunks and quits with an exit code."""
    mod = pinned_mod(pack, "mc-runtime-test")
    if mod is None:
        raise Skipped(f"testing/mods.json has no mc-runtime-test for {pack.mc_version} {pack.loader[0]}")
    folder = pack.run_dir("test", "client")
    profile = _test_client(pack, folder, [mod], "client")
    with Client(pack, profile, folder, logs / "client.log") as client:
        code = client.wait_for_exit(420, "Client test")
        check(code == 0, f"The client exited with code {code}.\n{tail(client.log)}")
        client.require_no_crash()
        check("joined the game" in client.text(), f"The client never entered a world.\n{tail(client.log)}")


def join(pack: Pack, server: Server, port: int, logs: Path) -> None:
    """Level 4: a client joins the test server and stays for a few seconds."""
    mod = pinned_mod(pack, "hmc-specifics")
    if mod is None:
        raise Skipped(f"testing/mods.json has no hmc-specifics for {pack.mc_version} {pack.loader[0]}")
    folder = pack.run_dir("test", "join")
    profile = _test_client(pack, folder, [mod], "join")
    start = len(server.text())
    with Client(pack, profile, folder, logs / "join.log", "--server", f"127.0.0.1:{port}") as client:
        deadline = time.monotonic() + 420
        while "joined the game" not in server.text()[start:]:
            code = client.process.poll()
            check(code is None, f"The client exited with code {code} before joining.\n{tail(client.log)}")
            if time.monotonic() > deadline:
                client.send("gui")
                time.sleep(2)
                raise CheckFailed(f"The client did not join.\n{tail(client.log)}\n{tail(server.log)}")
            time.sleep(0.5)
        time.sleep(PLAYER_STAYS)
        check("left the game" not in server.text()[start:], f"The client was disconnected.\n{tail(server.log)}")
        client.send("quit")
        client.wait_for_exit(60, "Client quit")
        client.require_no_crash()
    server.wait_for("left the game", 30, "Player leaving", start)


def _test_client(pack: Pack, folder: Path, mods: list[Path], name: str) -> str:
    install_client(pack, folder, fresh=True, mods=mods)
    with (folder / "options.txt").open("a") as options:
        options.write(CLIENT_OPTIONS)
    profile = f"{pack.slug}-test-{name}"
    add_client_profile(pack, profile, folder)
    return profile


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
