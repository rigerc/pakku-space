"""Adds spark to a prepared game, and shows how much time each mod takes in a profile that it saved.

spark itself only shows this on its website. The format is spark_sampler.proto in https://github.com/lucko/spark.
"""

from __future__ import annotations

import json
import re
import struct
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .core import CheckFailed, Pack, SetupError, check, pinned_mod, say

SERVER_THREAD, CLIENT_THREAD = "Server thread", "Render thread"
# The threads that make terrain, for C2ME and for the game itself. spark adds up those that differ only in their number.
WORKERS = ("c2me-worker.*", "Worker-Main.*")
WORKER_NAMES = "|".join(WORKERS)
SAVED = Path("config/spark")
# spark profiles in the background by default, which adds its own cost. And without --save-to-file it publishes the
# profile on its website: with this address that fails, and spark saves the file instead.
OPTIONS = ("-Dspark.backgroundProfiler=false", "-Dspark.bytebinUrl=http://127.0.0.1:9/")
# Without --thread, spark takes the thread that decides the tick time or the FPS.
START, STOP = "profiler start --interval 4", "profiler stop --save-to-file"
TOP = 10
# Nearly everything runs inside the game and the loader. The others are only there to test the pack.
NOT_THE_PACK = {"minecraft", "neoforge", "spark", "packops", "headlessmc", "hmc_mcp_bridge"}


@dataclass(frozen=True)
class ModTime:
    """Milliseconds. The total includes everything that the mod's code calls."""

    mod: str
    total: float
    own: float


@dataclass(frozen=True)
class Profile:
    ticks: int
    time: float  # of the thread, also while it waits
    mods: list[ModTime]  # the slowest first


@dataclass(frozen=True)
class Node:
    """One method in the tree of calls."""

    source: str | None  # the mod it belongs to
    time: float
    children: list[int]


def start_command(threads: tuple[str, ...] = ()) -> str:
    """Without quotes, also around names with spaces: spark would take them as part of the name."""
    return " ".join([START, *(f"--thread {name}" for name in threads), *(["--regex"] if threads else [])])


def mods(pack: Pack) -> list[Path]:
    """spark, unless the pack ships it: the loader refuses two copies of a mod."""
    if any(project.name == "spark" and project.exported for project in pack.projects):
        return []
    jar = pinned_mod(pack, "spark")
    if jar is None:
        raise SetupError(f"testing/mods.json has no spark for {pack.mc_version} {pack.loader[0]}.")
    return [jar]


def show_calls(pack: Pack, client: bool) -> None:
    """How an agent records a profile in the game it launched."""
    say("Profile it with these calls, and let at least 30 seconds pass between the first two:")
    # The client's spark answers in the chat, and the server's in the console.
    tool, command = ("game_command", "/sparkc") if client else ("server_command", "spark")
    say(f"  {tool} " + json.dumps({"command": f"{command} {START}"}))
    say(f"  {tool} " + json.dumps({"command": f"{command} {STOP}"}))
    say(f"  just spark-report {pack.slug}{' --client' if client else ''}")


def report(pack: Pack, file: Path | None, client: bool) -> None:
    file = file or newest(pack, client)
    show(file, read(file, CLIENT_THREAD if client else SERVER_THREAD), client)


def newest(pack: Pack, client: bool) -> Path:
    """The last profile saved by the game that `just prepare` installed."""
    folder = pack.run_dir("mcp-client" if client else "inspect") / SAVED
    files = sorted(folder.glob("*.sparkprofile"), key=lambda file: file.stat().st_mtime)
    if not files:
        raise SetupError(f"No spark profile in {folder}. Name the file if it is elsewhere.")
    return files[-1]


def show(
    file: Path,
    profile: Profile,
    client: bool,
    fps: float | None = None,
    chunks: int | None = None,
    threads: str | None = None,
) -> None:
    say(f"{file}: {profile.ticks} ticks, {threads or (CLIENT_THREAD if client else SERVER_THREAD)}.")
    unit, divisor = "ms per server tick", float(profile.ticks)
    if chunks:
        unit, divisor = "ms per new chunk", float(chunks)
    elif fps:
        unit, divisor = "ms per frame", fps * profile.time / 1000
    elif client:
        # A client's ticks are not its frames, and the profile does not say how many frames there were.
        unit, divisor = "% of the time", profile.time / 100
    say(f"Most expensive mods, in {unit}. The total includes the game's own work that runs inside a mod's code, so a")
    say("high total with little of its own is a lead, not proof. Totals can overlap.")
    say("   total     own")
    for mod in profile.mods[:TOP]:
        say(f"  {mod.total / divisor:6.2f}  {mod.own / divisor:6.2f}  {mod.mod}")
    if not profile.mods:
        say("  (no mod took any time)")


def read(file: Path, thread: str) -> Profile:
    if not file.is_file():
        raise SetupError(f"No file {file}.")
    try:
        return parse(file.read_bytes(), thread)
    except (ValueError, IndexError, TypeError, struct.error) as error:
        raise CheckFailed(f"{file} is not a complete spark profile: {error}") from error


