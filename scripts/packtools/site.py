"""just site: writes one self-contained public page for a pack."""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any
from urllib.parse import quote, urlparse

from . import site_meta
from .core import ROOT, TYPE_PATHS, Pack, Project, SetupError, say

SITE_TEMPLATE = ROOT / "templates" / "site" / "page.html"

TYPE_ORDER = ["MOD", "RESOURCE_PACK", "SHADER", "DATA_PACK", "WORLD"]
TYPE_LABELS = MappingProxyType(
    {
        "MOD": "Mods",
        "RESOURCE_PACK": "Resource packs",
        "SHADER": "Shaders",
        "DATA_PACK": "Data packs",
        "WORLD": "Worlds",
    }
)
TYPE_SUMMARIES = MappingProxyType(
    {
        "MOD": ("mod", "mods"),
        "RESOURCE_PACK": ("resource pack", "resource packs"),
        "SHADER": ("shader", "shaders"),
        "DATA_PACK": ("data pack", "data packs"),
        "WORLD": ("world", "worlds"),
    }
)
SIDE_LABELS = MappingProxyType({"BOTH": "Both", "CLIENT": "Client", "SERVER": "Server"})
PLATFORM_LABELS = MappingProxyType({"curseforge": "CurseForge", "modrinth": "Modrinth"})
LOADER_LABELS = MappingProxyType({"neoforge": "NeoForge", "forge": "Forge", "fabric": "Fabric", "quilt": "Quilt"})

# Project type to platform URL path. Unknown types get no link rather than a guess.
MODRINTH_PATHS = MappingProxyType(
    {"MOD": "mod", "RESOURCE_PACK": "resourcepack", "SHADER": "shader", "DATA_PACK": "datapack"}
)
CURSEFORGE_PATHS = MappingProxyType({"MOD": "mc-mods", "RESOURCE_PACK": "texture-packs", "SHADER": "shaders"})

OVERRIDE_EXTRAS = (".pakku/overrides", ".pakku/client-overrides", ".pakku/server-overrides")

SITE_KEYS = {"tagline", "description", "links", "configs"}
LINK_KEYS = {"label", "url"}
CONFIG_KEYS = {"name", "description", "tags", "file"}

TAGLINE_MAX = 160
DESCRIPTION_MAX = 1200
LINK_LABEL_MAX = 40
URL_MAX = 500
CONFIG_NAME_MAX = 80
CONFIG_DESCRIPTION_MAX = 280
TAG_MAX = 30
MAX_TAGS = 8
CONFIG_FILE_MAX = 300


@dataclass(frozen=True)
class Link:
    label: str
    url: str


@dataclass(frozen=True)
class ConfigHighlight:
    name: str
    description: str
    tags: tuple[str, ...]
    file: str | None


@dataclass(frozen=True)
class ConfigGroup:
    name: str
    files: tuple[str, ...]


@dataclass(frozen=True)
class ProjectLink:
    label: str
    url: str


@dataclass(frozen=True)
class ProjectEntry:
    name: str
    description: str
    monogram: str
    type: str
    side: str
    categories: tuple[str, ...]
    icon_url: str | None
    links: tuple[ProjectLink, ...]


@dataclass(frozen=True)
class Page:
    name: str
    version: str
    mc_version: str
    loader_label: str
    loader_version: str
    platforms: tuple[str, ...]
    tagline: str
    description: tuple[str, ...]
    links: tuple[Link, ...]
    config_highlights: tuple[ConfigHighlight, ...]
    config_groups: tuple[ConfigGroup, ...]
    projects: tuple[ProjectEntry, ...]

    @property
    def total_config_files(self) -> int:
        return sum(len(group.files) for group in self.config_groups)

    @property
    def type_counts(self) -> tuple[tuple[str, int], ...]:
        counts: dict[str, int] = {}
        for project in self.projects:
            counts[project.type] = counts.get(project.type, 0) + 1
        ordered = [kind for kind in TYPE_ORDER if kind in counts]
        ordered += sorted(kind for kind in counts if kind not in TYPE_ORDER)
        return tuple((kind, counts[kind]) for kind in ordered)


