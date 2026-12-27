"""Tick times and memory under a fixed load. Also the server to question and edit quests on."""

from __future__ import annotations

import itertools
import json
import os
import re
import shlex
import statistics
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from . import packops, quests, spark, worlds
from .build import export_if_changed
from .clients import game_in
from .core import PERF, ROOT, CheckFailed, Pack, Project, SetupError, check, say
from .instance import install_server, locked
from .jvm import SERVER_FILE, SERVER_MEMORY, read_options, write_options
from .process import Server, free_port

WORLD = {
    "online-mode": "false",
    "level-seed": "20261223",
    "view-distance": "8",
    "simulation-distance": "8",
    "spawn-protection": "0",
    "max-tick-time": "-1",
    # Newer versions stop ticking an empty server, which would measure nothing.
    "pause-when-empty-seconds": "-1",
}
AREA = 128  # blocks; 8 by 8 chunks
MOBS = ("cow", "sheep", "chicken", "villager", "zombie")
MOBS_PER_LOAD = 100
WARM_UP = 20

# Around the player's place in a played world: 15 by 15 chunks. One `forceload add` takes 256 at most.
PLAYED_CHUNKS = 7

# A slowdown is reported when both are exceeded. These are first guesses: tune them on real packs.
SLOWER_BY_PERCENT = 20.0
SLOWER_BY_MS = 1.0

# Minecraft measures the last 100 ticks, which take 5 seconds.
QUERY_EVERY = 5

# Java's own log of the memory. A path without a folder is in the folder of the game.
GC_LOG = "gc.log"
GC_OPTION = f"-Xlog:gc,gc+phases:file={GC_LOG}:uptimemillis"

# Results before this format came from spark, and cannot be compared with these.
FORMAT = 2
# Until 3, the server also made new chunks in its fixed scene. Now worldgen.py measures that.
SCENE_FORMAT = 3


class Console(Protocol):
    """A running server that takes commands."""

    def send(self, command: str) -> None: ...

    def run(self, command: str, reply: str, timeout: float = 20, every: float = 0.25) -> None:
        """Waits for the reply, and looks for it this often."""

    def text(self) -> str:
        """Its log."""


class Load:
    """The same work in every run: a crowd of mobs. It adds no terrain, which would hold up the ticks."""

    def __init__(self, server: Console, factor: int) -> None:
        self.server = server
        self.factor = factor

    def prepare(self) -> None:
        for rule in ("doDaylightCycle", "doWeatherCycle", "doMobSpawning", "mobGriefing"):
            self.server.send(f"gamerule {rule} false")
        self.server.send("time set noon")
        self.server.send(f"forceload add 0 0 {AREA - 1} {AREA - 1}")
        self.server.run("forceload query", "force loaded", 120)
        for index in range(MOBS_PER_LOAD * self.factor):
            x, z = 8 + (index * 7) % (AREA - 16), 8 + (index * 11) % (AREA - 16)
            self.server.send(
                f"execute positioned {x} 0 {z} positioned over motion_blocking run "
                f"summon {MOBS[index % len(MOBS)]} ~ ~ ~ {{PersistenceRequired:1b,Tags:[packtools]}}"
            )
        self.server.run("execute if entity @e[tag=packtools]", "Test passed", 60)


class PlayedLoad:
    """Only what the player left behind in this world: its chunks tick, and nothing is added."""

    def __init__(self, server: Console, world: worlds.PlayedWorld) -> None:
        self.server = server
        self.world = world

    def prepare(self) -> None:
        x, z, distance = self.world.x, self.world.z, PLAYED_CHUNKS * 16
        inside = f"execute in {self.world.dimension} run"
        self.server.send(f"{inside} forceload add {x - distance} {z - distance} {x + distance} {z + distance}")
        self.server.run(f"{inside} forceload query {x} {z}", "is marked for force loading", 300)


class Test(Protocol):
    """What a server is measured with. The same for a run with spark and one without."""

    format: int
    plan: str
    threads: tuple[str, ...]  # for spark
    spark_is_free: bool  # if it costs nothing until it records, so that a run with spark can measure too

    def results(self, pack: Pack) -> Path: ...

    def settings(self) -> dict[str, Any]:
        """For the report."""

    def install(self, pack: Pack, folder: Path) -> None:
        """Before the server starts."""

    def prepare(self, server: Console) -> None: ...

    def warm_up(self, server: Console) -> None: ...

    def measure(self, server: Console, folder: Path) -> dict[str, Any]:
        """The results, for the report."""

    def record(self, server: Console) -> int | None:
        """The same kind of work, for spark. Returns how many chunks it made, if that is the work."""

    def finish(self, folder: Path, report: dict[str, Any]) -> None:
        """Adds to the report what can only be read after the server stopped."""

    def show(self, report: dict[str, Any]) -> None: ...

    def show_spark(self, file: Path, saved: Path, work: int | None) -> dict[str, spark.Profile]:
        """Shows the time per mod, under the name of each group of threads."""

    def show_comparison(self, before: dict[str, Any], after: dict[str, Any]) -> None: ...


