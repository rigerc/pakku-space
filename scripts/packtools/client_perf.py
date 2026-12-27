"""FPS, memory and tick times of the game client, in the same scene each run.

headlessmc-mcp launches the game and reads its FPS. This builds the scene, measures and compares.
Packops only opens the world, which headlessmc-mcp cannot do by name.
"""

from __future__ import annotations

import json
import re
import shutil
import statistics
import struct
import time
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from . import packops, perf, prepare, resource_packs, scene, spark, spark_perf, worlds
from .build import export_if_changed
from .clients import require_no_client, require_unused
from .core import ROOT, CheckFailed, Pack, check, say
from .instance import install_client, locked, remove_broken_version
from .jvm import CLIENT_FILE, CLIENT_MEMORY, read_options, require_free_memory, write_options
from .levels import require_display, write_client_options
from .mcp import FILES, Session
from .process import free_port

SAVE = "packtools-profile"
OPTIONS = {"enableVsync": "false", "maxFps": "260", "renderDistance": "12", "simulationDistance": "8"}
WARM_UP = 60
LOADING_THREADS = 48

# Screens that close by themselves while a world opens.
LOADING = re.compile(r"Loading|Receiving|Progress|GenericMessage|Connect|DatapackLoad")
STUCK_SECONDS = 20
OPEN_SECONDS = 300
LOAD_SECONDS = 120

# A slowdown is reported above this. A first guess: tune it on real packs.
SLOWER_BY_PERCENT = 15.0
# Uncapped, the FPS always varies more than this.
LIMITED_WITHIN = 2


def profile(
    pack: Pack,
    seconds: int,
    factor: int,
    save_baseline: bool,
    world: Path | None = None,
    with_spark: bool = False,
    new_scene: bool = False,
) -> None:
    """Profiles the client. A slowdown is reported but does not fail the command.

    With spark, it first measures as usual while spark does nothing, and then records the time per mod.
    """
    played = worlds.read(world) if world else None
    jar = packops.jar_for(pack)
    mods = [jar, *(spark.mods(pack) if with_spark else [])]
    require_display()
    prepare.require_login()
    prepare.place_control_mod(pack)
    jvm = read_options(pack.dir / CLIENT_FILE, CLIENT_MEMORY)
    require_no_client()
    require_free_memory(jvm)

    normal = perf.results_folder(pack, True, world)
    results = normal / "spark" if with_spark else normal
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder, name = pack.run_dir("profile-client"), f"{pack.slug}-profile"
    log = folder / "logs" / "latest.log"
    phases = perf.Phases()
    # A new world is built in the folder of the server profile, so that lock covers both.
    with locked(pack.run_dir(".profile.lock")):
        require_unused(folder)
        phases.start("export")
        export_if_changed(pack)
        phases.start("world")
        kept = None if played else scene.get(pack, factor, new_scene)
        phases.start("install")
        install_client(pack, folder, fresh=True, mods=mods)
        if played:
            worlds.copy(played, folder / "saves" / SAVE)
        elif kept:
            worlds.copy_files(kept.world, folder / "saves" / SAVE)
        known_packs = resource_packs.reuse(pack, folder)
        write_client_options(folder, OPTIONS | known_packs)
        add_loading_threads(folder)
        write_options(folder / CLIENT_FILE, [*jvm, perf.GC_OPTION, *(spark.OPTIONS if with_spark else ())])
        port = free_port()
        packops.configure(folder, port)
        remove_broken_version(FILES / "minecraft" / "versions", pack.mc_version)
        prepare.register(pack, "profile", name, folder)

        report: dict[str, Any] = {
            **perf.describe(pack, perf.FORMAT, perf.tick_settings(seconds, factor, played)),
            "packops": packops.describe(jar),
            "time": stamp,
            "jvm": jvm,
            "options": OPTIONS,
            "scene": kept.id if kept else None,
            "spark": with_spark,
        }
        phases.start("start")
        with Session() as session:
            say(f"[{pack.slug}] starting the client. Keep its window visible: a covered window can run slower.")
            started = time.monotonic()
            game = session.start("launch_client", profile=name, headless=False, offline=True, timeoutSeconds=600)
            report["start_seconds"] = round(time.monotonic() - started, 1)
            client = packops.Client(port)
            phases.start("open world")
            started = time.monotonic()
            try:
                open_world(client)
                wait_for_world(lambda: read_state(session, game))
            except CheckFailed as error:
                # A world can need a mod that has left the pack.
                hint = "\nIf the pack's mods changed since the world was made, try --new-scene." if kept else ""
                raise CheckFailed(f"{error}{hint}") from error
            report["world_seconds"] = round(time.monotonic() - started, 1)
            say(f"[{pack.slug}] warming up for {WARM_UP} s, then measuring for {seconds} s...")
            phases.start("warm-up")
            time.sleep(WARM_UP)
            phases.start("measure")
            results.mkdir(parents=True, exist_ok=True)
            picture = results / f"{stamp}.png"
            shutil.copyfile(screenshot(session, game), picture)
            report["window"] = list(png_size(picture))

            memory_log = perf.MemoryLog(folder)
            samples = [read_state(session, game) for _ in every_second(seconds)]
            report["memory"] = memory_log.summary()
            require_no_screen(samples)
            report["fps"] = fps_of(samples)
            ticks = [state["metrics"]["server.integrated"]["mspt"] for state in samples]
            report["ticks"] = {"average": round(statistics.mean(ticks), 2), "worst": round(max(ticks), 2)}
            report["entities"] = samples[-1]["metrics"]["world.entities"]

            saved = results / f"{stamp}.sparkprofile"
            if with_spark:
                say(f"[{pack.slug}] recording for {seconds} s with spark...")
                phases.start("record")
                console = spark_perf.ClientConsole(session, game, folder)
                console.start_spark()
                samples = [read_state(session, game) for _ in every_second(seconds)]
                console.save_spark(saved)
                require_no_screen(samples)
                report["spark_fps"] = fps_of(samples)
            phases.start("stop")
            session.call("stop_instance", instance=game)
            session.call("wait_for", 70, instance=game, condition="exit", timeoutSeconds=60)
        if not known_packs:
            resource_packs.keep(pack, folder)
        report["graphics"] = graphics(log)
        report["shaders"] = shaders(folder)
        shutil.copyfile(log, results / f"{stamp}.log")
    report["phases"] = phases.seconds()

    if with_spark:
        times = spark.read(saved, spark.CLIENT_THREAD)
        perf.write_report(results / f"{stamp}.json", {**report, "profile": {"client": asdict(times)}})
        show(report)
        baseline = perf.read_report(normal / "baseline.json")
        if baseline:
            perf.compare_with(baseline, report, show_comparison)
        say("")
        spark.show(saved.relative_to(ROOT), times, client=True, fps=statistics.mean(report["spark_fps"]))
    else:
        perf.save(pack, results, report, save_baseline, show, show_comparison)
    perf.show_phases(report["phases"])
    say(f"The scene: {picture.relative_to(ROOT)}")


