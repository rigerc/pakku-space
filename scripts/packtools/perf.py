"""Tick times, memory and a spark profile under a fixed load. Also `inspect`."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from . import packops, quests
from .build import export
from .clients import game_in, require_unused
from .core import PERF, ROOT, CheckFailed, Pack, Project, SetupError, check, file_hash, pinned_mod, say
from .instance import install_server, locked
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
# spark profiles in the background by default, which would add its own cost to the measurement.
SPARK_ENV = {"SPARK_BACKGROUND_PROFILER": "false"}

AREA = 128  # blocks; 8 by 8 chunks
MOBS = ("cow", "sheep", "chicken", "villager", "zombie")
MOBS_PER_LOAD = 100
WARM_UP = 20
NEW_CHUNK_EVERY = 0.2
CHUNKS_KEPT = 64

# A slowdown is reported when both are exceeded. These are first guesses: tune them on real packs.
SLOWER_BY_PERCENT = 20.0
SLOWER_BY_MS = 1.0

# Packops leaves out the mods with the least time of their own, and lists 100 at most. Looking at the server thread
# alone keeps the busy background threads from pushing out mods that slow down the tick.
SERVER_THREAD = {"thread": "server", "top": 100}
PER_TICK = "server_thread_inclusive_per_tick"


class Load:
    """The same work in every run: a crowd of mobs, and new terrain at a steady pace."""

    def __init__(self, server: Server, factor: int) -> None:
        self.server = server
        self.factor = factor
        self.chunks = 0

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

    def run(self, seconds: float) -> None:
        """Generates new terrain until the time is up.

        One chunk at a time: the server stands still until a forced chunk is ready, so many at once would freeze it.
        """
        start = time.monotonic()
        for step in range(round(seconds / NEW_CHUNK_EVERY)):
            time.sleep(max(0.0, start + step * NEW_CHUNK_EVERY - time.monotonic()))
            for _ in range(self.factor):
                self.server.send(f"forceload add {new_chunk(self.chunks)}")
                if self.chunks >= CHUNKS_KEPT:
                    self.server.send(f"forceload remove {new_chunk(self.chunks - CHUNKS_KEPT)}")
                self.chunks += 1


def new_chunk(number: int) -> str:
    """Block coordinates of a chunk in a strip of eight chunks wide, away from the mobs."""
    column, row = divmod(number, 8)
    return f"{1024 + column * 16} {row * 16}"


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


def profile(pack: Pack, seconds: int, factor: int, save_baseline: bool) -> None:
    """Profiles the server. A slowdown is reported but does not fail the command."""
    spark = pinned_mod(pack, "spark")
    if spark is None:
        raise SetupError(f"testing/mods.json has no spark for {pack.mc_version} {pack.loader[0]}.")
    if not packops.supports(pack):
        raise SetupError(
            f"Packops only supports Minecraft {' '.join(packops.SUPPORTED)}, so this pack cannot be profiled yet."
        )
    jar = packops.latest_jar()
    export(pack)

    results = PERF / pack.slug
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder, port, mcp_port = pack.run_dir("profile"), free_port(), free_port()
    with locked(pack.run_dir(".profile.lock")):
        install_server(pack, folder, port, WORLD, fresh=True, mods=_without_included(pack, [spark, jar]))
        listening = packops.configure(folder, mcp_port)
        # Packops reads saved profiles from here, so the baseline has to be there too.
        saved = folder / "config" / "spark"
        saved.mkdir(parents=True, exist_ok=True)
        baseline = _read(results / "baseline.json")
        if baseline:
            shutil.copyfile(results / "baseline.sparkprofile", saved / "baseline.sparkprofile")

        report: dict[str, Any] = {
            "pack": pack.slug,
            "version": pack.version,
            "time": stamp,
            "minecraft": pack.mc_version,
            "loader": " ".join(pack.loader),
            "mods": sorted(project.name for project in pack.projects),
            "mod_files": {project.name: _file_name(project) for project in pack.projects},
            "packops": packops.describe(jar),
            "spark": file_hash(spark, "sha256"),
            "seconds": seconds,
            "load": factor,
            "busy_cpus_before": busy_cpus(),
        }
        say(f"[{pack.slug}] starting the server with spark and {jar.name}...")
        started = time.monotonic()
        with Server(pack, folder, results / f"{stamp}.log", SPARK_ENV) as server:
            report["jvm"] = server.jvm
            server.wait_for(listening, 300, "Packops start")
            server.wait_until_ready()
            report["start_seconds"] = round(time.monotonic() - started, 1)
            client = packops.Client(mcp_port)
            load = Load(server, factor)
            load.prepare()
            say(f"[{pack.slug}] warming up, then measuring for {seconds} s and profiling for {seconds} s...")
            load.run(WARM_UP)

            waiting = client.begin("packops_perf_measure", seconds + 90, seconds=seconds, settle_s=0, label=stamp)
            load.run(seconds)
            report["measured"] = client.end(waiting, "packops_perf_measure")

            client.call("packops_spark_start", label=stamp, duration_s=min(seconds + 60, 600))
            load.run(seconds)
            stopped = client.call("packops_spark_stop", timeout=300)
            report["analysis"] = stopped["analysis"]
            report["server_analysis"] = client.call(
                "packops_spark_analyze", timeout=300, file=stopped["file"], **SERVER_THREAD
            )
            if baseline:
                report["baseline_time"] = baseline["time"]
                report["comparison"] = client.call(
                    "packops_spark_compare",
                    timeout=300,
                    before="baseline.sparkprofile",
                    after=stopped["file"],
                    **SERVER_THREAD,
                )
            report["world"] = client.call("packops_world_stats", timeout=60)
            # A mod that breaks the shutdown must not cost the results, so this only fails after they are saved.
            stop_failure = None
            try:
                server.stop()
            except CheckFailed as error:
                stop_failure = error
        shutil.copyfile(saved / stopped["file"], results / f"{stamp}.sparkprofile")

    _write(results / f"{stamp}.json", report)
    _write(results / "latest.json", report)
    if save_baseline or not baseline:
        _write(results / "baseline.json", report)
        shutil.copyfile(results / f"{stamp}.sparkprofile", results / "baseline.sparkprofile")
        say(f"[{pack.slug}] saved as the baseline.")
    show(report)
    if baseline:
        show_comparison(baseline, report)
    say(f"Report: {(results / f'{stamp}.json').relative_to(ROOT)}")
    if stop_failure:
        raise stop_failure


def _file_name(project: Project) -> str:
    """Stands for the version. The platforms can name the same version differently, so always take the same one."""
    return min(project.files, key=lambda file: file["type"])["file_name"] if project.files else ""


def _without_included(pack: Pack, mods: list[Path]) -> list[Path]:
    """The loader refuses two copies of a mod, so a pack that ships spark itself keeps its own."""
    ships_spark = any(project.name == "spark" and project.exported for project in pack.projects)
    return mods[1:] if ships_spark else mods


def compare(pack: Pack) -> None:
    results = PERF / pack.slug
    baseline, latest = _read(results / "baseline.json"), _read(results / "latest.json")
    if not baseline or not latest:
        raise SetupError(f"{pack.slug} has no results yet. Run: just profile {pack.slug}")
    if baseline["time"] == latest["time"]:
        raise SetupError(f"The latest run is the baseline. Run just profile {pack.slug} again to compare with it.")
    show_comparison(baseline, latest)


def show(report: dict[str, Any]) -> None:
    measured = report["measured"]
    ticks, gc = measured["ticks"], measured["gc"]
    say(
        f"[{report['pack']}] tick time: {ticks['mspt_avg']} ms average, {ticks['mspt_p95']} ms p95, "
        f"{ticks['mspt_max']} ms worst. {ticks['ticks_over_50ms']} of {ticks['ticks']} ticks took over 50 ms."
    )
    say(
        f"Memory: {measured['heap']['peak_mb']} MB peak, {measured['allocation']['mb_per_s']} MB/s allocated. "
        f"Garbage collection paused the game {gc['pauses']} times, {gc['pause_total_ms']} ms in total and "
        f"{gc['longest_pause_ms']} ms at most. The server started in {report['start_seconds']} s."
    )
    say("Most expensive mods, in ms per server tick. The total includes the game's own work that runs inside a mod's")
    say("code, so a high total with little of its own is a lead, not proof. Totals can overlap.")
    say("   total     own")
    profiled_ticks = report["server_analysis"]["meta"]["ticks"]
    for mod in slowest_mods(report["server_analysis"])[:10]:
        say(f"  {mod[PER_TICK]:6.2f}  {mod['server_thread_self'] / profiled_ticks:6.2f}  {mod['mod']}")


def slowest_mods(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    """Without the game, the loader and Java: nearly everything runs inside them."""
    mods = [mod for mod in analysis["mods"] if not mod.get("platform") and mod.get(PER_TICK)]
    return sorted(mods, key=lambda mod: -mod[PER_TICK])


def show_comparison(before: dict[str, Any], after: dict[str, Any]) -> None:
    say(f"\nCompared with the baseline from {before['time']} (version {before['version']}):")
    for warning in differences(before, after):
        say(f"  Warning: {warning}")
    for label, unit, path in (
        ("average tick", "ms", ("measured", "ticks", "mspt_avg")),
        ("p95 tick", "ms", ("measured", "ticks", "mspt_p95")),
        ("worst tick", "ms", ("measured", "ticks", "mspt_max")),
        ("over 50 ms", "ticks", ("measured", "ticks", "ticks_over_50ms")),
        ("GC pauses", "ms", ("measured", "gc", "pause_total_ms")),
        ("longest pause", "ms", ("measured", "gc", "longest_pause_ms")),
        ("allocation", "MB/s", ("measured", "allocation", "mb_per_s")),
        ("peak memory", "MB", ("measured", "heap", "peak_mb")),
        ("server start", "s", ("start_seconds",)),
    ):
        old, new = _at(before, path), _at(after, path)
        percent = f"  ({_percent(old, new):+.0f} %)" if old else ""
        say(f"  {label:13} {old:9.6g} -> {new:9.6g} {unit}{percent}")
    # The comparison by mod was made during the run, against the baseline of that moment.
    if after.get("baseline_time") == before["time"]:
        changed = changed_mods(after)
        if changed:
            say("  Biggest changes by mod (total ms per server tick):")
        for mod in changed[:8]:
            say(f"    {mod['server_thread_per_tick_delta']:+6.2f}  {mod['mod']}")
    for line in pack_changes(before, after):
        say(f"  {line}")
    say("  Result: " + ("SLOWER than the baseline." if is_slower(before, after) else "no clear slowdown."))


def changed_mods(report: dict[str, Any]) -> list[dict[str, Any]]:
    """The mods whose time per tick changed, largest change first. Smaller changes than this are noise."""
    delta = "server_thread_per_tick_delta"
    analyses = (report["analysis"], report.get("server_analysis", {"mods": []}))
    platform = {mod["mod"] for analysis in analyses for mod in analysis["mods"] if mod.get("platform")}
    mods = [m for m in report["comparison"]["mods"] if m["mod"] not in platform and abs(m.get(delta) or 0) >= 0.05]
    return sorted(mods, key=lambda m: -abs(m[delta]))


def pack_changes(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """What was added to the pack, removed from it and updated since the baseline."""
    old, new = set(before["mods"]), set(after["mods"])
    lines = [
        f"{label} since the baseline ({len(names)}): {', '.join(sorted(names))}"
        for label, names in (("Added", new - old), ("Removed", old - new))
        if names
    ]
    if "mod_files" not in before or "mod_files" not in after:
        return [*lines, "Updated mods are unknown: one of the reports is from before versions were saved."]
    was, now = before["mod_files"], after["mod_files"]
    updated = [f"  {name}: {was[name]} -> {now[name]}" for name in sorted(old & new) if was[name] != now[name]]
    return [*lines, f"Updated since the baseline ({len(updated)}):", *updated] if updated else lines


def differences(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """Reasons why these two runs may differ for another cause than the pack."""
    found = []
    if _packops(before)["sha256"] != _packops(after)["sha256"]:
        found.append("the Packops build changed, so a difference may come from Packops and not the pack.")
    for key, label in (("spark", "spark"), ("loader", "the loader"), ("load", "the load"), ("seconds", "the duration")):
        if before[key] != after[key]:
            found.append(f"{label} is not the same in both runs.")
    if before["jvm"] != after["jvm"]:
        found.append(f"the Java options changed from '{shlex.join(before['jvm'])}' to '{shlex.join(after['jvm'])}'.")
    cpus = os.cpu_count() or 1
    for run, name in ((before, "baseline"), (after, "latest run")):
        if run["busy_cpus_before"] > cpus / 4:
            found.append(f"the computer was busy before the {name} ({run['busy_cpus_before']} of {cpus} CPUs in use).")
    return found


def _packops(report: dict[str, Any]) -> dict[str, str]:
    """Packops was called Questy in reports from before 2026-12-24."""
    return report["packops"] if "packops" in report else report["questy"]


def is_slower(before: dict[str, Any], after: dict[str, Any]) -> bool:
    old, new = before["measured"]["ticks"]["mspt_avg"], after["measured"]["ticks"]["mspt_avg"]
    return new - old > SLOWER_BY_MS and _percent(old, new) > SLOWER_BY_PERCENT


def _at(report: dict[str, Any], path: tuple[str, ...]) -> float:
    value: Any = report
    for key in path:
        value = value[key]
    return value


def _percent(old: float, new: float) -> float:
    return 100.0 * (new - old) / old if old else 0.0


def _read(path: Path) -> dict[str, Any] | None:
    return json.loads(path.read_text()) if path.is_file() else None


def _write(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")


# --- inspect -------------------------------------------------------------------------------------


def _endpoint(pack: Pack) -> Path:
    return pack.run_dir("inspect.json")


def _is_inspect(pack: Pack, pid: int) -> bool:
    try:
        command = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    return b"inspect" in command and pack.slug.encode() in command


def _running(pack: Pack) -> dict[str, Any] | None:
    """How to reach the inspect server. A killed command leaves its file behind, so its process has to exist too."""
    endpoint = _read(_endpoint(pack))
    return endpoint if endpoint and _is_inspect(pack, endpoint.get("pid", 0)) else None


def stop_inspect(pack: Pack) -> None:
    """Ends `just inspect` as Ctrl-C does, so the server saves and stops by itself."""
    endpoint = _running(pack)
    if endpoint is None:
        raise SetupError(f"No inspect server is running for {pack.slug}.")
    os.kill(endpoint["pid"], signal.SIGTERM)
    deadline = time.monotonic() + 60
    while _is_inspect(pack, endpoint["pid"]):
        check(time.monotonic() < deadline, "The inspect server is still stopping after 60 s.")
        time.sleep(0.25)
    say("Stopped. Quest edits are kept for the next start.")


def inspect_mods(pack: Pack) -> list[Path]:
    """Packops, and spark if the pack does not have it itself."""
    if not packops.supports(pack):
        raise SetupError(f"Packops only supports Minecraft {' '.join(packops.SUPPORTED)}.")
    return _without_included(pack, [mod for mod in (pinned_mod(pack, "spark"), packops.latest_jar()) if mod])


def install_inspect_server(
    pack: Pack, port: int, mcp_port: int, mods: list[Path], questpack: str | None, fresh_quests: bool
) -> str:
    """The server with the pack's quests and the edits of the last session. Returns the log line of Packops."""
    folder = pack.run_dir("inspect")
    session, edits = quests.start(pack, questpack, fresh_quests)
    install_server(pack, folder, port, WORLD, fresh=False, mods=mods)
    session.sync(edits)
    return packops.configure(folder, mcp_port, session.questpack)