class TickTest:
    """The time per tick, in the fixed scene or in a played world."""

    threads: tuple[str, ...] = ()
    # Runs with idle spark lay between those without it, for a pack of 35 mods and one of 379.
    spark_is_free = True

    def __init__(self, seconds: int, factor: int, world: Path | None = None) -> None:
        self.seconds = seconds
        self.factor = factor
        self.world = world
        self.played = worlds.read(world) if world else None
        self.format = FORMAT if world else SCENE_FORMAT
        self.plan = f"warming up for {WARM_UP} s, then measuring for {seconds} s"

    def results(self, pack: Pack) -> Path:
        return results_folder(pack, False, self.world)

    def settings(self) -> dict[str, Any]:
        return tick_settings(self.seconds, self.factor, self.played)

    def install(self, pack: Pack, folder: Path) -> None:
        if self.played:
            worlds.copy(self.played, folder / "world")
            say(
                f"[{pack.slug}] measuring around {self.played.x} {self.played.z} in {self.played.dimension}, "
                "where the player left."
            )

    def prepare(self, server: Console) -> None:
        (PlayedLoad(server, self.played) if self.played else Load(server, self.factor)).prepare()

    def warm_up(self, server: Console) -> None:
        time.sleep(WARM_UP)

    def measure(self, server: Console, folder: Path) -> dict[str, Any]:
        log_start, memory_log = len(server.text()), MemoryLog(folder)
        for _ in range(max(1, round(self.seconds / QUERY_EVERY))):
            time.sleep(QUERY_EVERY)
            server.run("tick query", "sample:")
        return {"memory": memory_log.summary(), "ticks": tick_times(server.text()[log_start:])}

    def record(self, server: Console) -> int | None:
        time.sleep(self.seconds)
        return None

    def finish(self, folder: Path, report: dict[str, Any]) -> None:
        """Everything is known already."""

    def show(self, report: dict[str, Any]) -> None:
        show(report)

    def show_spark(self, file: Path, saved: Path, work: int | None) -> dict[str, spark.Profile]:
        profile = spark.read(file, spark.SERVER_THREAD)
        spark.show(saved, profile, client=False)
        return {"server": profile}

    def show_comparison(self, before: dict[str, Any], after: dict[str, Any]) -> None:
        show_comparison(before, after)


def tick_settings(seconds: int, factor: int, world: worlds.PlayedWorld | None) -> dict[str, Any]:
    return {"seconds": seconds, "load": factor, "world": world.describe() if world else None}


class Phases:
    """How long each part of a run took. A part ends when the next one starts."""

    def __init__(self) -> None:
        self._starts: list[tuple[str, float]] = []

    def start(self, name: str) -> None:
        self._starts.append((name, time.monotonic()))

    def seconds(self) -> dict[str, float]:
        """Ends the last part."""
        ends = [start for _, start in self._starts[1:]] + [time.monotonic()]
        return {name: round(end - start, 1) for (name, start), end in zip(self._starts, ends, strict=True)}


def show_phases(phases: dict[str, float]) -> None:
    parts = ", ".join(f"{name} {seconds:.0f} s" for name, seconds in phases.items())
    say(f"This run took {sum(phases.values()):.0f} s: {parts}.")