@dataclass(frozen=True)
class _Site:
    tagline: str | None
    description: tuple[str, ...]
    links: tuple[Link, ...]
    configs: tuple[ConfigHighlight, ...]


def load_page(pack: Pack, *, refresh_meta: bool = False) -> Page:
    """Collects the page data from the pack, its optional site.json and cached Modrinth metadata."""
    site = _load_site_json(pack)
    config_groups, inventory = _inventory_configs(pack)
    highlights = _validate_config_highlights(site.configs, inventory, pack.slug)

    exported = [project for project in pack.projects if project.exported]
    modrinth_ids = sorted(
        {project_id for project in exported if (project_id := _platform_value(project, "id", "modrinth"))}
    )
    meta: dict[str, site_meta.ProjectMeta] = {}
    if modrinth_ids:
        meta = site_meta.resolve_meta(
            pack.dir / "build" / "site-meta.json",
            modrinth_ids,
            refresh=refresh_meta,
        )

    entries: list[tuple[ProjectEntry, str]] = []
    for project in exported:
        entry = _project_entry(project, meta)
        stable = str(project.raw.get("pakku_id") or "")
        entries.append((entry, stable))
    entries.sort(key=lambda item: (item[0].name.casefold(), item[0].name, item[1]))

    loader_name, loader_version = pack.loader
    loader_label = LOADER_LABELS.get(loader_name.lower(), loader_name.capitalize())
    loader_version_text = str(loader_version)
    mc_version = str(pack.mc_version)
    name = str(pack.config.get("name") or pack.slug)
    version = str(pack.config.get("version") or "0.0.0")
    tagline = site.tagline or f"A modpack for Minecraft {mc_version} on {loader_label}."
    platforms = tuple(PLATFORM_LABELS.get(platform, platform.capitalize()) for platform in pack.platforms)

    return Page(
        name=name,
        version=version,
        mc_version=mc_version,
        loader_label=loader_label,
        loader_version=loader_version_text,
        platforms=platforms,
        tagline=tagline,
        description=site.description,
        links=site.links,
        config_highlights=highlights,
        config_groups=config_groups,
        projects=tuple(entry for entry, _ in entries),
    )


def render_page(page: Page) -> str:
    """Renders page data into the self-contained HTML template."""
    template = SITE_TEMPLATE.read_text()
    field = re.compile(r"\{\{([a-z_]+)\}\}")
    total = len(page.projects)
    replacements = {
        "title": _e(f"{page.name} — modpack for Minecraft {page.mc_version}"),
        "version": _e(page.version),
        "pack_name": _e(page.name),
        "tagline": f'<p class="tagline">{_e(page.tagline)}</p>',
        "actions": _render_actions(page.links),
        "facts": _render_facts(page),
        "about": _render_about(page.description),
        "config_panel": _render_config_panel(page),
        "controls": _render_controls(page),
        "result": f'Showing <strong id="shown">{total}</strong> of {total} projects',
        "groups": _render_groups(page),
        "empty_hidden": " hidden" if total else "",
        "colophon": _render_colophon(page),
        "category_chips": _render_category_chips(page),
        "total": str(total),
    }

    # Checks the template and not the result: names, descriptions and paths may contain {{word}} themselves.
    unknown = sorted(set(field.findall(template)) - set(replacements))
    if unknown:
        raise RuntimeError(f"Unknown page template fields: {', '.join(unknown)}")
    return field.sub(lambda match: replacements[match.group(1)], template)


def write_page(slug: str, output: Path | None = None, *, refresh_meta: bool = False) -> Path:
    """Loads, renders and atomically writes the page, then prints its path."""
    pack = Pack(slug)
    default = pack.dir.parent.parent / "site" / pack.slug / "index.html"
    destination = default if output is None else output.expanduser()
    if destination.is_dir():
        raise SetupError(f"{destination} is a folder. Give a file name, such as {destination / 'index.html'}")
    page = load_page(pack, refresh_meta=refresh_meta)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f"{destination.name}.tmp")
    temporary.write_text(render_page(page))
    temporary.replace(destination)
    say(str(destination))
    return destination


