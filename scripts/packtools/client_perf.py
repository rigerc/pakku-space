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

from . import packops, perf, prepare, spark, spark_perf, worlds
from .build import export
from .clients import require_no_client, require_unused
from .core import ROOT, CheckFailed, Pack, check, say
from .instance import install_client, install_server, locked, remove_broken_version
from .jvm import CLIENT_FILE, CLIENT_MEMORY, read_options, require_free_memory, write_options
from .levels import require_display, write_client_options
from .mcp import FILES, Session
from .process import Server, free_port

SAVE = "packtools-profile"
OPTIONS = {"enableVsync": "false", "maxFps": "260", "renderDistance": "12", "simulationDistance": "8"}
VIEW_CHUNKS = 14  # a little more than renderDistance, so that no terrain is generated while measuring
CENTRE = perf.AREA // 2
WARM_UP = 60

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
    pack: Pack, seconds: int, factor: int, save_baseline: bool, world: Path | None = None, with_spark: bool = False
) -> None:
    """Profiles the client. A slowdown is reported but does not fail the command.

    With spark, it shows the time per mod instead of a comparison, because spark lowers the FPS itself.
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

    results = perf.results_folder(pack, True, world)
    if with_spark:
        results /= "spark"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder, name = pack.run_dir("profile-client"), f"{pack.slug}-profile"
    log = folder / "logs" / "latest.log"
    # The world is built in the folder of the server profile, so that lock covers both.
    with locked(pack.run_dir(".profile.lock")):
        require_unused(folder)
        export(pack)
        if played:
            install_client(pack, folder, fresh=True, mods=mods)
            worlds.copy(played, folder / "saves" / SAVE)
        else:
            say(f"[{pack.slug}] building the world...")
            built = build_world(pack, factor)
            install_client(pack, folder, fresh=True, mods=mods)
            shutil.move(built, folder / "saves" / SAVE)
        write_client_options(folder, OPTIONS)
        write_options(folder / CLIENT_FILE, [*jvm, perf.GC_OPTION, *(spark.OPTIONS if with_spark else ())])
        port = free_port()
        packops.configure(folder, port)
        remove_broken_version(FILES / "minecraft" / "versions", pack.mc_version)
        prepare.register(pack, "profile", name, folder)

        report: dict[str, Any] = {
            **perf.describe(pack, seconds, factor, played),
            "packops": packops.describe(jar),
            "time": stamp,
            "jvm": jvm,
            "options": OPTIONS,
        }
        with Session() as session:
            say(f"[{pack.slug}] starting the client. Keep its window visible: a covered window can run slower.")
            started = time.monotonic()
            game = session.start("launch_client", profile=name, headless=False, offline=True, timeoutSeconds=600)
            report["start_seconds"] = round(time.monotonic() - started, 1)
            client = packops.Client(port)
            started = time.monotonic()
            open_world(client)
            wait_for_world(lambda: read_state(session, game))
            report["world_seconds"] = round(time.monotonic() - started, 1)
            say(f"[{pack.slug}] warming up for {WARM_UP} s, then measuring for {seconds} s...")
            time.sleep(WARM_UP)
            results.mkdir(parents=True, exist_ok=True)
            picture = results / f"{stamp}.png"
            shutil.copyfile(screenshot(session, game), picture)
            report["window"] = list(png_size(picture))

            console = spark_perf.ClientConsole(session, game, folder)
            if with_spark:
                console.start_spark()
            memory_log = perf.MemoryLog(folder)
            samples = [read_state(session, game) for _ in every_second(seconds)]
            report["memory"] = memory_log.summary()
            saved = results / f"{stamp}.sparkprofile"
            if with_spark:
                console.save_spark(saved)
            require_no_screen(samples)
            report["fps"] = [state["metrics"]["client.fps"] for state in samples]
            ticks = [state["metrics"]["server.integrated"]["mspt"] for state in samples]
            report["ticks"] = {"average": round(statistics.mean(ticks), 2), "worst": round(max(ticks), 2)}
            report["entities"] = samples[-1]["metrics"]["world.entities"]
            session.call("stop_instance", instance=game)
            session.call("wait_for", 70, instance=game, condition="exit", timeoutSeconds=60)
        report["graphics"] = graphics(log)
        report["shaders"] = shaders(folder)
        shutil.copyfile(log, results / f"{stamp}.log")

    if with_spark:
        times = spark.read(saved, spark.CLIENT_THREAD)
        perf.write_report(results / f"{stamp}.json", {**report, "profile": asdict(times)})
        show(report)
        spark.show(saved.relative_to(ROOT), times, client=True, fps=statistics.mean(report["fps"]))
    else:
        perf.save(pack, results, report, save_baseline, show, show_comparison)
    say(f"The scene: {picture.relative_to(ROOT)}")


def compare(pack: Pack, world: Path | None = None) -> None:
    command = f"just profile {pack.slug} --client{perf.world_option(world)}"
    show_comparison(*perf.compared(perf.results_folder(pack, True, world), command))


# --- the scene -----------------------------------------------------------------------------------


def build_world(pack: Pack, factor: int) -> Path:
    """A world with the mobs of the server profile, and the player's place among them.

    The server makes it, because a world that Packops creates allows no commands.
    """
    folder = pack.run_dir("profile")
    install_server(pack, folder, free_port(), {**perf.WORLD, "gamemode": "creative"}, fresh=True)
    with Server(pack, folder, folder / "logs" / "world.log") as server:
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


def read_state(session: Session, game: str) -> dict[str, Any]:
    return json.loads(session.call("get_state", instance=game))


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
    if before["options"] != after["options"]:
        found.append("the video options of the profile are not the same in both runs.")
    if is_limited(before["fps"]) or is_limited(after["fps"]):
        found.append("something limits the FPS, which hides differences.")
    return found


def is_slower(before: dict[str, Any], after: dict[str, Any]) -> bool:
    return perf.percent(statistics.mean(before["fps"]), statistics.mean(after["fps"])) < -SLOWER_BY_PERCENT
