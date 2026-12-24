"""FPS, memory and time per mod of the game client, in the same scene each run.

headlessmc-mcp launches and controls the game. This builds the scene, measures and compares.
"""

from __future__ import annotations

import json
import re
import shutil
import statistics
import struct
import time
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from . import packops, perf, prepare
from .build import export
from .clients import require_no_client, require_unused
from .core import PERF, ROOT, CheckFailed, Pack, SetupError, check, pinned_mod, say
from .instance import install_client, install_server, locked, remove_broken_version
from .jvm import CLIENT_FILE, CLIENT_MEMORY, read_options, require_free_memory, write_options
from .levels import require_display, write_client_options
from .mcp import FILES, Session
from .process import Server, free_port

SAVE = "packtools-profile"
OPTIONS = {"enableVsync": "false", "maxFps": "260", "renderDistance": "12", "simulationDistance": "8"}
VIEW_CHUNKS = 14  # a little more than renderDistance, so that no terrain is generated while measuring
# As perf.SPARK_ENV, but HeadlessMC does not pass environment variables on to the game.
SPARK_OPTION = "-Dspark.backgroundProfiler=false"
CENTRE = perf.AREA // 2
WARM_UP = 60
RENDER_THREAD, SERVER_THREAD = "Render thread", "Server thread"

# Screens that close by themselves while a world opens.
LOADING = re.compile(r"Loading|Receiving|Progress|GenericMessage|Connect|DatapackLoad")
STUCK_SECONDS = 20
OPEN_SECONDS = 300
LOAD_SECONDS = 120

# A slowdown is reported above this. A first guess: tune it on real packs.
SLOWER_BY_PERCENT = 15.0
# Uncapped, the FPS always varies more than this.
LIMITED_WITHIN = 2


def profile(pack: Pack, seconds: int, factor: int, save_baseline: bool) -> None:
    """Profiles the client. A slowdown is reported but does not fail the command."""
    spark = pinned_mod(pack, "spark")
    if spark is None:
        raise SetupError(f"testing/mods.json has no spark for {pack.mc_version} {pack.loader[0]}.")
    mods = perf.inspect_mods(pack)
    require_display()
    prepare.require_login()
    prepare.place_control_mod(pack)
    jvm = read_options(pack.dir / CLIENT_FILE, CLIENT_MEMORY)
    require_no_client()
    require_free_memory(jvm)

    results = PERF / pack.slug / "client"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder, name = pack.run_dir("profile-client"), f"{pack.slug}-profile"
    log = folder / "logs" / "latest.log"
    # The world is built in the folder of the server profile, so that lock covers both.
    with locked(pack.run_dir(".profile.lock")):
        require_unused(folder)
        export(pack)
        say(f"[{pack.slug}] building the world...")
        world = build_world(pack, factor)
        install_client(pack, folder, fresh=True, mods=mods)
        shutil.move(world, folder / "saves" / SAVE)
        write_client_options(folder, OPTIONS)
        write_options(folder / CLIENT_FILE, [*jvm, SPARK_OPTION])
        port = free_port()
        packops.configure(folder, port)
        remove_broken_version(FILES / "minecraft" / "versions", pack.mc_version)
        prepare.register(pack, "profile", name, folder)

        report: dict[str, Any] = {
            **perf.describe(pack, mods[-1], spark, seconds, factor),
            "time": stamp,
            "jvm": jvm,
            "options": OPTIONS,
        }
        with Session() as session:
            say(f"[{pack.slug}] starting the client. Keep its window visible: a covered window can run slower.")
            started = time.monotonic()
            game = launch(session, name)
            report["start_seconds"] = round(time.monotonic() - started, 1)
            client = packops.Client(port)
            started = time.monotonic()
            open_world(client)
            wait_for_world(lambda: json.loads(session.call("get_state", instance=game)))
            report["world_seconds"] = round(time.monotonic() - started, 1)
            say(
                f"[{pack.slug}] warming up for {WARM_UP} s, then measuring for {seconds} s "
                f"and profiling for {seconds} s..."
            )
            time.sleep(WARM_UP)
            results.mkdir(parents=True, exist_ok=True)
            picture = results / f"{stamp}.png"
            shutil.copyfile(screenshot(session, game), picture)
            report["window"] = list(png_size(picture))

            waiting = client.begin("packops_perf_measure", seconds + 90, seconds=seconds, settle_s=0, label=stamp)
            report["fps"] = read_fps(session, game, seconds)
            report["measured"] = client.end(waiting, "packops_perf_measure")

            client.call(
                "packops_spark_start",
                label=stamp,
                duration_s=min(seconds + 60, 600),
                threads=[RENDER_THREAD, SERVER_THREAD],
            )
            profiled = read_fps(session, game, seconds)
            stopped = client.call("packops_spark_stop", timeout=300, thread=RENDER_THREAD, top=100)
            report["profiled_fps"] = profiled
            report["analysis"] = stopped["analysis"]
            report["mods_per_frame"] = per_frame(stopped["analysis"], statistics.mean(profiled))
            report["world"] = client.call("packops_world_stats", timeout=60)
            session.call("stop_instance", instance=game)
            session.call("wait_for", 70, instance=game, condition="exit", timeoutSeconds=60)
        report["graphics"] = graphics(log)
        report["shaders"] = shaders(folder)
        shutil.copyfile(log, results / f"{stamp}.log")
        shutil.copyfile(folder / "config" / "spark" / stopped["file"], results / f"{stamp}.sparkprofile")

    baseline = perf.read_report(results / "baseline.json")
    perf.write_report(results / f"{stamp}.json", report)
    perf.write_report(results / "latest.json", report)
    if save_baseline or not baseline:
        perf.write_report(results / "baseline.json", report)
        say(f"[{pack.slug}] saved as the baseline of the client.")
    show(report)
    if baseline:
        show_comparison(baseline, report)
    say(f"Report: {(results / f'{stamp}.json').relative_to(ROOT)}, with the scene in {stamp}.png")