def _load_site_json(pack: Pack) -> _Site:
    path = pack.dir / "site.json"
    if not path.is_file():
        return _Site(None, (), (), ())
    try:
        raw: Any = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise SetupError(f"packs/{pack.slug}/site.json: {error}") from error
    if not isinstance(raw, dict):
        raise SetupError(f"packs/{pack.slug}/site.json must be a JSON object.")
    unknown = sorted(set(raw) - SITE_KEYS)
    if unknown:
        raise SetupError(f"packs/{pack.slug}/site.json has unknown keys: {', '.join(unknown)}")

    tagline = None
    if "tagline" in raw:
        tagline = _string(raw["tagline"], "tagline", TAGLINE_MAX)
    description: tuple[str, ...] = ()
    if "description" in raw:
        text = _string(raw["description"], "description", DESCRIPTION_MAX)
        description = tuple(part.strip() for part in re.split(r"\n\s*\n", text) if part.strip())

    links: list[Link] = []
    if "links" in raw:
        if not isinstance(raw["links"], list):
            raise SetupError(f"packs/{pack.slug}/site.json: links must be a list.")
        for index, item in enumerate(raw["links"]):
            where = f"links[{index}]"
            if not isinstance(item, dict):
                raise SetupError(f"packs/{pack.slug}/site.json: {where} must be an object.")
            _reject_unknown(item, LINK_KEYS, f"packs/{pack.slug}/site.json {where}")
            if "label" not in item or "url" not in item:
                raise SetupError(f"packs/{pack.slug}/site.json: {where} needs label and url.")
            label = _string(item["label"], f"{where}.label", LINK_LABEL_MAX)
            url = _https_url(item["url"], f"{where}.url", pack.slug)
            links.append(Link(label, url))

    configs: list[ConfigHighlight] = []
    if "configs" in raw:
        if not isinstance(raw["configs"], list):
            raise SetupError(f"packs/{pack.slug}/site.json: configs must be a list.")
        for index, item in enumerate(raw["configs"]):
            where = f"configs[{index}]"
            if not isinstance(item, dict):
                raise SetupError(f"packs/{pack.slug}/site.json: {where} must be an object.")
            _reject_unknown(item, CONFIG_KEYS, f"packs/{pack.slug}/site.json {where}")
            if "name" not in item or "description" not in item:
                raise SetupError(f"packs/{pack.slug}/site.json: {where} needs name and description.")
            config_name = _string(item["name"], f"{where}.name", CONFIG_NAME_MAX)
            config_description = _string(item["description"], f"{where}.description", CONFIG_DESCRIPTION_MAX)
            tags: list[str] = []
            if "tags" in item:
                if not isinstance(item["tags"], list):
                    raise SetupError(f"packs/{pack.slug}/site.json: {where}.tags must be a list.")
                if len(item["tags"]) > MAX_TAGS:
                    raise SetupError(f"packs/{pack.slug}/site.json: {where}.tags has too many tags.")
                for tag_index, value in enumerate(item["tags"]):
                    tags.append(_string(value, f"{where}.tags[{tag_index}]", TAG_MAX))
            file: str | None = None
            if "file" in item:
                file = _string(item["file"], f"{where}.file", CONFIG_FILE_MAX)
            configs.append(ConfigHighlight(config_name, config_description, tuple(tags), file))

    return _Site(tagline, description, tuple(links), tuple(configs))


def _validate_config_highlights(
    highlights: tuple[ConfigHighlight, ...], inventory: set[str], slug: str
) -> tuple[ConfigHighlight, ...]:
    checked: list[ConfigHighlight] = []
    for item in highlights:
        file: str | None = None
        if item.file is not None:
            file = _relative_config_path(item.file, slug)
            if file not in inventory:
                raise SetupError(
                    f"packs/{slug}/site.json: config highlight '{item.name}' names a file outside the pack's "
                    f"config inventory: {item.file}"
                )
        checked.append(ConfigHighlight(item.name, item.description, item.tags, file))
    return tuple(checked)


