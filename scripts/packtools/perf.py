"""Test level 5: tick times, memory and a spark profile under a fixed load. Also `inspect`."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from . import questy
from .build import export
from .core import PERF, ROOT, CheckFailed, Pack, SetupError, check, file_hash, pinned_mod, say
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
    """Runs level 5. A slowdown is reported but does not fail the command."""
    spark = pinned_mod(pack, "spark")
    if spark is None:
        raise SetupError(f"testing/mods.json has no spark for {pack.mc_version} {pack.loader[0]}.")
    if not questy.supports(pack):
        raise SetupError(
            f"Questy only supports Minecraft {' '.join(questy.SUPPORTED)}, so this pack has no level 5 yet."
        )
    jar = questy.latest_jar()
    export(pack)

    results = PERF / pack.slug
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder, port, mcp_port = pack.run_dir("profile"), free_port(), free_port()
    with locked(pack.run_dir(".profile.lock")):
        install_server(pack, folder, port, WORLD, fresh=True, mods=_without_included(pack, [spark, jar]))
        listening = questy.configure(folder, mcp_port)
        # Questy reads saved profiles from here, so the baseline has to be there too.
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
            "questy": questy.describe(jar),
            "spark": file_hash(spark, "sha256"),
            "seconds": seconds,
            "load": factor,
            "busy_cpus_before": busy_cpus(),
        }
        say(f"[{pack.slug}] starting the server with spark and {jar.name}...")
        started = time.monotonic()
        with Server(pack, folder, results / f"{stamp}.log", SPARK_ENV) as server:
            report["jvm"] = server.jvm
            server.wait_for(listening, 300, "Questy start")
            server.wait_until_ready()
            report["start_seconds"] = round(time.monotonic() - started, 1)
            client = questy.Client(mcp_port)
            load = Load(server, factor)
            load.prepare()
            say(f"[{pack.slug}] warming up, then measuring for {seconds} s and profiling for {seconds} s...")
            load.run(WARM_UP)

            waiting = client.begin("questy_perf_measure", seconds + 90, seconds=seconds, settle_s=0, label=stamp)
            load.run(seconds)
            report["measured"] = client.end(waiting, "questy_perf_measure")

            client.call("questy_spark_start", label=stamp, duration_s=min(seconds + 60, 600))
            load.run(seconds)
            stopped = client.call("questy_spark_stop", timeout=300)
            report["analysis"] = stopped["analysis"]
            if baseline:
                report["baseline_time"] = baseline["time"]
                report["comparison"] = client.call(
                    "questy_spark_compare", timeout=300, before="baseline.sparkprofile", after=stopped["file"]
                )
            report["world"] = client.call("questy_world_stats", timeout=60)
            server.stop()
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
    ticks, measured = report["measured"]["ticks"], report["measured"]
    say(
        f"[{report['pack']}] tick time: {ticks['mspt_avg']} ms average, {ticks['mspt_p95']} ms p95, "
        f"{ticks['mspt_max']} ms worst. Peak memory: {measured['heap']['peak_mb']} MB."
    )
    say("Most expensive mods (share of profiled time):")
    for mod in report["analysis"]["mods"][:10]:
        say(f"  {mod['self_pct']:6.2f} %  {mod['mod']}")


def show_comparison(before: dict[str, Any], after: dict[str, Any]) -> None:
    say(f"\nCompared with the baseline from {before['time']} (version {before['version']}):")
    for warning in differences(before, after):
        say(f"  Warning: {warning}")
    for key, label in (("mspt_avg", "average tick"), ("mspt_p95", "p95 tick"), ("mspt_max", "worst tick")):
        old, new = before["measured"]["ticks"][key], after["measured"]["ticks"][key]
        say(f"  {label:13} {old:8.2f} ms -> {new:8.2f} ms  ({_percent(old, new):+.0f} %)")
    old, new = before["measured"]["heap"]["peak_mb"], after["measured"]["heap"]["peak_mb"]
    say(f"  {'peak memory':13} {old:8} MB -> {new:8} MB  ({_percent(old, new):+.0f} %)")
    # The comparison by mod was made during the run, against the baseline of that moment.
    same_baseline = after.get("baseline_time") == before["time"]
    changed = after["comparison"]["mods"] if same_baseline else []
    if changed:
        say("  Biggest changes by mod (percentage points of profiled time):")
        for mod in sorted(changed, key=lambda m: -abs(m["self_pct_delta"]))[:8]:
            say(f"    {mod['self_pct_delta']:+6.2f}  {mod['mod']}")
    say("  Result: " + ("SLOWER than the baseline." if is_slower(before, after) else "no clear slowdown."))


def differences(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """Reasons why these two runs may differ for another cause than the pack."""
    found = []
    if before["questy"]["sha256"] != after["questy"]["sha256"]:
        found.append("the Questy build changed, so a difference may come from Questy and not the pack.")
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


def is_slower(before: dict[str, Any], after: dict[str, Any]) -> bool:
    old, new = before["measured"]["ticks"]["mspt_avg"], after["measured"]["ticks"]["mspt_avg"]
    return new - old > SLOWER_BY_MS and _percent(old, new) > SLOWER_BY_PERCENT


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


def inspect(pack: Pack) -> int:
    """Keeps a server with Questy and spark running until it is interrupted."""
    if not questy.supports(pack):
        raise SetupError(f"Questy only supports Minecraft {' '.join(questy.SUPPORTED)}.")
    spark, jar = pinned_mod(pack, "spark"), questy.latest_jar()
    export(pack)
    folder, port, mcp_port = pack.run_dir("inspect"), free_port(), free_port()
    with locked(pack.run_dir(".inspect.lock")):
        mods = _without_included(pack, [mod for mod in (spark, jar) if mod])
        install_server(pack, folder, port, {**WORLD, "max-tick-time": "60000"}, fresh=False, mods=mods)
        listening = questy.configure(folder, mcp_port)
        with Server(pack, folder, folder / "logs" / "inspect.log") as server:
            server.wait_for(listening, 300, "Questy start")
            server.wait_until_ready()
            _endpoint(pack).write_text(json.dumps({"mcp_port": mcp_port, "game_port": port}))
            try:
                say(f"Server at 127.0.0.1:{port}, Questy at http://127.0.0.1:{mcp_port}/mcp")
                say(f"Try: bin/questy {pack.slug} questy_status. Press Ctrl-C to stop.")
                while server.process.poll() is None:
                    time.sleep(0.5)
            finally:
                _endpoint(pack).unlink(missing_ok=True)
            raise CheckFailed(f"The server stopped by itself. Log: {server.log}")


def call_tool(pack: Pack, tool: str | None, arguments: str) -> None:
    """bin/questy: lists the tools, or calls one and prints its answer as JSON."""
    endpoint = _read(_endpoint(pack))
    if endpoint is None:
        raise SetupError(f"No server to ask. Start one with: just inspect {pack.slug}")
    client = questy.Client(endpoint["mcp_port"])
    if tool is None:
        for item in client.tools():
            say(f"{item['name']}: {item.get('description', '')}")
        return
    try:
        values = json.loads(arguments)
    except ValueError as error:
        raise SetupError(f"The arguments must be JSON, such as '{{\"seconds\": 30}}': {error}") from error
    check(isinstance(values, dict), "The arguments must be a JSON object.")
    say(json.dumps(client.call(tool, timeout=660, **values), indent=2))
