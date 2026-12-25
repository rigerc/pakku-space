"""Collects what the public pages show about a pack. site_pages renders and writes them."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any
from urllib.parse import quote, urlparse

from . import site_meta
from .core import TYPE_PATHS, Pack, Project, SetupError
from .quests import EMBERS
from .site_quests import Chapter, load_chapters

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
SIDE_LABELS = MappingProxyType({"BOTH": "Both", "CLIENT": "Client", "SERVER": "Server"})
PLATFORM_LABELS = MappingProxyType({"curseforge": "CurseForge", "modrinth": "Modrinth"})
LOADER_LABELS = MappingProxyType({"neoforge": "NeoForge", "forge": "Forge", "fabric": "Fabric", "quilt": "Quilt"})

# Project type to platform URL path. Unknown types get no link rather than a guess.
MODRINTH_PATHS = MappingProxyType(
    {"MOD": "mod", "RESOURCE_PACK": "resourcepack", "SHADER": "shader", "DATA_PACK": "datapack"}
)
CURSEFORGE_PATHS = MappingProxyType({"MOD": "mc-mods", "RESOURCE_PACK": "texture-packs", "SHADER": "shaders"})

# What Pakku writes as name and slug when CurseForge gave it neither.
PLACEHOLDER = re.compile(r"project-\d+")

OVERRIDE_EXTRAS = (".pakku/overrides", ".pakku/client-overrides", ".pakku/server-overrides")

SITE_KEYS = {"tagline", "description", "links", "configs", "listed"}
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
    # Identifies the same project in another pack. Internal: never rendered.
    keys: tuple[str, ...] = ()
    # The name in the project's platform address.
    slug: str = ""
    # The projects this one cannot run without, as positions in Page.projects.
    needs: tuple[int, ...] = ()
    # Modrinth's download count, to put well-known projects first. Internal: never rendered.
    downloads: int = 0


@dataclass(frozen=True)
class Page:
    slug: str
    name: str
    version: str
    mc_version: str
    loader_label: str
    loader_version: str
    platforms: tuple[str, ...]
    tagline: str | None
    description: tuple[str, ...]
    links: tuple[Link, ...]
    config_highlights: tuple[ConfigHighlight, ...]
    config_groups: tuple[ConfigGroup, ...]
    projects: tuple[ProjectEntry, ...]
    listed: bool
    chapters: tuple[Chapter, ...] = ()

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
    listed: bool = True


def load_page(
    pack: Pack, *, refresh_meta: bool = False, require_meta: bool = False, refresh_names: bool = False
) -> Page:
    """Collects the page data from the pack, its optional site.json and cached Modrinth metadata."""
    site = load_site_json(pack)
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
            required=require_meta,
        )

    entries = [(_project_entry(project, meta), project) for project in exported]
    entries.sort(key=lambda item: (*sort_key(item[0].name), str(item[1].raw.get("pakku_id") or "")))
    needs = _find_needs([project for _, project in entries])

    loader_name, loader_version = pack.loader
    loader_label = LOADER_LABELS.get(loader_name.lower(), loader_name.capitalize())
    loader_version_text = str(loader_version)
    mc_version = str(pack.mc_version)
    name = str(pack.config.get("name") or pack.slug)
    version = str(pack.config.get("version") or "0.0.0")
    platforms = tuple(PLATFORM_LABELS.get(platform, platform.capitalize()) for platform in pack.platforms)

    return Page(
        slug=pack.slug,
        name=name,
        version=version,
        mc_version=mc_version,
        loader_label=loader_label,
        loader_version=loader_version_text,
        platforms=platforms,
        tagline=site.tagline,
        description=site.description,
        links=site.links,
        config_highlights=highlights,
        config_groups=config_groups,
        projects=tuple(replace(entry, needs=needs[position]) for position, (entry, _) in enumerate(entries)),
        listed=site.listed,
        chapters=load_chapters(pack, refresh_names=refresh_names),
    )


def load_site_json(pack: Pack) -> _Site:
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

    listed = raw.get("listed", True)
    if not isinstance(listed, bool):
        raise SetupError(f"packs/{pack.slug}/site.json: listed must be true or false.")

    return _Site(tagline, description, tuple(links), tuple(configs), listed)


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
        # Where the folder ends up in the game: the extra ones hold whole trees, the others are copied by name.
        target = PurePosixPath() if name in OVERRIDE_EXTRAS else PurePosixPath(name)
        files: list[str] = []
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(base)
            if any(part.startswith(".") for part in relative.parts):
                continue
            if name in OVERRIDE_EXTRAS and any(relative.is_relative_to(folder) for folder in bundled):
                continue
            inventory.add(f"{name}/{relative.as_posix()}")
            # Quests have a tab of their own, and a file name can give a hidden quest away.
            if not (target / relative.as_posix()).is_relative_to(EMBERS.as_posix()):
                files.append(relative.as_posix())
        if files:
            groups.append(ConfigGroup(name, tuple(sorted(files))))
    return tuple(groups), inventory


def sort_key(name: str) -> tuple[str, str]:
    """Sorts by the first letter or digit, so that "[Let's Do] Vinery" is under L."""
    return re.sub(r"^[\W_]+", "", name).casefold(), name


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
                if name and not PLACEHOLDER.fullmatch(name):
                    break
                name = ""
            if name:
                break
    if not name:
        # An internal ID says nothing to a player.
        name = f"Unnamed {TYPE_LABELS.get(project_type, 'Projects').removesuffix('s').lower()}"

    description = project_meta.description.strip() if project_meta is not None else ""
    icon_url = project_meta.icon_url if project_meta is not None else None
    categories = project_meta.categories if project_meta is not None else ()

    side = str(project.side).upper()
    if side not in SIDE_LABELS:
        side = "BOTH"

    slugs = [_platform_value(project, "slug", platform) for platform in ("modrinth", "curseforge")]
    keys = [f"modrinth {modrinth_id}"] if modrinth_id else []
    links: list[ProjectLink] = []
    for platform in ("modrinth", "curseforge"):
        slug = _platform_value(project, "slug", platform)
        if not slug:
            continue
        if platform == "curseforge":
            # CurseForge slugs are unique only within one project type.
            keys.append(f"curseforge {project_type} {slug}")
        if PLACEHOLDER.fullmatch(slug):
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
        keys=tuple(keys),
        slug=next((slug for slug in slugs if slug and not PLACEHOLDER.fullmatch(slug)), ""),
        downloads=project_meta.downloads if project_meta is not None else 0,
    )


def _find_needs(projects: list[Project]) -> list[tuple[int, ...]]:
    """Finds what each project needs, as positions. Leaves out anything that is not in the pack."""
    positions: dict[tuple[str, str], int] = {}
    for position, project in enumerate(projects):
        positions["pakku", str(project.raw.get("pakku_id"))] = position
        for platform, project_id in (project.raw.get("id") or {}).items():
            positions[platform, str(project_id)] = position
    found: list[tuple[int, ...]] = []
    for position, project in enumerate(projects):
        wanted = [("pakku", str(link)) for link in project.raw.get("pakku_links") or []]
        for file in project.files:
            wanted += [(str(file.get("type")), str(item)) for item in file.get("required_dependencies") or []]
        found.append(tuple(sorted({positions[key] for key in wanted if key in positions} - {position})))
    return found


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
