"""just site and just site-index: render and write the public pages.

A page opens with the pack's themes as metro lines. The mods that define a theme are the stops on its line, and the
ring around a mod shows every line it is on. On the front page the packs are the lines. The full list follows.
"""

from __future__ import annotations

import html
import json
import re
import shutil
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from urllib.parse import quote

from . import core
from .core import ROOT, Pack, SetupError, say
from .site import SIDE_LABELS, TYPE_LABELS, Page, ProjectEntry, load_page, sort_key
from .site_needs import Need, Needs, map_needs
from .site_quests import Chapter, Link, Quest
from .site_themes import PLAIN_CATEGORIES, Theme, count_themes, main_mods, map_themes

TEMPLATES = ROOT / "templates" / "site"
FONT_FILES = ("cabin.woff2", "cabin-OFL.txt")

# Above this many quest chapters, the last ones share a line.
MAX_LINES = 14
# A list this long gets a heading per letter, and a strip to jump between them.
MIN_LETTERED = 40
# The background mixes the colours of this many lines.
MESH_COLORS = 5
# A folder with this many config files gets a heading of its own.
MIN_FOLDER = 3
OTHER = "other"
SIDE_ORDER = ("CLIENT", "SERVER", "BOTH")

# Line colours as (light theme, dark theme). A category has the same colour in every pack.
CATEGORY_COLORS: Mapping[str, tuple[str, str]] = MappingProxyType(
    {
        "adventure": ("#0f7a3d", "#38c172"),
        "cursed": ("#7a4b4b", "#d3a6a6"),
        "decoration": ("#c21f6a", "#ff5fa2"),
        "economy": ("#7a5c00", "#ffd54a"),
        "equipment": ("#a32440", "#e8505b"),
        "food": ("#b0307a", "#ff7ab8"),
        "game-mechanics": ("#6a42d6", "#a78bfa"),
        "library": ("#5d687d", "#b9c2d3"),
        "magic": ("#8e24b8", "#d58bff"),
        "management": ("#46556f", "#7f8ea8"),
        "minigame": ("#b03a12", "#ff8a65"),
        "mobs": ("#5a6e00", "#b5d334"),
        "optimization": ("#0b62c4", "#3d9bff"),
        "social": ("#00706a", "#6ee7d8"),
        "storage": ("#7d5a1c", "#d6a35c"),
        "technology": ("#c9200f", "#ff3b30"),
        "transportation": ("#a35400", "#ff9f1c"),
        "utility": ("#51658f", "#8fa3c8"),
        "worldgen": ("#0b7479", "#19c3c9"),
        OTHER: ("#3a4255", "#e6ebfa"),
    }
)
# The front page gives each pack one of these, in the order the packs are listed.
PACK_COLORS = (
    ("#c9200f", "#ff3b30"),
    ("#8a5a00", "#ffb800"),
    ("#0b7479", "#19c3c9"),
    ("#6a42d6", "#a78bfa"),
    ("#0f7a3d", "#38c172"),
    ("#c21f6a", "#ff5fa2"),
    ("#0b62c4", "#3d9bff"),
    ("#a35400", "#ff9f1c"),
)

# Mods and quest chapters have no colour of their own, so their lines take these in order.
NEED_COLORS = (
    "technology",
    "optimization",
    "transportation",
    "worldgen",
    "decoration",
    "adventure",
    "game-mechanics",
    "economy",
    "equipment",
    "mobs",
    "social",
    "magic",
    "storage",
    "library",
)

VIEWS = (
    '<div class="views" role="group" aria-label="Group mods by">'
    '<button type="button" data-view="" aria-pressed="true">Categories</button>'
    '<button type="button" data-view="needs" aria-pressed="false">Dependencies</button></div>'
)


@dataclass(frozen=True)
class Line:
    id: str
    label: str
    count: int
    css: str


@dataclass(frozen=True)
class LineMap:
    lines: tuple[Line, ...]
    # Maps each category, pack or chapter to the position of its line.
    positions: Mapping[str, int]

    def ids(self, members: Iterable[str]) -> str:
        """The lines that hold any of the members, for an attribute."""
        stops = sorted({self.positions[member] for member in members if member in self.positions})
        return " ".join(self.lines[stop].id for stop in stops)


@dataclass(frozen=True)
class SharedProject:
    project: ProjectEntry
    packs: tuple[Page, ...]
    # What identifies it in any of the packs.
    keys: frozenset[str]