def compare(pack: Pack) -> None:
    results = PERF / pack.slug / "client"
    baseline, latest = perf.read_report(results / "baseline.json"), perf.read_report(results / "latest.json")
    if not baseline or not latest:
        raise SetupError(f"{pack.slug} has no client results yet. Run: just profile {pack.slug} --client")
    if baseline["time"] == latest["time"]:
        raise SetupError(f"The latest run is the baseline. Run just profile {pack.slug} --client again.")
    show_comparison(baseline, latest)


# --- the scene -----------------------------------------------------------------------------------


def build_world(pack: Pack, factor: int) -> Path:
    """A world with the mobs of the server profile, and the player's place among them.

    The server makes it, because a world that Packops creates allows no commands.
    """
    folder = pack.run_dir("profile")
    install_server(pack, folder, free_port(), {**perf.WORLD, "gamemode": "creative"}, fresh=True)
    with Server(pack, folder, folder / "logs" / "world.log", perf.SPARK_ENV) as server:
        server.wait_until_ready()
        areas = view_areas()
        for area in areas:
            server.send(f"forceload add {area}")
        # The server only answers once all of it is generated.
        server.run("forceload query", "force loaded", 420)
        for area in areas:
            server.send(f"forceload remove {area}")
        perf.Load(server, factor).prepare()
        server.send("gamerule spawnRadius 0")
        server.run(
            f"execute positioned {CENTRE} 0 {CENTRE} positioned over motion_blocking run setworldspawn ~ ~ ~ 0",
            "Set the world spawn point",
        )
        server.stop()
    world = folder / "world"
    check((world / "level.dat").is_file(), f"The server saved no world in {world}.")
    return world


def view_areas() -> list[str]:
    """What the player sees, in the block coordinates of four `forceload add`, which takes 256 chunks at most."""
    middle = CENTRE // 16
    halves = ((middle - VIEW_CHUNKS, middle - 1), (middle, middle + VIEW_CHUNKS))
    return [f"{x1 * 16} {z1 * 16} {x2 * 16} {z2 * 16}" for x1, x2 in halves for z1, z2 in halves]


# --- the game ------------------------------------------------------------------------------------


def launch(session: Session, name: str) -> str:
    """Returns the instance id, once the title screen shows."""
    try:
        answer = session.call("launch_client", 660, profile=name, headless=False, offline=True, timeoutSeconds=600)
    except CheckFailed as error:
        # The reason of a refusal is only in the log of the instance.
        number = re.search(r"instance (\d+)", str(error))
        if number is None:
            raise
        raise CheckFailed(f"{error}\n{session.call('instance_log', instance=number[1], lines=30)}") from error
    number = re.search(r"instance (\d+)", answer)
    check(number is not None, f"launch_client gave no instance: {answer}")
    assert number is not None
    return number[1]


