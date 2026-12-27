"""How fast a pack makes new terrain: chunks per second, and the CPU time of each.

`forceload add` answers when the last chunk is ready, so the time of a square is that of one command.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from . import perf, spark, worlds
from .clients import game_pid
from .core import Pack, check, say
from .process import cpu_seconds

SIDE = 15  # chunks. One `forceload add` takes 256 at most.
CHUNKS = SIDE * SIDE
WARM_UP = 2
MEASURED = 8
APART = 160  # chunks between the squares, far enough for other biomes
# Between two squares, so that the server can save and forget the last one first.
REST = 1.0

# Results before this format do not exist. Raise it when other terrain or another way of measuring comes.
FORMAT = 1

# A slowdown is reported when one of these is exceeded. Two runs of the same pack differed by 3 % at most.
FEWER_CHUNKS_PERCENT = 10.0
MORE_CPU_PERCENT = 10.0

Square = tuple[int, int]  # the chunk in its north-west corner


def squares() -> list[Square]:
    """Fixed places around the spawn, the nearest first."""
    steps = [(x, z) for x in range(-2, 3) for z in range(-2, 3) if (x, z) != (0, 0)]
    return [(x * APART, z * APART) for x, z in sorted(steps, key=lambda step: (step[0] ** 2 + step[1] ** 2, step))]


def area(square: Square) -> str:
    """In block coordinates, for `forceload`."""
    x, z = square
    return f"{x * 16} {z * 16} {(x + SIDE - 1) * 16} {(z + SIDE - 1) * 16}"


class WorldgenTest:
    """New terrain as fast as the server can make it, with no other load."""

    format = FORMAT
    plan = f"generating {WARM_UP * CHUNKS} chunks to warm up, then {MEASURED * CHUNKS} more"
    # The server waits for its workers, so their time has to be looked at too.
    threads: tuple[str, ...] = (spark.SERVER_THREAD, *spark.WORKERS)
    # Idle spark took 5 to 9 % more CPU time per chunk, while two runs without it differed by less than 1 %.
    spark_is_free = False

    def __init__(self) -> None:
        self.left = squares()
        self.done: list[Square] = []

    def results(self, pack: Pack) -> Path:
        return perf.results_folder(pack, False, None, worldgen=True)

    def settings(self) -> dict[str, Any]:
        return {"chunks": MEASURED * CHUNKS}

    def install(self, pack: Pack, folder: Path) -> None:
        """The server makes its own world."""

    def prepare(self, server: perf.Console) -> None:
        """Nothing is added to the world."""

    def warm_up(self, server: perf.Console) -> None:
        for _ in range(WARM_UP):
            self._generate(server)

    def measure(self, server: perf.Console, folder: Path) -> dict[str, Any]:
        process = game_pid(folder)
        check(process is not None, f"No server runs in {folder}.")
        assert process is not None
        memory_log = perf.MemoryLog(folder)
        batches = []
        for _ in range(MEASURED):
            used = cpu_seconds(process)
            seconds = self._generate(server)
            batches.append({"seconds": round(seconds, 2), "cpu_seconds": round(cpu_seconds(process) - used, 2)})
            time.sleep(REST)
        return {"batches": batches, "memory": memory_log.summary()}

    def record(self, server: perf.Console) -> int:
        for _ in range(MEASURED):
            self._generate(server)
        return MEASURED * CHUNKS

    def finish(self, folder: Path, report: dict[str, Any]) -> None:
        """Names the biomes of each square, to see whether two runs made the same terrain."""
        regions = folder / "world" / "region"
        for square, batch in zip(self.done[WARM_UP:], report["batches"], strict=False):
            batch["biomes"] = worlds.biomes(regions, chunks(square))

    def _generate(self, server: perf.Console) -> float:
        """Makes the next square, and lets it go so that its animals do not tick along. Returns the seconds."""
        square = self.left.pop(0)
        self.done.append(square)
        started = time.monotonic()
        # A square takes a few seconds, so look for the answer more often than usual.
        server.run(f"forceload add {area(square)}", "to be force loaded", 300, 0.02)
        seconds = time.monotonic() - started
        server.run(f"forceload remove {area(square)}", "for force loading")
        return seconds

    def show(self, report: dict[str, Any]) -> None:
        batches = report["batches"]
        say(
            f"[{report['pack']}] {per_second(report):.1f} chunks per second, with {cpu_per_chunk(report):.0f} ms of "
            f"CPU time for each. The slowest {CHUNKS} chunks took {slowest(report):.1f} s."
        )
        say("  Each part: " + ", ".join(f"{batch['seconds']:.1f} s" for batch in batches))
        perf.show_memory(report["memory"])
        say(f"The server started in {report['start_seconds']} s.")

    def show_spark(self, file: Path, saved: Path, work: int | None) -> dict[str, spark.Profile]:
        assert work is not None
        profiles = {}
        for name, threads in (("server", spark.SERVER_THREAD), ("workers", spark.WORKER_NAMES)):
            profiles[name] = spark.read(file, threads)
            spark.show(saved, profiles[name], client=False, chunks=work, threads=name)
        return profiles

    def show_comparison(self, before: dict[str, Any], after: dict[str, Any]) -> None:
        perf.show_changes(before, after, differences(before, after), ROWS, is_slower(before, after))


def chunks(square: Square) -> list[tuple[int, int]]:
    return [(square[0] + x, square[1] + z) for x in range(SIDE) for z in range(SIDE)]


def per_second(report: dict[str, Any]) -> float:
    return CHUNKS * len(report["batches"]) / sum(batch["seconds"] for batch in report["batches"])


def cpu_per_chunk(report: dict[str, Any]) -> float:
    """In milliseconds."""
    return 1000 * sum(batch["cpu_seconds"] for batch in report["batches"]) / (CHUNKS * len(report["batches"]))


def slowest(report: dict[str, Any]) -> float:
    return max(batch["seconds"] for batch in report["batches"])


ROWS: tuple[perf.Row, ...] = (
    ("chunks", "per s", per_second),
    ("CPU per chunk", "ms", cpu_per_chunk),
    ("slowest part", "s", slowest),
    *perf.MEMORY_ROWS,
)


def differences(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    found = perf.differences(before, after)
    other = [
        str(number)
        for number, (old, new) in enumerate(zip(before["batches"], after["batches"], strict=False), 1)
        if old["biomes"] != new["biomes"]
    ]
    if other:
        found.append(
            f"the biomes are not the same in part {', '.join(other)}, so the place can cause a difference in speed. "
            "Adding or removing biome mods does that, and in a large pack some mods do it a little in every run."
        )
    return found


def is_slower(before: dict[str, Any], after: dict[str, Any]) -> bool:
    fewer = -perf.percent(per_second(before), per_second(after))
    more = perf.percent(cpu_per_chunk(before), cpu_per_chunk(after))
    return fewer > FEWER_CHUNKS_PERCENT or more > MORE_CPU_PERCENT


def compare(pack: Pack) -> None:
    results = perf.results_folder(pack, False, None, worldgen=True)
    WorldgenTest().show_comparison(*perf.compared(results, f"just profile {pack.slug} --worldgen", FORMAT))