def category_lines(projects: Sequence[ProjectEntry]) -> LineMap:
    """Gives each category a line, the most common first."""
    counts = Counter(category for project in projects for category in project.categories)
    ordered = sorted(counts, key=lambda slug: (-counts[slug], category_label(slug).casefold(), slug))
    lines = [Line(_token(slug), category_label(slug), counts[slug], _category_class(slug)) for slug in ordered]
    return LineMap(tuple(lines), {slug: index for index, slug in enumerate(ordered)})


def pack_lines(pages: Sequence[Page]) -> LineMap:
    lines = [
        Line(page.slug, page.name, len(page.projects), f"p-{index % len(PACK_COLORS)}")
        for index, page in enumerate(pages)
    ]
    return LineMap(tuple(lines), {page.slug: index for index, page in enumerate(pages)})


def need_lines(projects: Sequence[ProjectEntry], needs: Needs) -> LineMap:
    """Gives a line to each mod that enough others need, and counts those. The mod itself is a stop on it too."""
    lines = [
        Line(needs.by_position[mod].id, projects[mod].name, needs.by_position[mod].dependents, _category_class(color))
        for mod, color in zip(needs.lines, NEED_COLORS, strict=False)
    ]
    return LineMap(tuple(lines), {line.id: index for index, line in enumerate(lines)})


def chapter_lines(chapters: Sequence[Chapter]) -> LineMap:
    """Gives each quest chapter a line. If there are too many, the last ones share a line."""
    named = chapters if len(chapters) <= MAX_LINES else chapters[: MAX_LINES - 1]
    lines = [
        Line(chapter.id, chapter.title, len(chapter.quests), _category_class(color))
        for chapter, color in zip(named, NEED_COLORS, strict=False)
    ]
    positions = {chapter.id: index for index, chapter in enumerate(chapters)}
    if rest := chapters[len(named) :]:
        positions |= dict.fromkeys((chapter.id for chapter in rest), len(lines))
        # The slash keeps this apart from every chapter.
        lines.append(
            Line("/other", "Other chapters", sum(len(chapter.quests) for chapter in rest), _category_class(OTHER))
        )
    return LineMap(tuple(lines), positions)


def shared_projects(pages: Sequence[Page]) -> tuple[SharedProject, ...]:
    """Lists every project once with the packs that hold it, matched by platform identity and never by name."""
    found: list[tuple[ProjectEntry, list[Page]]] = []
    by_key: dict[str, int] = {}
    for page in pages:
        for project in page.projects:
            position = next((by_key[key] for key in project.keys if key in by_key), None)
            if position is None:
                position = len(found)
                found.append((project, []))
            entry, holders = found[position]
            if page not in holders:
                holders.append(page)
            if not entry.description and project.description:
                found[position] = (project, holders)
            for key in project.keys:
                by_key.setdefault(key, position)
    keys: dict[int, set[str]] = {}
    for key, position in by_key.items():
        keys.setdefault(position, set()).add(key)
    order = sorted(range(len(found)), key=lambda at: (*sort_key(found[at][0].name), found[at][0].keys))
    return tuple(SharedProject(found[at][0], tuple(found[at][1]), frozenset(keys.get(at, ()))) for at in order)


def render_page(page: Page, *, home_link: bool = False) -> str:
    """Renders one pack. home_link adds the way back to the front page."""
    sections: list[tuple[str, str, int, str]] = []
    mods = [project for project in page.projects if project.type == "MOD"]
    line_map = category_lines(mods)
    needs = map_needs(page.projects)
    need_map = need_lines(page.projects, needs)
    themes = map_themes(page.projects, needs)
    for project_type, count in page.type_counts:
        label = _type_label(project_type)
        has_map = project_type == "MOD"
        listed = [(position, project) for position, project in enumerate(page.projects) if project.type == project_type]
        rows = [
            _project_row(
                project,
                line_map if has_map else None,
                _need_attributes(needs.by_position[position], needs) if has_map and need_map.lines else "",
                _render_needs(page.projects, needs.by_position[position]) if has_map and need_map.lines else "",
            )
            for position, project in listed
        ]
        rows = _with_letters(rows, [project.name for _, project in listed], "No mark: needed on both")
        body = _render_list(rows)
        sections.append((_token(project_type.lower()), label, count, body))
    chapter_map = chapter_lines(page.chapters)
    if page.chapters:
        # Directly after the mods, if there are any.
        place = 1 if mods else 0
        quests = sum(len(chapter.quests) for chapter in page.chapters)
        sections.insert(place, ("quests", "Quests", quests, _render_quests(page.chapters, chapter_map)))
    if page.total_config_files:
        sections.append(("config", "Config files", page.total_config_files, _render_configs(page)))

    search = f"Search {len(page.projects)} projects"
    if page.chapters:
        search += f" and {_count(sum(line.count for line in chapter_map.lines), 'quest')}"
    return _fill(
        "page.html",
        {
            "title": _e(f"{page.name}, a Minecraft {page.mc_version} modpack"),
            "home": '<a class="home" href="../index.html" target="_self">All packs</a>' if home_link else "",
            "pack_name": _e(page.name),
            "summary": _render_summary(page, themes),
            "facts": _render_facts(page),
            "about": _render_about(page),
            "mesh": _render_mesh([f"k-{_known(theme.category)}" for theme in themes]),
            "network": _render_network(page, themes, chapter_map),
            "search": _render_search(search),
            "tabs": _render_tabs(sections),
            "tools": _render_tools(line_map, "All mods", VIEWS if need_map.lines else "", with_side=True),
            "lines": _render_line_data({"": line_map, "needs": need_map, "quests": chapter_map}),
            "source": "Descriptions, icons and categories come from Modrinth."
            + " Projects without a Client or Server mark are needed on both."
            + (" Dependencies are those that mod authors list on Modrinth and CurseForge." if need_map.lines else "")
            + (" Quests come from the pack's own quest book." if page.chapters else ""),
            "sections": "\n".join(_render_section(*section, page.name) for section in sections)
            or '<p class="nothing">This pack has no projects yet.</p>',
        },
    )


