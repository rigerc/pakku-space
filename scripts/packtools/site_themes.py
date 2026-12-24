"""Picks what tells a reader what a pack is about: its biggest themes, and the mods that define each of them."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import zip_longest

from .site import ProjectEntry, sort_key
from .site_needs import MIN_DEPENDENTS, Needs

# Categories that every pack has and that say little about playing it.
UTILITY = "utility"
PLAIN_CATEGORIES = frozenset({"library", "management", "optimization", UTILITY})
# Mods in these categories support a pack instead of defining it. Utility is not here: Create is in it too.
SUPPORT_CATEGORIES = frozenset({"library", "management", "optimization"})

MAX_THEMES = 7
MAX_STOPS = 8
# A theme needs this many mods, and this many of them must be worth showing.
MIN_THEME = 3
MIN_STOPS = 2
# More mods of one series, such as YUNG's, come after the other mods.
MAX_SERIES = 2


@dataclass(frozen=True)
class Theme:
    category: str
    # All mods in the category, also those that are not shown.
    count: int
    # The mods that define it, as positions, the best known first.
    mods: tuple[int, ...]


def count_themes(projects: Iterable[ProjectEntry]) -> list[tuple[str, int]]:
    """The categories that say something about the pack, the most common first."""
    counts = Counter(
        category
        for project in projects
        if project.type == "MOD"
        for category in project.categories
        if category not in PLAIN_CATEGORIES
    )
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


def map_themes(projects: Sequence[ProjectEntry], needs: Needs) -> tuple[Theme, ...]:
    known = defining_mods(projects, needs)
    themes = []
    for category, count in count_themes(projects):
        mods = _spread_series(projects, [mod for mod in known if category in projects[mod].categories])
        if count >= MIN_THEME and len(mods) >= MIN_STOPS:
            themes.append(Theme(category, count, tuple(mods[:MAX_STOPS])))
    return tuple(themes[:MAX_THEMES])


def main_mods(projects: Sequence[ProjectEntry], needs: Needs) -> tuple[int, ...]:
    """The mods that define the whole pack: the first of each theme, the second of each, and so on until it is full."""
    ranks = zip_longest(*(theme.mods for theme in map_themes(projects, needs)))
    found = dict.fromkeys(mod for rank in ranks for mod in rank if mod is not None)
    chosen = set(tuple(found)[:MAX_STOPS])
    return tuple(mod for mod in defining_mods(projects, needs) if mod in chosen)


def defining_mods(projects: Sequence[ProjectEntry], needs: Needs) -> list[int]:
    """Mods that change the game: first those that others are built on, then the most downloaded, utilities last.

    Leaves out mods for the client only, which change how the game looks and not what it is about.
    """

    def order(mod: int) -> tuple[int, bool, int, tuple[str, str]]:
        dependents = needs.by_position[mod].dependents
        base = dependents >= MIN_DEPENDENTS
        return (
            -dependents if base else 0,
            not base and UTILITY in projects[mod].categories,
            -projects[mod].downloads,
            sort_key(projects[mod].name),
        )

    found = [
        mod
        for mod in needs.by_position
        if projects[mod].side != "CLIENT" and not SUPPORT_CATEGORIES & set(projects[mod].categories)
    ]
    return sorted(found, key=order)


def _spread_series(projects: Sequence[ProjectEntry], mods: Sequence[int]) -> list[int]:
    seen: Counter[str] = Counter()
    first: list[int] = []
    later: list[int] = []
    for mod in mods:
        series = (sort_key(projects[mod].name)[0].split() or [""])[0].rstrip(":")
        seen[series] += 1
        (first if seen[series] <= MAX_SERIES else later).append(mod)
    return first + later
