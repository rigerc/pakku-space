"""Times per mod under the load of `just profile`, recorded by spark. client_perf.py uses the client's half.

headlessmc-mcp runs the game and passes every command on, as it does for an agent. See spark.py for the results.
"""

from __future__ import annotations

import re
import shutil
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from . import perf, prepare, spark, worlds
from .build import export_if_changed
from .clients import game_in, require_unused
from .core import ROOT, CheckFailed, Pack, check, say, tail
from .instance import install_server, locked
from .instance import prepare as prepare_folder
from .jvm import SERVER_FILE, SERVER_MEMORY, read_options, write_options
from .mcp import Session
from .process import free_port

STOP_SECONDS = 120


class Console:
    """The console of a server that headlessmc-mcp started."""

    def __init__(self, session: Session, game: str, folder: Path) -> None:
        self.session = session
        self.game = game
        self.folder = folder
        self.log = folder / "logs" / "latest.log"

    def send(self, command: str) -> None:
        # Any other wait would hold up the load for that long.
        self.session.call("server_command", instance=self.game, command=command, waitSeconds=0)

    def run(self, command: str, reply: str, timeout: float = 20) -> None:
        """Waits for the reply in the log. `wait_for` would miss one that came before it started to look."""
        start = len(self._text())
        self.send(command)
        deadline = time.monotonic() + timeout
        while reply not in self._text()[start:]:
            check(game_in(self.folder), f"Command '{command}': the game stopped.\n{tail(self.log)}")
            check(time.monotonic() < deadline, f"Command '{command}': nothing after {timeout:.0f} s.\n{tail(self.log)}")
            time.sleep(0.25)

    def start_spark(self) -> None:
        self.run(f"spark {spark.START}", "Profiler is now running", 30)

    def save_spark(self, target: Path) -> None:
        """The game's folder has to be new, so that it holds only this profile."""
        self.run(f"spark {spark.STOP}", "Data has been written to", 120)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(next((self.folder / spark.SAVED).glob("*.sparkprofile")), target)

    def stop(self) -> None:
        """Requires a clean exit, like `just test`."""
        self.send("stop")
        answer = self.session.call(
            "wait_for", STOP_SECONDS + 10, instance=self.game, condition="exit", timeoutSeconds=STOP_SECONDS
        )
        reports = sorted((self.folder / "crash-reports").glob("*.txt"))
        check("code 0" in answer and not reports, f"The server did not stop cleanly: {answer}\n{tail(self.log)}")

    def _text(self) -> str:
        return self.log.read_text(errors="replace") if self.log.is_file() else ""


class ClientConsole(Console):
    """The commands of a client. spark answers in the chat, which the log keeps too."""

    def send(self, command: str) -> None:
        # In the client's own world, `spark` would profile the server inside the game.
        self.session.call("game_command", instance=self.game, command="/" + re.sub(r"^spark ", "sparkc ", command))


def profile(pack: Pack, seconds: int, factor: int, world: Path | None = None) -> None:
    played = worlds.read(world) if world else None
    mods = spark.mods(pack)
    results = perf.results_folder(pack, False, world) / "spark"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder, name = pack.run_dir("profile-spark"), f"{pack.slug}-spark"
    with locked(pack.run_dir(".profile-spark.lock")):
        require_unused(folder)
        phases = perf.Phases()
        phases.start("export")
        export_if_changed(pack)
        phases.start("install")
        # Registering runs the NeoForge installer in the folder, so the pack's files have to come after it.
        prepare_folder(folder, fresh=True)
        prepare.register(pack, "server", name, folder)
        install_server(pack, folder, free_port(), {**perf.WORLD, "level-name": "world"}, fresh=True, mods=mods)
        if played:
            worlds.copy(played, folder / "world")
            perf.say_place(pack, played)
        jvm = read_options(folder / SERVER_FILE, SERVER_MEMORY)
        write_options(folder / SERVER_FILE, [*jvm, *spark.OPTIONS])
        prepare.become_java(folder / "run.sh")
        report: dict[str, Any] = {**perf.describe(pack, seconds, factor, played), "time": stamp, "jvm": jvm}

        with Session() as session:
            say(f"[{pack.slug}] starting the server with spark...")
            phases.start("start")
            game = session.start("start_server", name=name, timeoutSeconds=600)
            server = Console(session, game, folder)
            phases.start("scene")
            load = perf.PlayedLoad(server, played) if played else perf.Load(server, factor)
            load.prepare()
            say(f"[{pack.slug}] warming up for {perf.WARM_UP} s, then profiling for {seconds} s...")
            phases.start("warm-up")
            load.run(perf.WARM_UP)
            phases.start("measure")
            server.start_spark()
            load.run(seconds)
            saved = results / f"{stamp}.sparkprofile"
            server.save_spark(saved)
            # A mod that breaks the shutdown must not cost the results, so this only fails after they are saved.
            stop_failure = None
            phases.start("stop")
            try:
                server.stop()
            except CheckFailed as error:
                stop_failure = error
        shutil.copyfile(server.log, results / f"{stamp}.log")

    report["phases"] = phases.seconds()
    times = spark.read(saved, spark.SERVER_THREAD)
    perf.write_report(results / f"{stamp}.json", {**report, "profile": asdict(times)})
    spark.show(saved.relative_to(ROOT), times, client=False)
    perf.show_phases(report["phases"])
    if stop_failure:
        raise stop_failure