def render_index(pages: Sequence[Page]) -> str:
    """Renders the front page: every listed pack, and every project with the packs that hold it."""
    line_map = pack_lines(pages)
    shared = shared_projects(pages)
    rows = _with_letters([_shared_row(item, line_map) for item in shared], [item.project.name for item in shared])
    several = sum(1 for item in shared if len(item.packs) > 1)
    holders = {
        key: [line_map.lines[line_map.positions[pack.slug]].css for pack in item.packs]
        for item in shared
        for key in item.keys
    }
    overlap = f"{several} of {len(shared)} are in more than one pack." if several else ""
    return _fill(
        "index.html",
        {
            "title": "Modpacks",
            "summary": f"{_count(len(pages), 'pack')} with {_count(len(shared), 'project')}.",
            "overlap": overlap,
            "mesh": _render_mesh([line.css for line in line_map.lines]),
            "network": "\n".join(
                _render_pack_line(page, line, holders) for page, line in zip(pages, line_map.lines, strict=True)
            ),
            "search": _render_search(f"Search {len(shared)} projects"),
            "tools": _render_tools(line_map, "All packs", with_side=False),
            "lines": _render_line_data({"": line_map}),
            "sections": _render_section("all", "All projects", len(shared), _render_list(rows), "these packs"),
        },
    )


def write_page(
    slug: str,
    output: Path | None = None,
    *,
    refresh_meta: bool = False,
    require_meta: bool = False,
    refresh_names: bool = False,
) -> Path:
    """Loads, renders and atomically writes a pack's page, then prints its path."""
    pack = Pack(slug)
    folder = _site_folder()
    destination = folder / pack.slug / "index.html" if output is None else output.expanduser()
    if destination.is_dir():
        raise SetupError(f"{destination} is a folder. Give a file name, such as {destination / 'index.html'}")
    page = load_page(pack, refresh_meta=refresh_meta, require_meta=require_meta, refresh_names=refresh_names)
    # Links to the front page only where it exists, so that a page published alone has no dead link.
    home_link = output is None and page.listed and (folder / "index.html").is_file()
    _write(destination, render_page(page, home_link=home_link))
    return destination


def write_index(*, refresh_meta: bool = False, require_meta: bool = False, refresh_names: bool = False) -> Path:
    """Writes the front page and the page of every pack that it links to."""
    slugs = sorted(path.parent.name for path in core.PACKS.glob("*/pakku-lock.json"))
    loaded = [
        load_page(Pack(slug), refresh_meta=refresh_meta, require_meta=require_meta, refresh_names=refresh_names)
        for slug in slugs
    ]
    pages = [page for page in loaded if page.listed]
    if not pages:
        raise SetupError("There are no packs to list. Create one with: just new <slug>")
    pages.sort(key=lambda page: (page.name.casefold(), page.slug))
    folder = _site_folder()
    for page in pages:
        _write(folder / page.slug / "index.html", render_page(page, home_link=True))
    destination = folder / "index.html"
    _write(destination, render_index(pages))
    return destination


def write_sites(*, refresh_meta: bool = False, require_meta: bool = False, refresh_names: bool = False) -> Path:
    """Writes the front page and every listed page, then removes the pages of packs that no longer exist."""
    destination = write_index(refresh_meta=refresh_meta, require_meta=require_meta, refresh_names=refresh_names)
    remove_stale_sites()
    return destination