def _inventory_configs(pack: Pack) -> tuple[tuple[ConfigGroup, ...], set[str]]:
    overrides = pack.config.get("overrides") or []
    if not isinstance(overrides, list):
        raise SetupError(f"packs/{pack.slug}/pakku.json: overrides must be a list.")
    sources: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for value in overrides:
        if not isinstance(value, str) or not value.strip():
            raise SetupError(f"packs/{pack.slug}/pakku.json: overrides entries must be non-empty strings.")
        name = _safe_folder(value.strip(), pack.slug)
        base = pack.dir / name
        resolved = base.resolve()
        if resolved not in seen:
            seen.add(resolved)
            sources.append((name, base))
    for name in OVERRIDE_EXTRAS:
        base = pack.dir / name
        if base.is_dir():
            resolved = base.resolve()
            if resolved not in seen:
                seen.add(resolved)
                sources.append((name, base))

    # Mods, resource packs, shaders and so on that the pack bundles itself are not config files.
    bundled = [PurePosixPath(pack.folder(project_type)) for project_type in TYPE_PATHS]
    groups: list[ConfigGroup] = []
    inventory: set[str] = set()
    for name, base in sources:
        if not base.is_dir():
            continue
        files: list[str] = []
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(base)
            if any(part.startswith(".") for part in relative.parts):
                continue
            if name in OVERRIDE_EXTRAS and any(relative.is_relative_to(folder) for folder in bundled):
                continue
            files.append(relative.as_posix())
        files.sort()
        if not files:
            continue
        groups.append(ConfigGroup(name, tuple(files)))
        for file in files:
            inventory.add(f"{name}/{file}")
    return tuple(groups), inventory


def _project_entry(project: Project, meta: dict[str, site_meta.ProjectMeta]) -> ProjectEntry:
    project_type = str(project.type)
    modrinth_id = _platform_value(project, "id", "modrinth")
    project_meta = meta.get(modrinth_id) if modrinth_id else None

    name = ""
    if project_meta is not None:
        name = project_meta.title.strip()
    if not name:
        for field in ("name", "slug"):
            for platform in ("modrinth", "curseforge"):
                name = _platform_value(project, field, platform)
                if name:
                    break
            if name:
                break
    if not name:
        name = str(project.raw.get("pakku_id") or "?")

    description = project_meta.description.strip() if project_meta is not None else ""
    icon_url = project_meta.icon_url if project_meta is not None else None
    categories = project_meta.categories if project_meta is not None else ()

    side = str(project.side).upper()
    if side not in SIDE_LABELS:
        side = "BOTH"

    links: list[ProjectLink] = []
    for platform in ("modrinth", "curseforge"):
        slug = _platform_value(project, "slug", platform)
        if not slug:
            continue
        path = (MODRINTH_PATHS if platform == "modrinth" else CURSEFORGE_PATHS).get(project_type)
        if path is None:
            continue
        encoded = quote(slug, safe="-._~")
        if platform == "modrinth":
            url = f"https://modrinth.com/{path}/{encoded}"
        else:
            url = f"https://www.curseforge.com/minecraft/{path}/{encoded}"
        links.append(ProjectLink(PLATFORM_LABELS[platform], url))

    return ProjectEntry(
        name=name,
        description=description,
        monogram=_monogram(name),
        type=project_type,
        side=side,
        categories=categories,
        icon_url=icon_url,
        links=tuple(links),
    )


def _render_actions(links: tuple[Link, ...]) -> str:
    if not links:
        return ""
    items = []
    for index, link in enumerate(links):
        css = "btn" if index == 0 else "link-quiet ext"
        items.append(
            f'<a class="{css}" href="{_e(link.url)}" target="_blank" rel="noopener noreferrer">{_e(link.label)}</a>'
        )
    return f'<div class="actions">{" ".join(items)}</div>'


