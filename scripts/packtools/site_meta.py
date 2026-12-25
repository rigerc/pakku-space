"""Fetches and caches Modrinth metadata for public pack pages."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .core import USER_AGENT, CheckFailed, say

API = "https://api.modrinth.com/v2/projects"
BATCH_SIZE = 100


@dataclass(frozen=True)
class ProjectMeta:
    """The player-facing metadata that a public page needs about one project."""

    title: str
    description: str
    icon_url: str | None = None
    categories: tuple[str, ...] = ()
    # Only puts projects in order. Never shown, because it is out of date the next day.
    downloads: int = 0


def fetch_projects(ids: list[str]) -> dict[str, ProjectMeta]:
    """Looks up Modrinth projects in batches, keyed by project ID."""
    found: dict[str, ProjectMeta] = {}
    for start in range(0, len(ids), BATCH_SIZE):
        batch = ids[start : start + BATCH_SIZE]
        query = urllib.parse.urlencode({"ids": json.dumps(batch, separators=(",", ":"))})
        request = urllib.request.Request(f"{API}?{query}", headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw: Any = json.loads(response.read().decode())
        except (OSError, ValueError) as error:
            raise OSError(f"Modrinth lookup failed: {error}") from error
        if not isinstance(raw, list):
            raise ValueError("Modrinth lookup returned an unexpected response")
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            project_id = entry.get("id")
            if not isinstance(project_id, str) or not project_id:
                continue
            parsed = parse_entry(entry)
            if parsed is not None:
                found[project_id] = parsed
    return found


def parse_entry(entry: dict[str, Any]) -> ProjectMeta | None:
    """Normalizes one Modrinth project response; ignores malformed entries."""
    title = _text(entry.get("title"))
    if not title:
        return None
    description = _text(entry.get("description"))
    icon = _text(entry.get("icon_url"))
    icon_url = icon if icon and icon.startswith("https://") and not any(char.isspace() for char in icon) else None
    categories: list[str] = []
    raw_categories = entry.get("categories")
    if isinstance(raw_categories, list):
        for item in raw_categories:
            slug = _text(item).lower()
            if slug and slug not in categories:
                categories.append(slug)
    downloads = entry.get("downloads")
    if not isinstance(downloads, int) or isinstance(downloads, bool) or downloads < 0:
        downloads = 0
    return ProjectMeta(title, description, icon_url, tuple(sorted(categories)), downloads)


def read_cache(file: Path) -> dict[str, ProjectMeta]:
    """Reads the metadata cache, tolerating a missing or malformed file."""
    if not file.is_file():
        return {}
    try:
        raw: Any = json.loads(file.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    found: dict[str, ProjectMeta] = {}
    for project_id, value in raw.items():
        if not isinstance(project_id, str) or not isinstance(value, dict):
            continue
        parsed = parse_entry(value)
        if parsed is not None:
            found[project_id] = parsed
    return found


def write_cache(file: Path, meta: dict[str, ProjectMeta]) -> None:
    """Writes the metadata cache in a stable order."""
    content = {
        project_id: {
            "title": value.title,
            "description": value.description,
            "icon_url": value.icon_url,
            "categories": list(value.categories),
            "downloads": value.downloads,
        }
        for project_id, value in sorted(meta.items())
    }
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_name(f"{file.name}.tmp")
    temporary.write_text(json.dumps(content, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    temporary.replace(file)


def resolve_meta(
    cache_file: Path,
    ids: Iterable[str],
    *,
    refresh: bool = False,
    required: bool = False,
    fetcher: Callable[[list[str]], dict[str, ProjectMeta]] | None = None,
) -> dict[str, ProjectMeta]:
    """Merges cached metadata with Modrinth, fetching only what is missing unless refreshed.

    A failed lookup is a warning, or an error if the metadata is required.
    """
    wanted = sorted({project_id for project_id in ids if project_id})
    cached = read_cache(cache_file)
    if not wanted:
        return {}
    needed = wanted if refresh else [project_id for project_id in wanted if project_id not in cached]
    merged = dict(cached)
    if needed:
        if fetcher is None:
            fetcher = fetch_projects
        try:
            fetched = fetcher(needed)
        except (OSError, ValueError) as error:
            if required:
                raise CheckFailed(str(error)) from error
            if any(project_id in cached for project_id in wanted):
                say(f"Warning: {error}; using cached Modrinth metadata.")
            else:
                say(f"Warning: {error}; rendering without Modrinth metadata.")
        else:
            merged.update(fetched)
            if refresh:
                for project_id in needed:
                    if project_id not in fetched:
                        merged.pop(project_id, None)
    result = {project_id: merged[project_id] for project_id in wanted if project_id in merged}
    if result != cached:
        write_cache(cache_file, result)
    return result


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
