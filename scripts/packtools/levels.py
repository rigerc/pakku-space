"""Launch tests for the server and the client, and running either by hand."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import subprocess
import time
from collections.abc import Collection
from pathlib import Path

from . import build, keybinds
from .clients import only_client, running_clients
from .core import ROOT, CheckFailed, Pack, SetupError, check, pinned_mod, say, tail
from .instance import add_client_profile, discard, install_client, install_server, locked
from .jvm import CLIENT_FILE, CLIENT_MEMORY, read_options, require_free_memory
from .process import Game, Server, free_port

TESTS = ("server", "client")
CLOSING_SECONDS = 30.0
CHAT_LINES = 50

# Where the Default Options mod keeps what new players start with.
DEFAULT_OPTIONS = "config/defaultoptions/options.txt"

# First-run screens and focus rules that would stop an unattended client, and a window that leaves the desktop usable.
CLIENT_OPTIONS = """\
onboardAccessibility:false
pauseOnLostFocus:false
narrator:0
fullscreen:false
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


def run_tests(pack: Pack, wanted: Collection[str] = TESTS, *, export: bool = False) -> bool:
    """Runs these tests on the exported pack and prints a summary. True if none failed."""
    if "client" in wanted:
        require_display()
    results: dict[str, dict[str, object]] = {}
    logs = pack.run_dir("test", "logs")

    # Taken before the export, so that a second command stops at once and leaves the archives in use alone.
    with only_client() if "client" in wanted else contextlib.nullcontext(), locked(pack.run_dir("test", ".lock")):
        if export:
            build.export_if_changed(pack)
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
            if name == "client":
                results[name]["chat"] = report_chat(logs / "client.log")
                if outcome == "passed":
                    results[name]["keys"] = keybinds.report_arrival(pack.run_dir("test", "client"))
            if outcome == "passed":
                # The next test installs it again. After a failure it stays, to look into.
                discard(pack.run_dir("test", name))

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
    (logs / "client.log").unlink(missing_ok=True)
    mod = pinned_mod(pack, "mc-runtime-test")
    if mod is None:
        raise Skipped(f"testing/mods.json has no mc-runtime-test for {pack.mc_version} {pack.loader[0]}")
    folder = pack.run_dir("test", "client")
    install_client(pack, folder, fresh=True, mods=[mod])
    write_client_options(folder)
    profile = f"{pack.slug}-test-client"
    add_client_profile(pack, profile, folder)
    # The user may have started a game during the server test.
    others = running_clients()
    check(not others, f"Another Minecraft client was started meanwhile: {', '.join(others)}.")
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


def write_client_options(folder: Path, changes: dict[str, str] | None = None) -> None:
    """Starts from the pack's default options, as for a new player. NeoForge stops on an option that is there twice.

    The Default Options mod cannot do this here: it leaves an existing options.txt alone.
    """
    file, defaults = folder / "options.txt", folder / DEFAULT_OPTIONS
    source = file if file.is_file() else defaults
    lines = source.read_text(encoding="utf-8").splitlines() if source.is_file() else []
    ours = dict(line.split(":", 1) for line in CLIENT_OPTIONS.splitlines()) | (changes or {})
    kept = [line for line in lines if line.partition(":")[0] not in ours]
    file.write_text(
        "".join(f"{line}\n" for line in [*kept, *(f"{key}:{value}" for key, value in ours.items())]), encoding="utf-8"
    )


def chat_messages(log: str) -> list[str]:
    """What the player saw in the chat, which is where mods report problems. Without colour codes and empty lines."""
    # The logger can stand in [] or (), or be missing. Other lines can also contain "[CHAT]".
    lines = re.findall(r"^(?:\[[^\]\n]*\] ?)*(?:\([^)\n]*\) ?)?:? ?\[CHAT\] (.*)$", log, re.MULTILINE)
    return [message for line in lines if (message := re.sub("§.", "", line).strip())]


def report_chat(log: Path) -> list[str]:
    messages = chat_messages(log.read_text(errors="replace")) if log.is_file() else []
    if messages:
        hidden = len(messages) - CHAT_LINES
        say("  chat:" + (f" (last {CHAT_LINES} of {len(messages)}, all in results.json)" if hidden > 0 else ""))
        for message in messages[-CHAT_LINES:]:
            say(f"    {message}")
    return messages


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
    with only_client():
        build.export_if_changed(pack)
        install_client(pack, folder, fresh=False)
        add_client_profile(pack, f"{pack.slug}-play", folder)
        jvm = shlex.join(read_options(pack.dir / CLIENT_FILE, CLIENT_MEMORY))
        command = [str(ROOT / "bin" / "hmc"), "launch", "--jvm", jvm, f"{pack.slug}-play"]
        code = subprocess.run(command, cwd=folder, check=False).returncode
    if code != 0:
        say("If it asked for an account, log in once with: bin/hmc account login")
    return code