def compare(pack: Pack, world: Path | None = None) -> None:
    command = f"just profile {pack.slug} --client{perf.world_option(world)}"
    show_comparison(*perf.compared(perf.results_folder(pack, True, world), command, perf.FORMAT))


def add_loading_threads(folder: Path) -> None:
    """Makes it unlikely that headlessmc-mcp loses the game.

    Its bridge stops when the thread that started it ends. On NeoForge that is one of the threads that load the mods,
    and Java ends one of those per idle minute. With more of them, it is rarely the one that matters.
    """
    file = folder / "config" / "fml.toml"
    text = file.read_text() if file.is_file() else ""
    line = f"maxThreads = {LOADING_THREADS}"
    text, found = re.subn(r"(?m)^\s*maxThreads\s*=.*$", line, text)
    file.parent.mkdir(parents=True, exist_ok=True)
    # A new key has to come before the first table.
    file.write_text(text if found else f"{line}\n{text}")


# --- the game ------------------------------------------------------------------------------------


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


class GameBusy(CheckFailed):
    """The game did not tell its state in time."""


def wait_for_world(state: Callable[[], dict[str, Any]]) -> None:
    """Until the player is in the world and the loading screen is closed. Names a screen that waits for an answer."""
    started = since = time.monotonic()
    last = None
    while True:
        try:
            now = state()
        except GameBusy:
            # A big pack can freeze for longer than headlessmc-mcp waits, while it opens the world.
            if time.monotonic() - started > OPEN_SECONDS:
                raise
            time.sleep(1)
            since = time.monotonic()
            continue
        screen = now["screen"]
        if now["inWorld"] and screen is None:
            return
        if screen != last:
            last, since = screen, time.monotonic()
        waiting = screen is not None and not LOADING.search(screen) and time.monotonic() - since > STUCK_SECONDS
        if waiting or time.monotonic() - started > OPEN_SECONDS:
            raise CheckFailed(f"The world did not open. The game shows the screen {screen}.")
        time.sleep(1)


