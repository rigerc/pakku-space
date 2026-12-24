"""Reads a pack's Ember's Questing quests and puts them into words for its page.

Only what a player may read is taken from the files. Hidden quests, commands and answers never leave this module.
"""

from __future__ import annotations

import heapq
import json
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from . import site_names
from .core import Pack, SetupError, say
from .quests import EMBERS, has_mod
from .site_names import Names, plain_text

# Any of these keeps a quest, or its text, from players until later. The page leaves such a quest out.
HIDING_FIELDS = (
    "hide_text_until_complete",
    "invisible_until_complete",
    "invisible_until_deps_visible",
    "invisible_until_quests",
    "invisible_until_tasks",
    "show_flag",
)
MAIN_BOOK = "main"
WHOLE_CHAPTER = "chapter:"


@dataclass(frozen=True)
class Link:
    """Quests that decide whether another one opens. A target without a slash is a whole chapter."""

    # "all", "any", "min" or "exclusive", as in the quest file.
    kind: str
    targets: tuple[str, ...]
    count: int = 0


@dataclass(frozen=True)
class Quest:
    # <chapter>/<name>, unique within the pack.
    id: str
    title: str
    description: tuple[str, ...]
    optional: bool
    tasks: tuple[str, ...]
    rewards: tuple[str, ...]
    links: tuple[Link, ...]


@dataclass(frozen=True)
class Chapter:
    id: str
    title: str
    # In an order in which they can be played.
    quests: tuple[Quest, ...]


@dataclass(frozen=True)
class _Book:
    order: float
    settings: Mapping[str, Any]
    # Quest files by chapter and name. The name "chapter" is the chapter itself.
    files: Mapping[str, Mapping[str, Mapping[str, Any]]]


@dataclass
class _Reader:
    names: Names
    macros: Mapping[str, str]
    tables: Mapping[str, Mapping[str, Any]]
    # Types of tasks and rewards that got no wording of their own.
    unknown: Counter[str] = field(default_factory=Counter)

    def text(self, value: Any) -> str:
        return clean(value, self.names) if isinstance(value, str) else ""


def load_chapters(pack: Pack, *, refresh_names: bool = False) -> tuple[Chapter, ...]:
    """The chapters with quests that players can see, or none if the pack does not export Ember's Questing."""
    overrides = pack.config.get("overrides") or []
    if not (pack.dir / EMBERS).is_dir() or EMBERS.parts[0] not in overrides or not has_mod(pack, "embersquesting"):
        return ()
    names = site_names.read(pack)
    chapters, hidden, unknown = _load(pack, names)
    if refresh_names and names.used:
        names = site_names.refresh(pack, names.used)
        chapters, hidden, unknown = _load(pack, names)
    if hidden:
        say(f"{pack.slug}: left out {hidden} hidden {'quest' if hidden == 1 else 'quests'}.")
    if unknown:
        say(f"{pack.slug}: shown in general words only: {', '.join(sorted(unknown))}.")
    if names.missing:
        some = ", ".join(names.missing[:5]) + (", ..." if len(names.missing) > 5 else "")
        say(
            f"Warning: {pack.slug} has no names for {len(names.missing)} IDs in its quests ({some}). "
            f"Read them from the mods with: just site {pack.slug} --refresh-names"
        )
    return chapters


def _load(pack: Pack, names: Names) -> tuple[tuple[Chapter, ...], int, Counter[str]]:
    books = _read_books(pack)
    macros: dict[str, str] = {}
    for book in reversed(books):
        macros |= {key: value for key, value in _dict(book.settings.get("macros")).items() if isinstance(value, str)}
    reader = _Reader(names, macros, _read_tables(pack, books))

    chapters: list[Chapter] = []
    hidden = 0
    for book in books:
        groups = _dict(book.settings.get("groups"))
        for identifier in sorted(book.files, key=lambda name: (_number(book.files[name]["chapter"], "order"), name)):
            files = dict(book.files[identifier])
            chapter = files.pop("chapter")
            defaults = {**_dict(book.settings.get("defaults")), **_dict(chapter.get("defaults"))}
            group = _dict(groups.get(str(chapter.get("group"))))
            shut = _word(chapter, "visibility", "auto") not in ("auto", "visible") or bool(group.get("hidden"))
            shown = {name: data for name, data in files.items() if not shut and not _is_hidden({**defaults, **data})}
            hidden += len(files) - len(shown)
            if shown:
                quests = tuple(
                    _quest(f"{identifier}/{name}", shown[name], reader) for name in _in_play_order(identifier, shown)
                )
                chapters.append(Chapter(identifier, reader.text(chapter.get("title")) or identifier, quests))
    return _without_dead_links(chapters), hidden, reader.unknown