def parse(data: bytes, wanted: str) -> Profile:
    """The threads whose name matches this expression, added up."""
    ticks = 0
    threads: list[bytes] = []
    # The mod of a class, of a method and of a line. Mixins put methods of one mod into the classes of another.
    sources: dict[int, dict[str, str]] = {3: {}, 4: {}, 5: {}}
    for number, value in _fields(data):
        if number == 1:
            ticks = next((v for n, v in _fields(_bytes(value)) if n == 12 and isinstance(v, int)), 0)
        elif number == 2:
            threads.append(_bytes(value))
        elif number in sources:
            entry = dict(_fields(_bytes(value)))
            sources[number][_text(entry.get(1, b""))] = _text(entry.get(2, b""))

    found = [thread for thread in threads if re.fullmatch(wanted, _name(thread))]
    names = ", ".join(sorted(map(_name, threads))) or "none"
    check(found, f"The profile has no {wanted}. Its threads: {names}.")
    check(ticks > 0, "The profile covers no ticks. Let spark run longer.")

    time = 0.0
    total: defaultdict[str, float] = defaultdict(float)
    own: defaultdict[str, float] = defaultdict(float)
    for thread in found:
        nodes, roots = _tree(thread, sources)
        time += sum(nodes[root].time for root in roots)
        _add_up(nodes, roots, total, own)
    mods = [ModTime(mod, total[mod], own[mod]) for mod in total if mod not in NOT_THE_PACK]
    return Profile(ticks, time, sorted(mods, key=lambda mod: -mod.total))


def _add_up(nodes: list[Node], roots: list[int], total: dict[str, float], own: dict[str, float]) -> None:
    """Adds the time of every method to its mod. A mod that calls itself again counts once in its total."""
    waiting: list[tuple[int, frozenset[str]]] = [(root, frozenset()) for root in roots]
    visits = 0
    while waiting:
        index, callers = waiting.pop()
        visits += 1
        if visits > len(nodes):
            raise ValueError("its calls are not a tree")
        node = nodes[index]
        if node.source:
            own[node.source] += node.time - sum(nodes[child].time for child in node.children)
            if node.source not in callers:
                total[node.source] += node.time
                callers |= {node.source}
        waiting += [(child, callers) for child in node.children]


def _name(thread: bytes) -> str:
    return next((_text(value) for number, value in _fields(thread) if number == 1), "")


def _tree(thread: bytes, sources: dict[int, dict[str, str]]) -> tuple[list[Node], list[int]]:
    nodes: list[Node] = []
    roots: list[int] = []
    for number, value in _fields(thread):
        if number == 3:
            nodes.append(_node(_bytes(value), sources))
        elif number == 5:
            roots += _integers(value)
    return nodes, roots


def _node(data: bytes, sources: dict[int, dict[str, str]]) -> Node:
    names = {3: "", 4: "", 7: ""}
    line, time = 0, 0.0
    children: list[int] = []
    for number, value in _fields(data):
        if number in names:
            names[number] = _text(value)
        elif number == 6 and isinstance(value, int):
            line = value
        elif number == 8:
            times = _bytes(value)
            time += sum(struct.unpack(f"<{len(times) // 8}d", times))
        elif number == 9:
            children += _integers(value)
    by_class, by_method, by_line = sources[3], sources[4], sources[5]
    place, method, description = names[3], names[4], names[7]
    source = by_method.get(f"{place};{method};{description}") or by_line.get(f"{place};{method};{line}")
    return Node(source or by_class.get(place), time, children)


# --- protobuf, as far as spark needs it -----------------------------------------------------------


def _fields(data: bytes) -> Iterator[tuple[int, int | bytes]]:
    """The number and value of every field in a message."""
    at = 0
    while at < len(data):
        key, at = _integer(data, at)
        kind = key & 7
        if kind == 0:
            value, at = _integer(data, at)
            yield key >> 3, value
            continue
        if kind == 2:
            size, at = _integer(data, at)
        elif kind in (1, 5):
            size = 8 if kind == 1 else 4
        else:
            raise ValueError(f"unknown field type {kind}")
        if at + size > len(data):
            raise ValueError("the end is missing")
        yield key >> 3, data[at : at + size]
        at += size


def _integer(data: bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        part = data[at]
        value |= (part & 127) << shift
        at += 1
        if part < 128:
            return value, at
        shift += 7


def _integers(value: int | bytes) -> list[int]:
    """Repeated numbers, which are usually packed into one field."""
    if isinstance(value, int):
        return [value]
    numbers, at = [], 0
    while at < len(value):
        number, at = _integer(value, at)
        numbers.append(number)
    return numbers


def _bytes(value: int | bytes) -> bytes:
    if isinstance(value, int):
        raise ValueError("a number where a message belongs")
    return value


def _text(value: int | bytes) -> str:
    return _bytes(value).decode(errors="replace")