def inspect(pack: Pack, questpack: str | None = None, fresh_quests: bool = False) -> int:
    """Keeps a server with Packops and spark running until it is interrupted."""
    mods = inspect_mods(pack)
    export(pack)
    folder, port, mcp_port = pack.run_dir("inspect"), free_port(), packops.inspect_port()
    with locked(pack.run_dir(".inspect.lock")):
        require_unused(folder)
        listening = install_inspect_server(pack, port, mcp_port, mods, questpack, fresh_quests)
        with Server(pack, folder, folder / "logs" / "inspect.log") as server:
            server.wait_for(listening, 300, "Packops start")
            server.wait_until_ready()
            _endpoint(pack).write_text(json.dumps({"mcp_port": mcp_port, "game_port": port, "pid": os.getpid()}))
            try:
                say(f"Server at 127.0.0.1:{port}, Packops at http://127.0.0.1:{mcp_port}/mcp")
                say(f"Try: bin/packops {pack.slug} packops_status. Stop with Ctrl-C, or: just inspect-stop {pack.slug}")
                while server.process.poll() is None:
                    time.sleep(0.5)
            finally:
                _endpoint(pack).unlink(missing_ok=True)
            raise CheckFailed(f"The server stopped by itself. Log: {server.log}")


def _client(pack: Pack) -> packops.Client:
    """Finds the running game of this pack that has Packops, however it was started."""
    for folder in (pack.run_dir("inspect"), pack.run_dir("mcp-client")):
        port = packops.configured_port(folder)
        if port and game_in(folder):
            return packops.Client(port)
    raise SetupError(f"No game with Packops to ask. Install its server with: just prepare {pack.slug} --server")


def call_tool(pack: Pack, tool: str | None, arguments: str) -> None:
    """bin/packops: lists the tools, or calls one and prints its answer as JSON."""
    client = _client(pack)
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
    found = next((item for item in _client(pack).tools() if item["name"] == tool), None)
    if found is None:
        raise SetupError(f"Packops has no tool {tool} on this server. List them with: bin/packops {pack.slug}")
    say(json.dumps(found, indent=2, ensure_ascii=False))


def show_skill(pack: Pack, name: str) -> None:
    say(_client(pack).skill(name))
