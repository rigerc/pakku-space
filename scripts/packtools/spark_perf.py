"""Times per mod under the load of `just profile`, which spark records after the normal measurement.

client_perf.py uses the client's half.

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

from . import perf, prepare, spark
from .build import export_if_changed
from .clients import game_in, require_unused
from .core import ROOT, Pack, check, say, tail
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

    def run(self, command: str, reply: str, timeout: float = 20, every: float = 0.25) -> None:
        """Waits for the reply in the log. `wait_for` would miss one that came before it started to look."""
        start = len(self.text())
        self.send(command)
        deadline = time.monotonic() + timeout
        while reply not in self.text()[start:]:
            check(game_in(self.folder), f"Command '{command}': the game stopped.\n{tail(self.log)}")
            check(time.monotonic() < deadline, f"Command '{command}': nothing after {timeout:.0f} s.\n{tail(self.log)}")
            time.sleep(every)

    def start_spark(self, threads: tuple[str, ...] = ()) -> None:
        self.run(f"spark {spark.start_command(threads)}", "Profiler is now running", 30)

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

    def text(self) -> str:
        return self.log.read_text(errors="replace") if self.log.is_file() else ""


class ClientConsole(Console):
    """The commands of a client. spark answers in the chat, which the log keeps too."""

    def send(self, command: str) -> None:
        # In the client's own world, `spark` would profile the server inside the game.
        self.session.call("game_command", instance=self.game, command="/" + re.sub(r"^spark ", "sparkc ", command))


def profile(pack: Pack, test: perf.Test) -> None:
    """Records the time per mod. Measures as `just profile` does first, if spark costs nothing until it records."""
    mods = spark.mods(pack)
    normal = test.results(pack)
    results = normal / "spark"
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
        test.install(pack, folder)
        jvm = read_options(folder / SERVER_FILE, SERVER_MEMORY)
        write_options(folder / SERVER_FILE, [*jvm, perf.GC_OPTION, *spark.OPTIONS])
        prepare.become_java(folder / "run.sh")
        report: dict[str, Any] = {
            **perf.describe(pack, test.format, test.settings()),
            "time": stamp,
            "jvm": jvm,
            "spark": True,
        }

        with Session() as session:
            say(f"[{pack.slug}] starting the server with spark...")
            phases.start("start")
            started = time.monotonic()
            game = session.start("start_server", name=name, timeoutSeconds=600)
            report["start_seconds"] = round(time.monotonic() - started, 1)
            server = Console(session, game, folder)
            phases.start("scene")
            test.prepare(server)
            say(f"[{pack.slug}] {test.plan}...")
            phases.start("warm-up")
            test.warm_up(server)
            if test.spark_is_free:
                phases.start("measure")
                report |= test.measure(server, folder)
            say(f"[{pack.slug}] recording this work with spark...")
            phases.start("record")
            server.start_spark(test.threads)
            work = test.record(server)
            saved = results / f"{stamp}.sparkprofile"
            server.save_spark(saved)
            phases.start("stop")
            stop_failure = perf.stop(server)
        shutil.copyfile(server.log, results / f"{stamp}.log")

    report["phases"] = phases.seconds()
    perf.write_report(results / f"{stamp}.json", report)
    if test.spark_is_free:
        test.show(report)
        baseline = perf.read_report(normal / "baseline.json")
        if baseline:
            perf.compare_with(baseline, report, test.show_comparison)
        say("")
    profiles = test.show_spark(saved, saved.relative_to(ROOT), work)
    report["profile"] = {name: asdict(times) for name, times in profiles.items()}
    perf.write_report(results / f"{stamp}.json", report)
    perf.show_phases(report["phases"])
    if stop_failure:
        raise stop_failure