def read_state(session: Session, game: str) -> dict[str, Any]:
    answer = session.call("get_state", instance=game)
    try:
        return json.loads(answer)
    except json.JSONDecodeError as error:
        # headlessmc-mcp gives up after 10 seconds, and says so in plain text.
        raise GameBusy(f"The game did not tell its state: {answer.strip()[:500]}") from error


def fps_of(samples: list[dict[str, Any]]) -> list[int]:
    return [state["metrics"]["client.fps"] for state in samples]


def require_no_screen(samples: list[dict[str, Any]]) -> None:
    """In a played world the player can die, for example."""
    screens = sorted({state["screen"] for state in samples if state["screen"]})
    check(not screens, f"The game showed {', '.join(screens)} while measuring, so the result would be wrong.")


def every_second(seconds: int) -> Iterator[int]:
    """The game itself only counts its FPS once per second."""
    start = time.monotonic()
    for step in range(1, seconds + 1):
        time.sleep(max(0.0, start + step - time.monotonic()))
        yield step


def screenshot(session: Session, game: str) -> Path:
    try:
        answer = session.call("game_command", instance=game, command="screenshot")
    except CheckFailed as error:
        # The bridge of headlessmc-mcp can stop while the game runs. Only the output of the game says why.
        output = session.call("instance_log", instance=game, lines=2000)
        reasons = [line for line in output.splitlines() if "HMC-MCP-Bridge" in line]
        raise CheckFailed("\n".join([str(error), *(reasons or output.splitlines()[-20:])])) from error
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


def is_limited(fps: list[int]) -> bool:
    """A steady FPS comes from a limit, such as the refresh rate of the screen."""
    value, times = Counter(fps).most_common(1)[0]
    near = sum(abs(other - value) <= LIMITED_WITHIN for other in fps)
    return value >= 30 and times > 1 and near >= 0.9 * len(fps)


def show(report: dict[str, Any]) -> None:
    fps = report["fps"]
    say(
        f"[{report['pack']}] FPS: {statistics.mean(fps):.0f} average, {statistics.median(fps):.0f} median, "
        f"{min(fps)} in the worst second. Window {report['window'][0]} x {report['window'][1]}, "
        f"shaders: {report['shaders']}."
    )
    if is_limited(fps):
        say("  Warning: the FPS hardly changed, so something limits it, such as the screen or the driver.")
    perf.show_memory(report["memory"])
    say(
        f"The client started in {report['start_seconds']} s and opened the world in {report['world_seconds']} s. "
        f"The world took {report['ticks']['average']} ms per tick, with {report['entities']} entities in sight."
    )


ROWS: tuple[perf.Row, ...] = (
    ("average FPS", "", lambda run: statistics.mean(run["fps"])),
    ("median FPS", "", lambda run: statistics.median(run["fps"])),
    ("worst second", "FPS", lambda run: min(run["fps"])),
    ("average tick", "ms", lambda run: run["ticks"]["average"]),
    *perf.MEMORY_ROWS,
)


def show_comparison(before: dict[str, Any], after: dict[str, Any]) -> None:
    if before["window"] != after["window"]:
        say(f"Not compared: the window was {_size(before)} and is now {_size(after)}. FPS depends on its size.")
        say("Save a new baseline, or give the window its old size back.")
        return
    perf.show_changes(before, after, differences(before, after), ROWS, is_slower(before, after))


def _size(report: dict[str, Any]) -> str:
    return " x ".join(str(side) for side in report["window"])


def differences(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """Reasons why these two runs may differ for another cause than the pack."""
    found = perf.differences(before, after)
    for key, label in (("graphics", "the graphics card or driver"), ("shaders", "the shader pack")):
        if before[key] != after[key]:
            found.append(f"{label} changed from '{before[key]}' to '{after[key]}'.")
    if before["packops"]["sha256"] != after["packops"]["sha256"]:
        found.append("the Packops build changed, so a difference may come from Packops and not the pack.")
    # A played world is compared by perf.differences. Reports from before the world was kept do not name it.
    if after.get("world") is None and before.get("scene") != after.get("scene"):
        found.append("the world is not the same one, so the terrain can differ. Save a new baseline to compare with.")
    if before["options"] != after["options"]:
        found.append("the video options of the profile are not the same in both runs.")
    if is_limited(before["fps"]) or is_limited(after["fps"]):
        found.append("something limits the FPS, which hides differences.")
    return found


def is_slower(before: dict[str, Any], after: dict[str, Any]) -> bool:
    return perf.percent(statistics.mean(before["fps"]), statistics.mean(after["fps"])) < -SLOWER_BY_PERCENT