def remove_stale_sites() -> list[Path]:
    """Removes site/<slug> for every slug that is not a pack. Deletes only what this module writes."""
    folder = _site_folder()
    removed: list[Path] = []
    for page in sorted(folder.glob("*/index.html")):
        stale = page.parent
        if (core.PACKS / stale.name / "pakku-lock.json").exists():
            continue
        for name in ("index.html", "index.html.tmp", *FONT_FILES):
            (stale / name).unlink(missing_ok=True)
        try:
            stale.rmdir()
        except OSError:
            say(f"Kept {stale}: it holds other files")
        else:
            say(f"Removed {stale}")
        removed.append(stale)
    return removed


def _site_folder() -> Path:
    return core.PACKS.parent / "site"


def _write(destination: Path, content: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    for name in FONT_FILES:
        shutil.copyfile(TEMPLATES / name, destination.parent / name)
    temporary = destination.with_name(f"{destination.name}.tmp")
    temporary.write_text(content)
    temporary.replace(destination)
    say(str(destination))


def _fill(name: str, values: dict[str, str]) -> str:
    field = re.compile(r"\{\{([a-z_]+)\}\}")
    template = (TEMPLATES / name).read_text()
    values = {
        **values,
        "css": (TEMPLATES / "site.css").read_text() + _color_css(),
        "script": (TEMPLATES / "site.js").read_text(),
    }
    # Checks the template and not the result: names, descriptions and paths may contain {{word}} themselves.
    unknown = sorted(set(field.findall(template)) - set(values))
    if unknown:
        raise RuntimeError(f"Unknown page template fields: {', '.join(unknown)}")
    return field.sub(lambda match: values[match.group(1)], template)


def _color_css() -> str:
    named = [(f"k-{slug}", colors) for slug, colors in CATEGORY_COLORS.items()]
    named += [(f"p-{index}", colors) for index, colors in enumerate(PACK_COLORS)]
    values = "".join(f"--{css}:light-dark({light},{dark});" for css, (light, dark) in named)
    return f":root{{{values}}}\n" + "".join(f".{css}{{--c:var(--{css})}}\n" for css, _ in named)


def _render_mesh(names: Sequence[str]) -> str:
    """The background: the colours of the page's own first lines, so that every pack looks different."""
    names = names[:MESH_COLORS]
    blobs = "".join(f'<i style="--m:var(--{names[index % len(names)]})"></i>' for index in range(MESH_COLORS) if names)
    return f'<div class="mesh" aria-hidden="true">{blobs}</div>'


def _render_line_data(maps: Mapping[str, LineMap]) -> str:
    """The lines that the script filters by. Written so that no name can end the script element."""
    data = {
        name: [{"id": line.id, "label": line.label, "css": line.css} for line in line_map.lines]
        for name, line_map in maps.items()
        if line_map.lines
    }
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def _render_network(page: Page, themes: Sequence[Theme], chapter_map: LineMap) -> str:
    lines = [_render_theme(page.projects, theme) for theme in themes]
    if page.chapters:
        lines.append(_render_route(page.chapters, chapter_map))
    if not lines:
        return ""
    body = "\n".join(lines)
    return f'<section class="network" id="network" aria-label="What {_e(page.name)} is about">\n{body}</section>'


def _render_theme(projects: Sequence[ProjectEntry], theme: Theme) -> str:
    line = _token(theme.category)
    label = _e(category_label(theme.category))
    stops = "".join(_render_stop(projects[mod], _theme_colors(projects[mod])) for mod in theme.mods)
    if rest := theme.count - len(theme.mods):
        # Only a script can filter the list.
        stops += (
            f'<li class="rest"><button type="button" class="stop" data-choose="{line}">'
            f'<span class="disc">+{rest}</span>'
            f'<span class="stop-name">more<span class="vh"> in {label}</span></span></button></li>'
        )
    return (
        f'<section class="theme {_category_class(theme.category)}"><h2><button type="button" class="pill" '
        f'data-choose="{line}" disabled>{label} <span class="n">{theme.count}</span></button></h2>'
        f'<ul class="stops">{stops}</ul></section>'
    )


def _render_stop(project: ProjectEntry, colors: Sequence[str]) -> str:
    """One mod on a line. Its ring has a part for each line it is on, given as the names of their colours."""
    share = 100 / len(colors) if colors else 0
    parts = ",".join(
        f"var(--{color}) {_percent(index * share)} {_percent((index + 1) * share)}"
        for index, color in enumerate(colors)
    )
    ring = f' style="--ring:conic-gradient({parts})"' if len(colors) > 1 else ""
    inside = (
        f'<span class="disc"{ring}>{_render_icon(project)}</span>'
        f'<span class="stop-name">{_e(_short_name(project.name))}</span>'
    )
    # The script lights up the same mod on its other lines.
    mod = f' data-mod="{_e(project.slug)}"' if project.slug and len(colors) > 1 else ""
    if not project.links:
        return f'<li><span class="stop"{mod}>{inside}</span></li>'
    return f'<li><a class="stop" href="{_e(project.links[0].url)}"{mod}>{inside}</a></li>'


def _theme_colors(project: ProjectEntry) -> list[str]:
    return [_category_class(category) for category in project.categories if category not in PLAIN_CATEGORIES]


def _render_route(chapters: Sequence[Chapter], chapter_map: LineMap) -> str:
    """The quests as one line, with a stop for each chapter in the order of play."""
    classes = [chapter_map.lines[chapter_map.positions[chapter.id]].css for chapter in chapters]
    stops = "".join(
        f'<li><a class="stop {css}" href="#quest/{_e(chapter.id)}" target="_self"><span class="disc">'
        f'{len(chapter.quests)}</span><span class="stop-name">{_e(chapter.title)}</span></a></li>'
        for chapter, css in zip(chapters, classes, strict=True)
    )
    # A gradient needs two colours.
    colors = ",".join(f"var(--{css})" for css in (classes if len(classes) > 1 else classes * 2))
    count = sum(len(chapter.quests) for chapter in chapters)
    return (
        f'<section class="theme route" style="--run:linear-gradient(90deg,{colors})"><h2><button type="button" '
        f'class="pill" data-go="quests" disabled>Quests <span class="n">{count}</span></button></h2>'
        f'<ul class="stops">{stops}</ul></section>'
    )


def _render_pack_line(page: Page, line: Line, holders: Mapping[str, Sequence[str]]) -> str:
    """One pack on the front page. holders has the colours of the packs that hold a project, by its keys."""
    mods = [page.projects[mod] for mod in main_mods(page.projects, map_needs(page.projects))]
    stops = "".join(_render_stop(mod, holders[mod.keys[0]] if mod.keys else ()) for mod in mods)
    address = f"{_e(page.slug)}/index.html"
    if rest := len(page.projects) - len(mods):
        stops += (
            f'<li class="rest"><a class="stop" href="{address}"><span class="disc">+{rest}</span>'
            f'<span class="stop-name">more<span class="vh"> in {_e(page.name)}</span></span></a></li>'
        )
    return (
        f'<section class="theme pack {line.css}"><h2><a class="pill" href="{address}">{_e(page.name)}</a></h2>'
        f'<p class="pack-facts"><span class="holds">{_e(_contents(page))}</span>{_render_themes(page)}'
        f"<span>{_e(_facts(page))}</span></p>"
        f'<ul class="stops">{stops}</ul></section>'
    )


def _short_name(name: str) -> str:
    """Leaves out what authors add after the name, such as "(JEI)" or " - Dynamic Lights"."""
    return re.split(r" [-\u2013|(\[]", name, maxsplit=1)[0].strip() or name


def _percent(value: float) -> str:
    return f"{value:.4g}%"


def _render_summary(page: Page, themes: Sequence[Theme]) -> str:
    """What the pack holds, then what it is about unless its own tagline says that."""
    parts = []
    if mods := dict(page.type_counts).get("MOD", 0):
        parts.append(_count(mods, "mod"))
    if page.chapters:
        quests = _count(sum(len(chapter.quests) for chapter in page.chapters), "quest")
        parts.append(f"{quests} in {_count(len(page.chapters), 'chapter')}")
    text = f"{_in_a_row(parts, 'and')}." if parts else ""
    if themes and not page.tagline:
        names = _in_a_row([category_label(theme.category).lower() for theme in themes[:3]], "and")
        text += f" The biggest {'theme is' if len(themes) == 1 else 'themes are'} {names}."
    return f'<p class="summary">{_e(text.strip())}</p>' if text else ""


def _facts(page: Page) -> str:
    return f"Version {page.version}, Minecraft {page.mc_version}, {page.loader_label} {page.loader_version}"


def _render_facts(page: Page) -> str:
    # Phones leave the platforms out: every row links to them.
    platforms = f'<span class="where">, {_e(" and ".join(page.platforms))}</span>' if page.platforms else ""
    return _e(_facts(page)) + platforms


def _contents(page: Page) -> str:
    """The number of projects of each type, and of quests."""
    parts = []
    for kind, count in page.type_counts:
        label = _type_label(kind).lower()
        parts.append(f"{count} {label.removesuffix('s') if count == 1 else label}")
    if quests := sum(len(chapter.quests) for chapter in page.chapters):
        parts.append(_count(quests, "quest"))
    return ", ".join(parts) or "No projects yet"


def _render_themes(page: Page) -> str:
    """What sets the pack apart: its tagline, or else what its mods are most often about."""
    if page.tagline:
        return f"<span>{_e(page.tagline)}</span>"
    top = count_themes(page.projects)[:3]
    if not top:
        return ""
    themes = _in_a_row([f"{count} {category_label(slug).lower()}" for slug, count in top], "and")
    return f"<span>Includes {_e(themes)} mods</span>"


def _with_letters(rows: Sequence[str], names: Sequence[str], note: str = "") -> list[str]:
    """Puts a heading before the first row of each letter if the list is long. The names are in sort_key's order."""
    if len(rows) < MIN_LETTERED:
        return list(rows)
    lettered: list[str] = []
    current = ""
    for row, name in zip(rows, names, strict=True):
        letter = _letter(name)
        if letter != current:
            extra = f'<p class="note">{_e(note)}</p>' if note and not current else ""
            lettered.append(f'<li class="letter"><h3 tabindex="-1">{letter}</h3>{extra}</li>')
            current = letter
        lettered.append(row)
    return lettered


def _letter(name: str) -> str:
    # What sorts before A or after Z shares one heading, so that no heading comes twice.
    first = sort_key(name)[0][:1]
    if first < "a":
        return "#"
    return first.upper() if first <= "z" else "Other"


def _render_about(page: Page) -> str:
    parts = []
    if page.tagline:
        parts.append(f'<p class="tagline">{_e(page.tagline)}</p>')
    parts += [f"<p>{_e(paragraph)}</p>" for paragraph in page.description]
    if page.links:
        links = "".join(_external(link.url, link.label) for link in page.links)
        parts.append(f'<p class="actions">{links}</p>')
    return f'<div class="about">{"".join(parts)}</div>' if parts else ""


def _render_tabs(sections: Sequence[tuple[str, str, int, str]]) -> str:
    if len(sections) < 2:
        return ""
    tabs = "".join(
        f'<button type="button" class="tab" data-tab="{section}" aria-pressed="{str(index == 0).lower()}">'
        f'{_e(label)} <span class="n">{count}</span></button>'
        for index, (section, label, count, _) in enumerate(sections)
    )
    return f'<div class="tabs" role="group" aria-label="Show">{tabs}</div>'


def _render_search(words: str) -> str:
    return (
        f'<div class="find" role="search"><input id="q" class="search" type="search" placeholder="{_e(words)}" '
        f'aria-label="{_e(words)}" autocomplete="off" spellcheck="false"></div>'
    )


def _render_tools(line_map: LineMap, everything: str, views: str = "", *, with_side: bool) -> str:
    # site.js adds the lines, because they differ between the lists.
    lines = (
        f'<select id="line" class="pick" aria-label="{"Category" if with_side else "Pack"}">'
        f'<option value="">{_e(everything)}</option></select>'
        if line_map.lines
        else ""
    )
    side = (
        '<select id="side" class="pick" aria-label="Needed on"><option value="">Any side</option>'
        + "".join(f'<option value="{value}">Needed on {SIDE_LABELS[value].lower()}</option>' for value in SIDE_ORDER)
        + "</select>"
        if with_side
        else ""
    )
    return (
        f'<div class="tools" id="tools">{lines}{side}{views}'
        '<label class="switch"><input id="compact" type="checkbox" autocomplete="off">Compact</label></div>\n'
        '<div class="strip" id="strip" role="group" aria-label="Jump to letter" hidden></div>'
    )


def _render_section(section: str, label: str, count: int, body: str, owner: str) -> str:
    return (
        f'<section class="section" data-section="{section}" aria-label="{_e(label)} in {_e(owner)}">'
        f'<h2>{_e(label)} <span class="n">{count}</span></h2>\n{body}</section>'
    )


def _render_list(rows: Sequence[str]) -> str:
    return '<div class="list"><ul>\n' + "\n".join(rows) + "\n</ul></div>"


def _need_attributes(need: Need, needs: Needs) -> str:
    """What the script needs to draw and group a row. Direct needs come first, in the order of the row's text."""
    attributes = f' data-id="{need.id}"' if need.dependents else ""
    if need.direct:
        ids = " ".join(needs.by_position[position].id for position in (*need.direct, *need.indirect))
        attributes += f' data-needs="{ids}"'
    if need.group is not None:
        attributes += f' data-under="{needs.by_position[need.group].id}"'
    return attributes


def _render_needs(projects: Sequence[ProjectEntry], need: Need) -> str:
    # The script turns these into links.
    parts = []
    if need.direct:
        names = ", ".join(f"<a>{_e(projects[position].name)}</a>" for position in need.direct)
        parts.append(f"<span>Needs {names}</span>")
    if need.dependents:
        parts.append(f'<span><a class="by">Needed by {_count(need.dependents, "mod")}</a></span>')
    return f'<p class="needs">{" ".join(parts)}</p>' if parts else ""


def _project_row(project: ProjectEntry, line_map: LineMap | None, need_attributes: str = "", needs: str = "") -> str:
    names = "".join(
        f'<span class="{_category_class(category)}">{_e(category_label(category))}</span>'
        for category in _in_line_order(project.categories, line_map)
    )
    links = "".join(_external(link.url, link.label, f"{project.name} on {link.label}") for link in project.links)
    side = SIDE_LABELS.get(project.side, "Both")
    return _row(
        project,
        line_map.ids(project.categories) if line_map else None,
        attributes=f' data-side="{_e(project.side)}"{need_attributes}',
        categories=names if line_map else "",
        needs=needs,
        aside=f'<span class="side">{_render_side(side)}</span>',
        links=links or '<span class="nolink">No page</span>',
    )


def _render_side(side: str) -> str:
    # Most projects are needed on both sides, so only the others are marked.
    if side == SIDE_LABELS["BOTH"]:
        return f'<span class="vh">Needed on: {_e(side)}</span>'
    return f'<span class="vh">Needed on: </span>{_e(side)}'


def _render_quests(chapters: Sequence[Chapter], line_map: LineMap) -> str:
    names = {chapter.id: f"all of {chapter.title}" for chapter in chapters}
    names |= {quest.id: quest.title for chapter in chapters for quest in chapter.quests}
    rows = []
    for chapter in chapters:
        line = line_map.lines[line_map.positions[chapter.id]]
        rows.append(
            f'<li class="group {line.css}" id="quest/{_e(chapter.id)}"><h3 tabindex="-1">{_e(chapter.title)} '
            f'<span class="n">{len(chapter.quests)}</span></h3></li>'
        )
        rows += [_quest_row(quest, line, names) for quest in chapter.quests]
    return _render_list(rows)


def _quest_row(quest: Quest, line: Line, names: Mapping[str, str]) -> str:
    optional = '<span class="tag">Optional</span>' if quest.optional else ""
    description = "".join(f'<p class="desc">{_e(paragraph)}</p>' for paragraph in quest.description)
    steps = _render_steps("Task" if len(quest.tasks) == 1 else "Tasks", [_e(task) for task in quest.tasks], "task")
    # Keeps a number on one line with its item.
    rewards = _e(", ".join(quest.rewards)).replace(" × ", "&nbsp;×&nbsp;")
    steps += _render_steps("Rewards", [rewards] if rewards else [], "reward")
    for link in quest.links:
        steps += _render_steps(*_link_words(link, names))
    return (
        f'<li class="row quest" data-item id="quest/{_e(quest.id)}" data-lines="{_e(line.id)}">'
        f'<div class="what"><h4 class="name" tabindex="-1">{_e(quest.title)}</h4>{optional}{description}'
        f"{f'<dl>{steps}</dl>' if steps else ''}</div></li>"
    )


def _render_steps(label: str, values: Sequence[str], css: str = "") -> str:
    kind = f' class="{css}"' if css else ""
    return f"<div><dt>{label}</dt>{''.join(f'<dd{kind}>{value}</dd>' for value in values)}</div>" if values else ""


def _link_words(link: Link, names: Mapping[str, str]) -> tuple[str, list[str]]:
    """The label and the links for what comes before a quest, or rules it out."""
    # Every other link on the page opens a new tab.
    targets = [f'<a href="#quest/{_e(target)}" target="_self">{_e(names[target])}</a>' for target in link.targets]
    if link.kind == "exclusive":
        return "Rules out", [_in_a_row(targets, "and")]
    if link.kind == "min":
        return "After", [f"{link.count} of {', '.join(targets)}"]
    return "After", [_in_a_row(targets, "or" if link.kind == "any" else "and")]


def _in_a_row(parts: Sequence[str], word: str) -> str:
    return f" {word} ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)


def _shared_row(item: SharedProject, line_map: LineMap) -> str:
    project = item.project
    query = f"#q={quote(project.name, safe='')}"
    kind = "" if project.type == "MOD" else _type_label(project.type).removesuffix("s")
    links = "".join(
        f'<a class="{line_map.lines[line_map.positions[page.slug]].css}" href="{_e(page.slug)}/index.html{query}">'
        f"{_e(page.name)}</a>"
        for page in item.packs
    )
    return _row(
        project,
        line_map.ids(page.slug for page in item.packs),
        attributes="",
        categories="",
        aside=f'<span class="side">{_e(kind)}</span>',
        links=links,
    )


def _row(
    project: ProjectEntry,
    lines: str | None,
    *,
    attributes: str,
    categories: str,
    aside: str,
    links: str,
    needs: str = "",
) -> str:
    if lines is not None:
        attributes += f' data-lines="{_e(lines)}"'
    description = (
        f'<p class="desc">{_e(project.description)}</p>'
        if project.description
        else '<p class="desc none">No description available</p>'
    )
    names = f'<p class="cats">{categories}</p>' if categories else ""
    # The name leads to the project's own page, on every page of the site.
    name = f'<span class="name">{_e(project.name)}</span>'
    if project.links:
        name = f'<a class="name" href="{_e(project.links[0].url)}" target="_blank">{_e(project.name)}</a>'
    return (
        f'<li class="row" data-item{attributes}>{_render_icon(project)}'
        f'<div class="what">{name}{description}{needs}</div>{names}'
        f'{aside}<span class="links">{links}</span></li>'
    )


def _render_icon(project: ProjectEntry) -> str:
    # The initials show while the image loads, and stay if it fails.
    image = f'<img src="{_e(project.icon_url)}" alt="" loading="lazy">' if project.icon_url else ""
    return f'<span class="icon" aria-hidden="true">{_e(project.monogram)}{image}</span>'


def _render_configs(page: Page) -> str:
    parts = []
    if page.config_highlights:
        items = []
        for item in page.config_highlights:
            tags = "".join(f'<span class="tag">{_e(tag)}</span>' for tag in item.tags)
            file = f"<code>{_e(item.file)}</code>" if item.file else ""
            items.append(
                f"<li data-item><strong>{_e(item.name)}</strong>{tags}<p>{_e(item.description)}</p>{file}</li>"
            )
        parts.append(f'<ul class="highlights">{"".join(items)}</ul>')
    for group in page.config_groups:
        parts.append(
            f'<div class="files" data-group><h3>{_e(group.name)} <span class="n">{len(group.files)}</span></h3>'
            f"{_render_files(group.files)}</div>"
        )
    return f'<div class="configs">{"".join(parts)}</div>'


def _render_files(files: Sequence[str]) -> str:
    """Lists the files, with a heading for each folder that holds several."""
    folders: dict[str, list[str]] = {}
    for file in files:
        folder, slash, rest = file.partition("/")
        if slash:
            folders.setdefault(folder, []).append(rest)
    folders = {folder: inside for folder, inside in folders.items() if len(inside) >= MIN_FOLDER}
    loose = "".join(
        f"<li data-item data-counted>{_e(file)}</li>"
        for file in files
        if "/" not in file or file.partition("/")[0] not in folders
    )
    # Each file keeps its whole path for the search and for screen readers.
    grouped = "".join(
        f'<div class="folder" data-group><h4>{_e(folder)} <span class="n">{len(inside)}</span></h4><ul>'
        + "".join(f'<li data-item data-counted><span class="vh">{_e(folder)}/</span>{_e(file)}</li>' for file in inside)
        + "</ul></div>"
        for folder, inside in folders.items()
    )
    return (f"<ul>{loose}</ul>" if loose else "") + (f'<div class="folders">{grouped}</div>' if grouped else "")


def _external(url: str, label: str, name: str | None = None) -> str:
    title = f' aria-label="{_e(name)}"' if name else ""
    # The page opens links in a new tab through its base element.
    return f'<a href="{_e(url)}"{title}>{_e(label)}</a>'


def _in_line_order(categories: Sequence[str], line_map: LineMap | None) -> list[str]:
    positions = line_map.positions if line_map else {}
    return sorted(categories, key=lambda slug: (positions.get(slug, 0), slug))


def category_label(slug: str) -> str:
    return " ".join(word for word in slug.replace("_", "-").split("-") if word).capitalize()


def _category_class(slug: str) -> str:
    return f"k-{_known(slug)}"


def _known(slug: str) -> str:
    """The category whose colour this one has."""
    return slug if slug in CATEGORY_COLORS else OTHER


def _type_label(project_type: str) -> str:
    return TYPE_LABELS.get(project_type, project_type.replace("_", " ").capitalize())


def _token(value: str) -> str:
    """Makes a value safe for space-separated attributes and for the address."""
    return re.sub(r"[^a-z0-9-]+", "-", value.lower())


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _e(value: str) -> str:
    return html.escape(value, quote=True)