def busy_cpus(seconds: float = 2.0) -> float:
    """How many CPUs are in use right now. The load average would still count the previous run."""

    def sample() -> tuple[int, int]:
        times = [int(value) for value in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
        return sum(times), times[3] + times[4]

    total, idle = sample()
    time.sleep(seconds)
    later_total, later_idle = sample()
    passed = max(1, later_total - total)
    return round((os.cpu_count() or 1) * (1 - (later_idle - idle) / passed), 1)


def results_folder(pack: Pack, client: bool, world: Path | None, worldgen: bool = False) -> Path:
    """Each kind of measurement, and each played world, has results and a baseline of its own."""
    folder = PERF / pack.slug
    if client or worldgen:
        folder /= "client" if client else "worldgen"
    return folder / "worlds" / worlds.folder_name(world) if world else folder


def profile(pack: Pack, test: Test, save_baseline: bool) -> None:
    """Profiles the server, without any extra mod. A slowdown is reported but does not fail the command."""
    phases = Phases()
    phases.start("export")
    export_if_changed(pack)
    phases.start("install")
    results = test.results(pack)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = pack.run_dir("profile")
    with locked(pack.run_dir(".profile.lock")):
        install_server(pack, folder, free_port(), {**WORLD, "level-name": "world"}, fresh=True)
        test.install(pack, folder)
        jvm = read_options(folder / SERVER_FILE, SERVER_MEMORY)
        write_options(folder / SERVER_FILE, [*jvm, GC_OPTION])
        report: dict[str, Any] = {**describe(pack, test.format, test.settings()), "time": stamp, "jvm": jvm}
        say(f"[{pack.slug}] starting the server...")
        phases.start("start")
        started = time.monotonic()
        with Server(pack, folder, results / f"{stamp}.log") as server:
            server.wait_until_ready()
            report["start_seconds"] = round(time.monotonic() - started, 1)
            phases.start("scene")
            test.prepare(server)
            say(f"[{pack.slug}] {test.plan}...")
            phases.start("warm-up")
            test.warm_up(server)
            phases.start("measure")
            report |= test.measure(server, folder)
            phases.start("stop")
            stop_failure = stop(server)
        test.finish(folder, report)
    report["phases"] = phases.seconds()
    save(pack, results, report, save_baseline, test.show, test.show_comparison)
    show_phases(report["phases"])
    if stop_failure:
        raise stop_failure


class Stops(Protocol):
    def stop(self) -> None: ...


def stop(server: Stops) -> CheckFailed | None:
    """A mod that breaks the shutdown must not cost the results, so the caller fails after they are saved."""
    try:
        server.stop()
    except CheckFailed as error:
        return error
    return None


def tick_times(log: str) -> dict[str, float]:
    """Milliseconds per tick from the answers to `tick query`. The worst is the highest 99th percentile."""
    averages = _numbers(r"Average time per tick: ([\d.,]+)ms", log)
    percentiles = {name: _numbers(rf"\b{name}: ([\d.,]+)ms", log) for name in ("P50", "P95", "P99")}
    check(bool(averages) and all(percentiles.values()), "The server did not tell its tick times.")
    return {
        "average": round(statistics.mean(averages), 2),
        "median": round(statistics.mean(percentiles["P50"]), 2),
        "p95": round(statistics.mean(percentiles["P95"]), 2),
        "worst": max(percentiles["P99"]),
    }


def _numbers(pattern: str, text: str) -> list[float]:
    """Java writes a decimal comma in some languages."""
    return [float(value.replace(",", ".")) for value in re.findall(pattern, text)]


class MemoryLog:
    """What the garbage collector did from now on."""

    def __init__(self, folder: Path) -> None:
        self.file = folder / GC_LOG
        self.start = len(self._text())
        self.started = time.monotonic()

    def _text(self) -> str:
        return self.file.read_text(errors="replace") if self.file.is_file() else ""

    def summary(self) -> dict[str, float]:
        return memory_use(self._text()[self.start :], time.monotonic() - self.started)


def memory_use(log: str, seconds: float) -> dict[str, float]:
    """Pauses, and memory used, from the lines of -Xlog:gc. G1 writes 691M->311M(744M), ZGC 214M(2%)->108M(1%)."""
    pauses = _numbers(r"\bPause\b.* ([\d.,]+)ms", log)
    changes = [(int(old), int(new)) for old, new in re.findall(r"(\d+)M(?:\(\d+%\))?->(\d+)M", log)]
    allocated = sum(max(0, later[0] - earlier[1]) for earlier, later in itertools.pairwise(changes))
    return {
        "pauses": len(pauses),
        "pause_total_ms": round(sum(pauses), 1),
        "longest_pause_ms": round(max(pauses, default=0.0), 1),
        "allocated_mb_per_s": round(allocated / seconds, 1),
        "peak_mb": max((old for old, _ in changes), default=0),
    }


def save(
    pack: Pack,
    results: Path,
    report: dict[str, Any],
    save_baseline: bool,
    show: Callable[[dict[str, Any]], None],
    show_comparison: Callable[[dict[str, Any], dict[str, Any]], None],
) -> None:
    """Saves and shows a report, and compares it with the baseline from before this run."""
    baseline = read_report(results / "baseline.json")
    file = results / f"{report['time']}.json"
    write_report(file, report)
    write_report(results / "latest.json", report)
    show(report)
    if baseline and not (save_baseline and baseline.get("format") != report["format"]):
        compare_with(baseline, report, show_comparison)
    if save_baseline or not baseline:
        write_report(results / "baseline.json", report)
        say(f"[{pack.slug}] saved as the baseline.")
    say(f"Report: {file.relative_to(ROOT)}")


def compare_with(
    baseline: dict[str, Any], report: dict[str, Any], show_comparison: Callable[[dict[str, Any], dict[str, Any]], None]
) -> None:
    if baseline.get("format") == report["format"]:
        show_comparison(baseline, report)
    else:
        say(OLD_BASELINE)


OLD_BASELINE = "The baseline is from before this version of the profile, so it cannot be compared. Use --save-baseline."


def compared(results: Path, command: str, format: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """The baseline and the latest report."""
    baseline, latest = read_report(results / "baseline.json"), read_report(results / "latest.json")
    if not baseline or not latest:
        raise SetupError(f"There are no results yet. Run: {command}")
    if baseline.get("format") != format or latest.get("format") != format:
        raise SetupError(OLD_BASELINE)
    if baseline["time"] == latest["time"]:
        raise SetupError(f"The latest run is the baseline. Run {command} again to compare with it.")
    return baseline, latest


def describe(pack: Pack, format: int, settings: dict[str, Any]) -> dict[str, Any]:
    """What a run was made with, to compare it with another one."""
    return {
        "format": format,
        "pack": pack.slug,
        "version": pack.version,
        "minecraft": pack.mc_version,
        "loader": " ".join(pack.loader),
        "mods": sorted(project.name for project in pack.projects),
        "mod_files": {project.name: file_name(project) for project in pack.projects},
        **settings,
        "busy_cpus_before": busy_cpus(),
    }


def file_name(project: Project) -> str:
    """Stands for the version. The platforms can name the same version differently, so always take the same one."""
    return min(project.files, key=lambda file: file["type"])["file_name"] if project.files else ""


def compare(pack: Pack, world: Path | None = None) -> None:
    command = f"just profile {pack.slug}{world_option(world)}"
    format = FORMAT if world else SCENE_FORMAT
    show_comparison(*compared(results_folder(pack, False, world), command, format))


def world_option(world: Path | None) -> str:
    return f" --world {shlex.quote(str(world))}" if world else ""


def show(report: dict[str, Any]) -> None:
    ticks = report["ticks"]
    say(
        f"[{report['pack']}] tick time: {ticks['average']} ms average, {ticks['median']} ms median, "
        f"{ticks['p95']} ms p95, {ticks['worst']} ms p99 in the worst {QUERY_EVERY} s. Above 50 ms the server lags."
    )
    show_memory(report["memory"])
    say(f"The server started in {report['start_seconds']} s.")


def show_memory(memory: dict[str, float]) -> None:
    say(
        f"Memory: {memory['peak_mb']} MB peak, {memory['allocated_mb_per_s']} MB/s allocated. Garbage collection "
        f"paused the game {memory['pauses']} times, {memory['pause_total_ms']} ms in total and "
        f"{memory['longest_pause_ms']} ms at most."
    )


Row = tuple[str, str, Callable[[dict[str, Any]], float]]
MEMORY_ROWS: tuple[Row, ...] = (
    ("GC pauses", "ms", lambda run: run["memory"]["pause_total_ms"]),
    ("longest pause", "ms", lambda run: run["memory"]["longest_pause_ms"]),
    ("allocation", "MB/s", lambda run: run["memory"]["allocated_mb_per_s"]),
    ("peak memory", "MB", lambda run: run["memory"]["peak_mb"]),
    ("start", "s", lambda run: run["start_seconds"]),
)
TICK_ROWS: tuple[Row, ...] = (
    ("average tick", "ms", lambda run: run["ticks"]["average"]),
    ("median tick", "ms", lambda run: run["ticks"]["median"]),
    ("p95 tick", "ms", lambda run: run["ticks"]["p95"]),
    ("worst p99", "ms", lambda run: run["ticks"]["worst"]),
)


def show_comparison(before: dict[str, Any], after: dict[str, Any]) -> None:
    show_changes(before, after, differences(before, after), (*TICK_ROWS, *MEMORY_ROWS), is_slower(before, after))


def show_changes(
    before: dict[str, Any], after: dict[str, Any], warnings: list[str], rows: tuple[Row, ...], slower: bool
) -> None:
    say(f"\nCompared with the baseline from {before['time']} (version {before['version']}):")
    for warning in warnings:
        say(f"  Warning: {warning}")
    for label, unit, value in rows:
        old, new = value(before), value(after)
        change = f"  ({percent(old, new):+.0f} %)" if old else ""
        say(f"  {label:13} {old:9.5g} -> {new:9.5g} {unit}{change}")
    for line in pack_changes(before, after):
        say(f"  {line}")
    say("  Result: " + ("SLOWER than the baseline." if slower else "no clear slowdown."))


def pack_changes(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """What was added to the pack, removed from it and updated since the baseline."""
    old, new = set(before["mods"]), set(after["mods"])
    lines = [
        f"{label} since the baseline ({len(names)}): {', '.join(sorted(names))}"
        for label, names in (("Added", new - old), ("Removed", old - new))
        if names
    ]
    was, now = before["mod_files"], after["mod_files"]
    updated = [f"  {name}: {was[name]} -> {now[name]}" for name in sorted(old & new) if was[name] != now[name]]
    return [*lines, f"Updated since the baseline ({len(updated)}):", *updated] if updated else lines


def differences(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """Reasons why these two runs may differ for another cause than the pack."""
    found = []
    for key, label in (("loader", "the loader"), ("load", "the load"), ("seconds", "the duration")):
        if before.get(key) != after.get(key):
            found.append(f"{label} is not the same in both runs.")
    # Reports from before --world do not have it.
    if before.get("world") != after.get("world"):
        found.append("the world was played or replaced since the baseline, so it may hold more or less than before.")
    if after.get("spark"):
        found.append("spark was installed in the latest run. It did not record yet, but may cost a little time.")
    if before["jvm"] != after["jvm"]:
        found.append(f"the Java options changed from '{shlex.join(before['jvm'])}' to '{shlex.join(after['jvm'])}'.")
    cpus = os.cpu_count() or 1
    for run, name in ((before, "baseline"), (after, "latest run")):
        if run["busy_cpus_before"] > cpus / 4:
            found.append(f"the computer was busy before the {name} ({run['busy_cpus_before']} of {cpus} CPUs in use).")
    return found


def is_slower(before: dict[str, Any], after: dict[str, Any]) -> bool:
    old, new = before["ticks"]["average"], after["ticks"]["average"]
    return new - old > SLOWER_BY_MS and percent(old, new) > SLOWER_BY_PERCENT


def percent(old: float, new: float) -> float:
    return 100.0 * (new - old) / old if old else 0.0


def read_report(path: Path) -> dict[str, Any] | None:
    return json.loads(path.read_text()) if path.is_file() else None


def write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")


# --- the inspect server --------------------------------------------------------------------------


def install_inspect_server(
    pack: Pack, port: int, mcp_port: int, mods: list[Path], questpack: str | None, fresh_quests: bool
) -> None:
    """The server with these mods, the pack's quests and the edits of the last session."""
    folder = pack.run_dir("inspect")
    session, edits = quests.start(pack, questpack, fresh_quests)
    install_server(pack, folder, port, WORLD, fresh=False, mods=mods)
    session.sync(edits)
    packops.configure(folder, mcp_port, session.questpack)


def running_client(pack: Pack) -> packops.Client:
    """Finds the running game of this pack that has Packops, however it was started."""
    for folder in (pack.run_dir("inspect"), pack.run_dir("mcp-client")):
        port = packops.configured_port(folder)
        if port and game_in(folder):
            return packops.Client(port)
    raise SetupError(
        f"No game with Packops to ask. Install one with: just prepare {pack.slug} --server, "
        "or --packops for the client, which has the keybinds."
    )


def call_tool(pack: Pack, tool: str | None, arguments: str) -> None:
    """bin/packops: lists the tools, or calls one and prints its answer as JSON."""
    client = running_client(pack)
    if tool is None:
        for item in client.tools():
            say(f"{item['name']}: {item.get('description', '')}")
        return
    if arguments.startswith("@"):
        file = Path(arguments[1:])
        if not file.is_file():
            raise SetupError(f"No file {file}.")
        arguments = file.read_text()
    try:
        values = json.loads(arguments)
    except ValueError as error:
        raise SetupError(f"The arguments must be JSON, such as '{{\"seconds\": 30}}': {error}") from error
    check(isinstance(values, dict), "The arguments must be a JSON object.")
    say(json.dumps(client.call(tool, timeout=660, **values), indent=2, ensure_ascii=False))


def show_schema(pack: Pack, tool: str) -> None:
    found = next((item for item in running_client(pack).tools() if item["name"] == tool), None)
    if found is None:
        raise SetupError(f"Packops has no tool {tool} on this server. List them with: bin/packops {pack.slug}")
    say(json.dumps(found, indent=2, ensure_ascii=False))


def show_skill(pack: Pack, name: str) -> None:
    say(running_client(pack).skill(name))