def _is_hidden(data: Mapping[str, Any]) -> bool:
    return _word(data, "visibility", "full") != "full" or any(data.get(name) for name in HIDING_FIELDS)


def _quest(identifier: str, data: Mapping[str, Any], reader: _Reader) -> Quest:
    lines = data.get("description")
    description = []
    for line in [lines] if isinstance(lines, str) else lines if isinstance(lines, list) else []:
        if isinstance(line, dict):
            # Of the blocks, only labels are text. The others are pictures, buttons and the like.
            line = line.get("text") if line.get("type") == "label" else None
        if isinstance(line, str):
            for macro, value in reader.macros.items():
                line = line.replace(macro, value)
            description.append(reader.text(line))
    return Quest(
        id=identifier,
        title=reader.text(data.get("title")) or site_names.in_words(identifier.split("/")[1]).capitalize(),
        description=tuple(line for line in description if line),
        optional=data.get("optional") is True,
        tasks=tuple(_task(task, reader) for task in _dicts(data.get("tasks"))),
        rewards=tuple(_reward(reward, reader) for reward in _dicts(data.get("rewards"))),
        links=_links(identifier.split("/")[0], _dict(data.get("deps"))),
    )


def _links(chapter: str, deps: Mapping[str, Any]) -> tuple[Link, ...]:
    def targets(value: Any) -> tuple[str, ...]:
        found = [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
        return tuple(
            item.removeprefix(WHOLE_CHAPTER)
            if item.startswith(WHOLE_CHAPTER)
            else item
            if "/" in item
            else f"{chapter}/{item}"
            for item in found
        )

    least = _dict(deps.get("min"))
    links = [
        Link("all", targets(deps.get("all"))),
        Link("any", targets(deps.get("any"))),
        Link("min", targets(least.get("of")), _count(least)),
        Link("exclusive", targets(deps.get("exclusive"))),
    ]
    return tuple(link for link in links if link.targets)


def _without_dead_links(chapters: Sequence[Chapter]) -> tuple[Chapter, ...]:
    """Drops links to quests that are not on the page, so that they do not give a hidden quest away."""
    known = {chapter.id for chapter in chapters} | {quest.id for chapter in chapters for quest in chapter.quests}

    def keep(link: Link) -> Link | None:
        targets = tuple(target for target in link.targets if target in known)
        # "After A or B" would be wrong if C were left out of it.
        choice = link.kind in ("any", "min")
        return None if not targets or (choice and targets != link.targets) else replace(link, targets=targets)

    return tuple(
        replace(
            chapter,
            quests=tuple(
                replace(quest, links=tuple(kept for link in quest.links if (kept := keep(link))))
                for quest in chapter.quests
            ),
        )
        for chapter in chapters
    )


def _in_play_order(chapter: str, quests: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Puts each quest after those it depends on, and otherwise in the order of the game's map."""

    def place(name: str) -> tuple[float, float, str]:
        return _number(quests[name], "x"), _number(quests[name], "y"), name

    waiting: dict[str, set[str]] = {}
    for name, data in quests.items():
        links = _links(chapter, _dict(data.get("deps")))
        before = {target for link in links if link.kind != "exclusive" for target in link.targets}
        waiting[name] = {other for other in quests if f"{chapter}/{other}" in before and other != name}
    ready = [place(name) for name in quests if not waiting[name]]
    heapq.heapify(ready)
    order: list[str] = []
    while len(order) < len(quests):
        if not ready:
            # The quests that are left depend on each other in a circle.
            ready = [min(place(name) for name in quests if name not in order)]
        name = heapq.heappop(ready)[2]
        order.append(name)
        for other, needs in waiting.items():
            if name in needs:
                needs.remove(name)
                if not needs and other not in order:
                    heapq.heappush(ready, place(other))
    return order


def _task(task: Mapping[str, Any], reader: _Reader) -> str:
    words = reader.text(task.get("title")) or _task_words(task, reader)
    return f"{words} (optional)" if task.get("optional") is True else words


def _task_words(task: Mapping[str, Any], reader: _Reader) -> str:
    """Follows the wording of the quest book in the game."""
    kind = str(task.get("type"))
    count = _count(task)
    hand_in = task.get("mode") == "consume"
    verbs = {"item": "Hand in" if hand_in else "Gather", "craft": "Craft", "pickup": "Pick up", "use_item": "Use"}
    verbs |= {"eat": "Consume"}
    if kind in verbs and (thing := _thing(task, reader)):
        return f"{verbs[kind]} {count} × {thing}"
    if kind in ("break_block", "place_block") and (block := _id(task, "block")):
        verb = "Break" if kind == "break_block" else "Place"
        return f"{verb} {count} × {_item(block, reader)}"
    if kind == "kill" and (_id(task, "entity") or _id(task, "tag")):
        entity = _id(task, "entity")
        name = reader.names.find("entities", entity) if entity else f"any {site_names.in_words(_id(task, 'tag'))}"
        return f"Kill {count} × {name}"
    if kind == "advancement" and (advancement := _id(task, "advancement")):
        return _capital(reader.names.find("advancements", advancement))
    if kind == "location":
        places = [reader.names.find("biomes", biome)] if (biome := _id(task, "biome")) else []
        places += [site_names.in_words(place) for key in ("structure", "dimension") if (place := _id(task, key))]
        if places:
            return f"Visit {', '.join(places)}"
    if kind == "xp":
        if "levels" in task:
            return f"{'Hand in' if hand_in else 'Reach'} {_plural(_count(task, 'levels'), 'level')}"
        return f"{'Hand in' if hand_in else 'Collect'} {_count(task, 'points')} XP"
    if kind == "checkmark":
        return "Tick it off in the quest book"
    return _general(kind, "task", reader)


def _reward(reward: Mapping[str, Any], reader: _Reader) -> str:
    if title := reader.text(reward.get("title")):
        return title
    kind = str(reward.get("type"))
    if kind == "item" and (item := _id(reward, "item")):
        return f"{_count(reward)} × {_item(item, reader)}"
    if kind == "xp":
        parts = [_plural(_count(reward, "levels"), "level")] if "levels" in reward else []
        parts += [f"{_count(reward, 'points')} XP"] if "points" in reward else []
        if parts:
            return " and ".join(parts)
    if kind in ("choice", "random"):
        return _options(reward, "choice" if kind == "choice" else "random", reader)
    if kind == "table":
        table = reader.tables.get(str(reward.get("table")))
        if table is None or table.get("hide_contents"):
            return "Random reward"
        return _options(table, _word(reward, "mode", "random"), reader)
    if kind == "loot_table":
        return "Random loot"
    return _general(kind, "reward", reader)


def _options(source: Mapping[str, Any], mode: str, reader: _Reader) -> str:
    options = [_reward(option, reader) for option in _dicts(source.get("options"))]
    if not options:
        return "Random reward"
    if mode == "all":
        return ", ".join(options)
    # Commas are taken: they stand between rewards.
    choices = " or ".join(options)
    if mode == "choice":
        return f"your choice of {choices}"
    rolls = _count(source, "rolls")
    chance = " or nothing" if source.get("empty") else ""
    return f"{'one' if rolls == 1 else rolls} at random from {choices}{chance}"


def _thing(task: Mapping[str, Any], reader: _Reader) -> str:
    items = task.get("items")
    if item := _id(task, "item"):
        return _item(item, reader)
    if tag := _id(task, "tag"):
        return _item(f"#{tag.removeprefix('#')}", reader)
    if isinstance(items, list):
        return " or ".join(_item(item, reader) for item in items if isinstance(item, str))
    return ""


def _item(identifier: str, reader: _Reader) -> str:
    # Drops what follows the ID: data in braces, or a block's state in brackets.
    identifier = re.split(r"[{\[]", identifier, maxsplit=1)[0]
    if identifier.startswith("#"):
        return f"any {reader.names.find('tags', identifier[1:])}"
    return _capital(reader.names.find("items", identifier))


def _general(kind: str, what: str, reader: _Reader) -> str:
    reader.unknown[f"{kind} {what}"] += 1
    return _capital(site_names.in_words(kind))


def clean(text: str, names: Names) -> str:
    """Takes colours, tags and Markdown out of a title or a line of a description."""
    if text.startswith(("{", "[")):
        try:
            return plain_text(json.loads(text), {}).strip()
        except ValueError:
            pass
    # Characters after a backslash are meant literally, so they are out of reach until the end.
    text = re.sub(r"\\([!-/:-@\[-`{-~])", lambda match: chr(0xE000 + ord(match[1])), text)
    replacements: list[tuple[str, str | Callable[[re.Match[str]], str]]] = [
        (r"[&§](#[0-9a-fA-F]{6}|[0-9a-fk-or])", ""),
        (r"<item\s[^>]*?value=[\"']?([a-z0-9_.:/-]+?)[\"']?(\s[^>]*)?/?>", lambda m: names.find("items", m[1])),
        (r"<key\s[^>]*?value=[\"']?([\w.]+)[\"']?[^>]*>", lambda m: m[1].rsplit(".", 1)[-1].replace("_", " ")),
        (r"</?[a-z]+(\s[^<>]*)?/?>", ""),
        (r"^\s*(-{3,}|\*{3,}|_{3,}|`{3}.*)\s*$", ""),
        (r"^\s*(#{1,6}|>)\s+", ""),
        (r"^\s*[-*+]\s+", "• "),
        (r"\[([^\]]+)\]\([^)\s]+\)", r"\1"),
        (r"(\*\*|~~)(?=\S)(.+?)(?<=\S)\1", r"\2"),
        (r"(?<!\w)(__?)(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2"),
        (r"\*(?=\S)([^*]+?)(?<=\S)\*", r"\1"),
        (r"`([^`]+)`", r"\1"),
        ("[\ue021-\ue07e]", lambda m: chr(ord(m[0]) - 0xE000)),
        (r"\s+", " "),
    ]
    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text)
    return text.strip()


def _read_books(pack: Pack) -> list[_Book]:
    """The main book first, then the others in the order of their tabs."""
    root = pack.dir / EMBERS
    folders = {path.name: path for path in _folders(root / "books")}
    found: list[tuple[str, _Book]] = []
    for name in sorted({MAIN_BOOK, *folders}):
        # The main book may also be in the quest folder itself, and that copy wins.
        roots = [root / "books" / name, *([root] if name == MAIN_BOOK else [])]
        settings: dict[str, Any] = {}
        files: dict[str, dict[str, Mapping[str, Any]]] = {}
        for folder in roots:
            if (folder / "book.json").is_file():
                settings |= _read_json(folder / "book.json", pack)
            for chapter in _folders(folder / "chapters"):
                for file in sorted(chapter.glob("*.json")):
                    files.setdefault(chapter.name, {})[file.stem] = _read_json(file, pack)
        for chapter_name, content in files.items():
            if "chapter" not in content:
                raise SetupError(f"packs/{pack.slug}: the quest chapter {chapter_name} has no chapter.json.")
        found.append((name, _Book(_number(settings, "order"), settings, files)))
    found.sort(key=lambda item: (item[0] != MAIN_BOOK, item[1].order, item[0]))
    return [book for _, book in found]


def _read_tables(pack: Pack, books: Sequence[_Book]) -> dict[str, Mapping[str, Any]]:
    root = pack.dir / EMBERS
    folders = [*sorted(_folders(root / "books"), key=lambda path: (path.name == MAIN_BOOK, path.name)), root]
    return {
        file.stem: _read_json(file, pack)
        for folder in folders
        for file in sorted((folder / "reward_tables").glob("*.json"))
    }


def _folders(root: Path) -> list[Path]:
    return sorted(path for path in root.iterdir() if path.is_dir()) if root.is_dir() else []


def _read_json(path: Path, pack: Pack) -> dict[str, Any]:
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SetupError(f"packs/{pack.slug}/{path.relative_to(pack.dir)}: {error}") from error
    if not isinstance(raw, dict):
        raise SetupError(f"packs/{pack.slug}/{path.relative_to(pack.dir)} must be a JSON object.")
    return raw


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _dicts(value: Any) -> Iterable[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _id(data: Mapping[str, Any], key: str) -> str:
    value = data.get(key)
    return value if isinstance(value, str) else ""


def _word(data: Mapping[str, Any], key: str, default: str) -> str:
    return str(data.get(key) or default).lower()


def _number(data: Mapping[str, Any], key: str) -> float:
    value = data.get(key)
    return float(value) if isinstance(value, int | float) else 0.0


def _count(data: Mapping[str, Any], key: str = "count") -> int:
    value = data.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else 1


def _plural(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]
