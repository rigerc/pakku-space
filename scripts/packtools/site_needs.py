"""Groups a pack's mods by the mods that they cannot run without.

A mod that enough others need becomes a line on the map. Each mod is listed once, under its nearest line.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from .site import ProjectEntry, sort_key

# A mod gets a line when at least this many others need it.
MIN_DEPENDENTS = 3
MAX_NEED_LINES = 14
LIBRARY = "library"


@dataclass(frozen=True)
class Need:
    # Public and unique within the page: used in addresses and attributes.
    id: str
    # Mods that need this one, directly or through another mod.
    dependents: int
    # What this mod needs, as positions: first directly, then through another mod.
    direct: tuple[int, ...]
    indirect: tuple[int, ...]
    # The line that this mod is listed under, as a position. A mod with a line is listed under its own.
    group: int | None


@dataclass(frozen=True)
class Needs:
    """Positions are those of the projects that map_needs was given."""

    by_position: Mapping[int, Need]
    # Mods with a line, the most needed first.
    lines: tuple[int, ...]


def map_needs(projects: Sequence[ProjectEntry]) -> Needs:
    mods = [position for position, project in enumerate(projects) if project.type == "MOD"]
    direct = {
        mod: tuple(sorted({need for need in projects[mod].needs if need != mod and projects[need].type == "MOD"}))
        for mod in mods
    }
    everything = {mod: _follow(mod, direct) for mod in mods}
    dependents = Counter(need for needs in everything.values() for need in needs)

    def popular(mod: int) -> tuple[int, tuple[str, str], int]:
        return -dependents[mod], sort_key(projects[mod].name), mod

    def is_library(mod: int) -> bool:
        return LIBRARY in projects[mod].categories

    candidates = [mod for mod in mods if dependents[mod] >= MIN_DEPENDENTS]
    # Real mods come before libraries, so that a config library does not push out a mod that players know.
    chosen = sorted(candidates, key=lambda mod: (is_library(mod), popular(mod)))[:MAX_NEED_LINES]
    lines = tuple(sorted(chosen, key=popular))

    def is_farther(line: int, other: int) -> bool:
        # Two mods that need each other are equally near.
        return line in everything[other] and other not in everything[line]

    def group(mod: int) -> int | None:
        if mod in lines:
            return mod
        reached = [line for line in lines if line in everything[mod]]
        reached = [line for line in reached if not is_library(line)] or reached
        nearest = [line for line in reached if not any(is_farther(line, other) for other in reached)]
        return min(nearest, key=popular, default=None)

    ids = _ids(projects, mods)
    return Needs(
        MappingProxyType(
            {
                mod: Need(
                    ids[mod],
                    dependents[mod],
                    direct[mod],
                    tuple(sorted(everything[mod] - set(direct[mod]))),
                    group(mod),
                )
                for mod in mods
            }
        ),
        lines,
    )


def _follow(start: int, direct: Mapping[int, Sequence[int]]) -> frozenset[int]:
    """Finds everything a mod needs. Mods that need each other do not end up needing themselves."""
    found: set[int] = set()
    waiting = list(direct[start])
    while waiting:
        mod = waiting.pop()
        if mod not in found:
            found.add(mod)
            waiting.extend(direct[mod])
    return frozenset(found - {start})


def _ids(projects: Sequence[ProjectEntry], mods: Sequence[int]) -> dict[int, str]:
    ids: dict[int, str] = {}
    used: set[str] = set()
    for mod in mods:
        base = re.sub(r"[^a-z0-9]+", "-", (projects[mod].slug or projects[mod].name).lower()).strip("-") or "mod"
        name, number = base, 2
        while name in used:
            name, number = f"{base}-{number}", number + 1
        used.add(name)
        ids[mod] = name
    return ids