def _render_facts(page: Page) -> str:
    facts = [
        f'<div class="fact"><dt>Minecraft</dt><dd>{_e(page.mc_version)}</dd></div>',
        f'<div class="fact"><dt>Loader</dt><dd>{_e(page.loader_label)} {_e(page.loader_version)}</dd></div>',
        f'<div class="fact"><dt>Platforms</dt><dd>{_e(" · ".join(page.platforms))}</dd></div>',
    ]
    if page.total_config_files:
        folder_counts = " · ".join(f"{len(group.files)} {_e(group.name)}" for group in page.config_groups)
        facts.append(
            f'<div class="fact"><dt>Configs</dt><dd>{page.total_config_files}<small>{folder_counts}</small></dd></div>'
        )
    summary_parts = []
    for project_type, count in page.type_counts:
        singular, plural = TYPE_SUMMARIES.get(project_type, (project_type.lower(), project_type.lower() + "s"))
        summary_parts.append(f"{count} {singular if count == 1 else plural}")
    facts.append(
        f'<div class="fact"><dt>Projects</dt><dd>{len(page.projects)}'
        f"<small>{_e(' · '.join(summary_parts))}</small></dd></div>"
    )
    return "\n        ".join(facts)


def _render_about(paragraphs: tuple[str, ...]) -> str:
    if not paragraphs:
        return ""
    body = "".join(f"<p>{_e(paragraph)}</p>" for paragraph in paragraphs)
    return f'<div class="about">{body}</div>'


def _render_config_panel(page: Page) -> str:
    total = page.total_config_files
    if not total:
        return ""
    if page.config_highlights:
        meta = f"{len(page.config_highlights)} highlights · {total} files"
        items = []
        for item in page.config_highlights:
            tags = "".join(f'<span class="config-tag">{_e(tag)}</span>' for tag in item.tags)
            file = f'<code class="config-file">{_e(item.file)}</code>' if item.file else ""
            items.append(
                f'<li class="config-item"><div class="config-head">'
                f'<span class="config-name">{_e(item.name)}</span>{tags}</div>'
                f'<p class="config-desc">{_e(item.description)}</p>{file}</li>'
            )
        highlights_html = f'<ul class="configs">{"".join(items)}</ul>'
    else:
        meta = f"{total} files"
        highlights_html = ""
    group_items = []
    for group in page.config_groups:
        entries = "".join(f"<li>{_e(file)}</li>" for file in group.files)
        group_items.append(
            f'<div class="file-group"><h3>{_e(group.name)} <span>{len(group.files)}</span></h3><ul>{entries}</ul></div>'
        )
    return (
        '<details class="config-panel" id="configPanel" open>\n'
        "        <summary>\n"
        '          <span class="config-title">Configuration</span>\n'
        f'          <span class="config-meta">{_e(meta)}</span>\n'
        '          <span class="chev" aria-hidden="true">+</span>\n'
        "        </summary>\n"
        '        <div class="config-body">\n'
        f"          {highlights_html}\n"
        '          <details class="files">\n'
        f"            <summary>Browse {total} included config files</summary>\n"
        '            <div class="file-groups" tabindex="0" role="region" aria-label="Included config files">\n'
        f"              {''.join(group_items)}\n"
        "            </div>\n"
        "          </details>\n"
        "        </div>\n"
        "      </details>"
    )