def open_world(client: packops.Client) -> None:
    """The title screen shows, and Packops listens, a little before the game can open a world."""
    deadline = time.monotonic() + LOAD_SECONDS
    while True:
        try:
            client.call("packops_join_world", target=SAVE)
            return
        except CheckFailed as error:
            early = "CLIENT_LOADING" in str(error) or "does not answer" in str(error)
            if not early or time.monotonic() > deadline:
                raise
        time.sleep(1)


def wait_for_world(state: Callable[[], dict[str, Any]]) -> None:
    """Until the player is in the world and the loading screen is closed. Names a screen that waits for an answer."""
    started = since = time.monotonic()
    last = None
    while True:
        now = state()
        screen = now["screen"]
        if now["inWorld"] and screen is None:
            return
        if screen != last:
            last, since = screen, time.monotonic()
        waiting = screen is not None and not LOADING.search(screen) and time.monotonic() - since > STUCK_SECONDS
        if waiting or time.monotonic() - started > OPEN_SECONDS:
            raise CheckFailed(f"The world did not open. The game shows the screen {screen}.")
        time.sleep(1)


def read_fps(session: Session, game: str, seconds: int) -> list[int]:
    """The FPS once per second. The game itself only counts it that often."""
    values, start = [], time.monotonic()
    for step in range(1, seconds + 1):
        time.sleep(max(0.0, start + step - time.monotonic()))
        values.append(parse_fps(session.call("game_command", instance=game, command="metrics client.fps")))
    return values


def parse_fps(answer: str) -> int:
    found = re.search(r"client\.fps\W+(\d+)", answer)
    check(found is not None, f"The game did not tell its FPS: {answer}")
    assert found is not None
    return int(found[1])


def screenshot(session: Session, game: str) -> Path:
    answer = session.call("game_command", instance=game, command="screenshot")
    found = re.search(r"Saved screenshot to (.+\.png)", answer)
    check(found is not None, f"The game saved no screenshot: {answer}")
    assert found is not None
    return Path(found[1])


def png_size(file: Path) -> tuple[int, int]:
    """Width and height. The desktop decides the size of the window, so this is what was really drawn."""
    width, height = struct.unpack(">II", file.read_bytes()[16:24])
    return width, height


def graphics(log: Path) -> str:
    found = re.search(r"GL info: (.+)", log.read_text(errors="replace"))
    return found[1].strip() if found else "unknown"


def shaders(folder: Path) -> str:
    """The shader pack that Iris drew with."""
    file = folder / "config" / "iris.properties"
    if not file.is_file():
        return "none"
    values = dict(line.split("=", 1) for line in file.read_text().splitlines() if "=" in line and line[0] != "#")
    on = values.get("enableShaders", "true").strip() == "true"
    return (values.get("shaderPack", "").strip() if on else "") or "none"


# --- the results ---------------------------------------------------------------------------------


def per_frame(analysis: dict[str, Any], fps: float) -> dict[str, dict[str, float]]:
    """Milliseconds per frame of each mod on the render thread, slowest first.

    Packops only divides by server ticks, so this divides the time by the frames in the same window.
    """
    frames = max(1.0, fps * analysis["meta"]["duration_ms"] / 1000)
    # Without the game, the loader and Java: nearly everything runs inside them.
    mods = [mod for mod in analysis["mods"] if not mod.get("platform") and mod["inclusive"]]
    return {
        mod["mod"]: {"total": round(mod["inclusive"] / frames, 3), "own": round(mod["self"] / frames, 3)}
        for mod in sorted(mods, key=lambda mod: -mod["inclusive"])
    }


def is_limited(fps: list[int]) -> bool:
    """A steady FPS comes from a limit, such as the refresh rate of the screen."""
    value, times = Counter(fps).most_common(1)[0]
    near = sum(abs(other - value) <= LIMITED_WITHIN for other in fps)
    return value >= 30 and times > 1 and near >= 0.9 * len(fps)