def _render_controls(page: Page) -> str:
    total = len(page.projects)
    tabs = [
        '<button type="button" class="tab" data-type="" aria-pressed="true">'
        f'All <span class="n">{total}</span></button>'
    ]
    for project_type, count in page.type_counts:
        label = TYPE_LABELS.get(project_type, project_type.replace("_", " ").capitalize())
        tabs.append(
            f'<button type="button" class="tab" data-type="{_e(project_type)}" aria-pressed="false">'
            f'{_e(label)} <span class="n">{count}</span></button>'
        )
    tabs_html = "".join(tabs)
    return (
        '<div class="controls">\n'
        '        <div class="search-wrap" id="searchWrap" role="search" data-filled="false">\n'
        '          <svg class="search-icon" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" '
        'aria-hidden="true"><circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5 14 14" stroke-linecap="round"/></svg>\n'
        '          <label for="q" style="position:absolute;width:1px;height:1px;overflow:hidden;'
        'clip:rect(0 0 0 0);white-space:nowrap">Search projects</label>\n'
        f'          <input id="q" class="search" type="search" placeholder="Search {total} projects…" '
        'autocomplete="off" spellcheck="false">\n'
        '          <kbd class="kbd" aria-hidden="true">/</kbd>\n'
        '          <button type="button" class="qclear" id="qclear" aria-label="Clear search">&times;</button>\n'
        "        </div>\n"
        '        <div class="filters">\n'
        f'          <div class="tabs" role="group" aria-label="Project type">{tabs_html}</div>\n'
        '          <div class="side-control">\n'
        '            <label for="side">Side</label>\n'
        '            <select id="side" aria-label="Side">\n'
        '              <option value="ALL">Any side</option>\n'
        '              <option value="BOTH">Both</option>\n'
        '              <option value="CLIENT">Client</option>\n'
        '              <option value="SERVER">Server</option>\n'
        "            </select>\n"
        '            <button type="button" class="cat-trigger" id="catTrigger" aria-expanded="false" '
        'aria-controls="filterPop" aria-haspopup="dialog">\n'
        '              <span class="cat-trigger-lbl">Category</span>\n'
        '              <span class="cat-trigger-value" id="catTriggerValue">All</span>\n'
        '              <svg class="trigger-chev" viewBox="0 0 10 6" width="9" height="6" fill="none" '
        'stroke="currentColor" stroke-width="1.4" aria-hidden="true"><path d="M1 1l4 4 4-4"/></svg>\n'
        "            </button>\n"
        '            <button type="button" class="filters-trigger" id="filtersTrigger" aria-expanded="false" '
        'aria-controls="filterPop" aria-haspopup="dialog">\n'
        '              Filters <span class="filter-count" id="filterCount" hidden>0</span>\n'
        "            </button>\n"
        "          </div>\n"
        "        </div>\n"
        "      </div>"
    )


def _render_groups(page: Page) -> str:
    groups: list[str] = []
    for project_type, _ in page.type_counts:
        projects = [project for project in page.projects if project.type == project_type]
        label = TYPE_LABELS.get(project_type, project_type.replace("_", " ").capitalize())
        rows = []
        for project in projects:
            if project.icon_url:
                icon_inner = (
                    f'<span class="monogram">{_e(project.monogram)}</span>'
                    f'<img src="{_e(project.icon_url)}" alt="" loading="lazy" decoding="async" '
                    'width="42" height="42" referrerpolicy="no-referrer" onerror="this.remove()">'
                )
                icon_class = "icon has-img"
            else:
                icon_inner = f'<span class="monogram">{_e(project.monogram)}</span>'
                icon_class = "icon"
            if project.description:
                description = f'<p class="desc" title="{_e(project.description)}">{_e(project.description)}</p>'
            else:
                description = '<p class="desc desc-empty">No description available</p>'
            links = " ".join(
                f'<a href="{_e(link.url)}" target="_blank" rel="noopener noreferrer">{_e(link.label)}</a>'
                for link in project.links
            )
            if not links:
                links = '<span class="nolink">No link</span>'
            side_label = SIDE_LABELS.get(project.side, "Both")
            rows.append(
                f'<li class="row" data-type="{_e(project.type)}" data-side="{_e(project.side)}" '
                f'data-cats="{_e(" ".join(project.categories))}">\n'
                f'          <span class="{icon_class}" aria-hidden="true">{icon_inner}</span>\n'
                f'          <span class="name">{_e(project.name)}</span>\n'
                f"          {description}\n"
                f'          <span class="badge badge-{_e(project.side.lower())}">{_e(side_label)}</span>\n'
                f'          <span class="links">{links}</span>\n'
                "        </li>"
            )
        groups.append(
            f'<section class="group" data-group="{_e(project_type)}" aria-labelledby="group-{_e(project_type)}">\n'
            '      <div class="group-head">\n'
            f'        <h2 id="group-{_e(project_type)}">{_e(label)}</h2>\n'
            f'        <span class="group-count" data-count-for="{_e(project_type)}">{len(projects)}</span>\n'
            '        <span class="rule" aria-hidden="true"></span>\n'
            "      </div>\n"
            '      <ol class="rows">\n'
            f"        {chr(10).join(rows)}\n"
            "      </ol>\n"
            "    </section>"
        )
    return "\n      ".join(groups)


def _render_category_chips(page: Page) -> str:
    total = len(page.projects)
    counts: dict[str, int] = {}
    for project in page.projects:
        for category in project.categories:
            counts[category] = counts.get(category, 0) + 1
    ordered = sorted(counts, key=lambda slug: (-counts[slug], _category_label(slug).casefold(), slug))
    chips = [
        '<button type="button" class="chip cat-chip" data-cat="" data-label="All categories" '
        f'aria-pressed="true">All categories <span class="n">{total}</span></button>'
    ]
    for slug in ordered:
        label = _category_label(slug)
        chips.append(
            f'<button type="button" class="chip cat-chip" data-cat="{_e(slug)}" data-label="{_e(label)}" '
            f'aria-pressed="false">{_e(label)} <span class="n">{counts[slug]}</span></button>'
        )
    return "".join(chips)


def _render_colophon(page: Page) -> str:
    return (
        f"<span>{_e(page.name)} {_e(page.version)}</span>\n"
        f"        <span>Minecraft {_e(page.mc_version)} · {_e(page.loader_label)} {_e(page.loader_version)}</span>\n"
        '        <span class="credit">Descriptions and icons from Modrinth · links to Modrinth and CurseForge</span>'
    )


def _category_label(slug: str) -> str:
    return " ".join(word.capitalize() for word in slug.replace("_", "-").split("-") if word)


def _monogram(name: str) -> str:
    words = re.findall(r"[^\W_]+", name, flags=re.UNICODE)
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def _platform_value(project: Project, field: str, platform: str) -> str:
    values = project.raw.get(field)
    if not isinstance(values, dict):
        return ""
    value = values.get(platform)
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _e(value: str) -> str:
    return html.escape(value, quote=True)


def _string(value: Any, where: str, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SetupError(f"site.json: {where} must be a non-empty string.")
    text = value.strip()
    if len(text) > maximum:
        raise SetupError(f"site.json: {where} is longer than {maximum} characters.")
    return text


def _https_url(value: Any, where: str, slug: str) -> str:
    url = _string(value, where, URL_MAX)
    message = f"packs/{slug}/site.json: {where} must be an https URL."
    try:
        parsed = urlparse(url)
    except ValueError as error:
        raise SetupError(message) from error
    if parsed.scheme != "https" or not parsed.netloc or any(char.isspace() for char in url):
        raise SetupError(message)
    return url


def _reject_unknown(item: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = sorted(set(item) - allowed)
    if unknown:
        raise SetupError(f"{where} has unknown keys: {', '.join(unknown)}")


def _safe_folder(value: str, slug: str) -> str:
    path = PurePosixPath(value.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or not path.parts or "\\" in value or ":" in value:
        raise SetupError(f"packs/{slug}/pakku.json: unsafe override folder: {value}")
    return path.as_posix().strip("/")


def _relative_config_path(value: str, slug: str) -> str:
    if "\\" in value or ":" in value:
        raise SetupError(f"packs/{slug}/site.json: unsafe config file path: {value}")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise SetupError(f"packs/{slug}/site.json: unsafe config file path: {value}")
    return path.as_posix()