def show(report: dict[str, Any]) -> None:
    fps, measured = report["fps"], report["measured"]
    gc = measured["gc"]
    say(
        f"[{report['pack']}] FPS: {statistics.mean(fps):.0f} average, {statistics.median(fps):.0f} median, "
        f"{min(fps)} in the worst second. Window {report['window'][0]} x {report['window'][1]}, "
        f"shaders: {report['shaders']}."
    )
    if is_limited(fps):
        say("  Warning: the FPS hardly changed, so something limits it, such as the screen or the driver.")
    say(
        f"Memory: {measured['heap']['peak_mb']} MB peak, {measured['allocation']['mb_per_s']} MB/s allocated. "
        f"Garbage collection paused the game {gc['pauses']} times, {gc['pause_total_ms']} ms in total and "
        f"{gc['longest_pause_ms']} ms at most."
    )
    say(
        f"The client started in {report['start_seconds']} s and opened the world in {report['world_seconds']} s. "
        f"The world took {measured['ticks']['mspt_avg']} ms per tick."
    )
    say("Most expensive mods, in ms per frame on the render thread. The total includes the game's own work that runs")
    say("inside a mod's code, so a high total with little of its own is a lead, not proof. Totals can overlap.")
    say("   total     own")
    for name, spent in list(report["mods_per_frame"].items())[:10]:
        say(f"  {spent['total']:6.2f}  {spent['own']:6.2f}  {name}")


def show_comparison(before: dict[str, Any], after: dict[str, Any]) -> None:
    say(f"\nCompared with the baseline of the client from {before['time']} (version {before['version']}):")
    if before["window"] != after["window"]:
        say(f"  Not compared: the window was {_size(before)} and is now {_size(after)}. FPS depends on its size.")
        say("  Save a new baseline, or give the window its old size back.")
        return
    for warning in differences(before, after):
        say(f"  Warning: {warning}")
    rows: tuple[tuple[str, str, Callable[[dict[str, Any]], float]], ...] = (
        ("average FPS", "", lambda run: statistics.mean(run["fps"])),
        ("median FPS", "", lambda run: statistics.median(run["fps"])),
        ("worst second", "FPS", lambda run: min(run["fps"])),
        ("average tick", "ms", lambda run: run["measured"]["ticks"]["mspt_avg"]),
        ("GC pauses", "ms", lambda run: run["measured"]["gc"]["pause_total_ms"]),
        ("longest pause", "ms", lambda run: run["measured"]["gc"]["longest_pause_ms"]),
        ("allocation", "MB/s", lambda run: run["measured"]["allocation"]["mb_per_s"]),
        ("peak memory", "MB", lambda run: run["measured"]["heap"]["peak_mb"]),
        ("client start", "s", lambda run: run["start_seconds"]),
    )
    for label, unit, value in rows:
        old, new = value(before), value(after)
        percent = f"  ({perf.percent(old, new):+.0f} %)" if old else ""
        say(f"  {label:13} {old:9.5g} -> {new:9.5g} {unit}{percent}")
    changed = changed_mods(before, after)
    if changed:
        say("  Biggest changes by mod (total ms per frame):")
    for name, delta in changed[:8]:
        say(f"    {delta:+6.2f}  {name}")
    for line in perf.pack_changes(before, after):
        say(f"  {line}")
    say("  Result: " + ("SLOWER than the baseline." if is_slower(before, after) else "no clear slowdown."))


def _size(report: dict[str, Any]) -> str:
    return " x ".join(str(side) for side in report["window"])


def differences(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """Reasons why these two runs may differ for another cause than the pack."""
    found = perf.differences(before, after)
    for key, label in (("graphics", "the graphics card or driver"), ("shaders", "the shader pack")):
        if before[key] != after[key]:
            found.append(f"{label} changed from '{before[key]}' to '{after[key]}'.")
    if before["options"] != after["options"]:
        found.append("the video options of the profile are not the same in both runs.")
    if is_limited(before["fps"]) or is_limited(after["fps"]):
        found.append("something limits the FPS, which hides differences.")
    return found


def changed_mods(before: dict[str, Any], after: dict[str, Any]) -> list[tuple[str, float]]:
    """The mods whose time per frame changed, largest change first. Smaller changes than this are noise."""
    old, new = before["mods_per_frame"], after["mods_per_frame"]
    deltas = {
        name: new.get(name, {"total": 0.0})["total"] - old.get(name, {"total": 0.0})["total"] for name in old | new
    }
    changed = [(name, delta) for name, delta in deltas.items() if abs(delta) >= 0.05]
    return sorted(changed, key=lambda item: -abs(item[1]))


def is_slower(before: dict[str, Any], after: dict[str, Any]) -> bool:
    return perf.percent(statistics.mean(before["fps"]), statistics.mean(after["fps"])) < -SLOWER_BY_PERCENT
