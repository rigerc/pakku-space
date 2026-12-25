"""The English names of what the quests mention, by ID.

They come from the mods' jars, which are not in Git. A pack therefore keeps the names it uses in site-names.json, so
that its page is the same on every computer.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

from . import core
from .core import Pack, SetupError

FILE = "site-names.json"
# Each kind of ID with its translation keys, the first match wins. Advancements have a file of their own instead.
KINDS: Mapping[str, tuple[str, ...]] = {
    "items": ("item.{}", "block.{}"),
    "tags": ("tag.item.{}",),
    "entities": ("entity.{}",),
    "biomes": ("biome.{}",),
    "advancements": (),
}
ADVANCEMENT = re.compile(r"data/([^/]+)/advancements?/(.+)\.json")
LANGUAGE = re.compile(r"assets/[^/]+/lang/en_us\.json")
COLOR_CODE = re.compile(r"§.")


class Names:
    """Looks up names and remembers which ones were asked for."""

    def __init__(self, known: Mapping[str, Mapping[str, str]]) -> None:
        self._known = known
        self.used: set[tuple[str, str]] = set()

    def find(self, kind: str, identifier: str) -> str:
        """The name in the game, or else the ID in plain words."""
        if ":" not in identifier:
            identifier = f"minecraft:{identifier}"
        self.used.add((kind, identifier))
        return self._known.get(kind, {}).get(identifier) or in_words(identifier)

    @property
    def missing(self) -> list[str]:
        # Few tags have a name, and their ID reads well enough.
        return sorted({item for kind, item in self.used if kind != "tags" and item not in self._known.get(kind, {})})


def in_words(identifier: str) -> str:
    """Turns c:ingots/iron into "iron ingots"."""
    parts = identifier.split(":", 1)[-1].split("/")
    return " ".join(reversed(parts)).replace("_", " ").replace("-", " ").strip()


def read(pack: Pack) -> Names:
    path = pack.dir / FILE
    if not path.is_file():
        return Names({})
    try:
        raw: Any = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise SetupError(f"packs/{pack.slug}/{FILE}: {error}") from error
    if (
        not isinstance(raw, dict)
        or set(raw) - set(KINDS)
        or not all(
            isinstance(names, dict) and all(isinstance(n, str) for n in names.values()) for names in raw.values()
        )
    ):
        raise SetupError(f"packs/{pack.slug}/{FILE} is not a list of names. Write it again with --refresh-names.")
    return Names(raw)


def refresh(pack: Pack, used: Iterable[tuple[str, str]]) -> Names:
    """Reads the names of these IDs from the jars and keeps them in the pack."""
    texts, advancements = _read_jars(_jars(pack))
    known: dict[str, dict[str, str]] = {}
    for kind, identifier in sorted(used):
        if kind == "advancements":
            name = _advancement(advancements.get(identifier), texts)
        else:
            key = identifier.replace(":", ".").replace("/", ".")
            name = next((texts[k] for form in KINDS[kind] if (k := form.format(key)) in texts), "")
        name = COLOR_CODE.sub("", name).strip()
        if name:
            known.setdefault(kind, {})[identifier] = name
    path = pack.dir / FILE
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(json.dumps(known, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    temporary.replace(path)
    return Names(known)


def _jars(pack: Pack) -> list[Path]:
    mods = sorted((pack.dir / pack.folder("MOD")).glob("*.jar"))
    if not mods:
        raise SetupError(f"packs/{pack.slug} has no mods to read names from. Run: just check {pack.slug}")
    # The installed server that the packs share, or any pack's server of this Minecraft version.
    server = f"libraries/net/minecraft/server/{pack.mc_version}-*/server-*.jar"
    places = (core.CACHE / "servers").glob(f"*/{server}"), core.RUN.glob(f"*/*/{server}")
    found = [path for place in places for path in sorted(place)]
    minecraft = next((path for path in found if _has_language(path)), None)
    if minecraft is None:
        raise SetupError(
            f"There is no Minecraft {pack.mc_version} server to read names from. "
            f"Run: just test {pack.slug} --only server"
        )
    # Later jars win, and mods may rename what Minecraft has.
    return [minecraft, *mods]


def _has_language(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as jar:
            return "assets/minecraft/lang/en_us.json" in jar.namelist()
    except (OSError, zipfile.BadZipFile):
        return False


def _read_jars(paths: Iterable[Path]) -> tuple[dict[str, str], dict[str, Any]]:
    texts: dict[str, str] = {}
    advancements: dict[str, Any] = {}
    for path in paths:
        for name, content in _files(path):
            # Mod authors leave line breaks in strings, and a few ship files that are no JSON at all.
            try:
                data: Any = json.loads(content.decode("utf-8-sig"), strict=False)
            except ValueError:
                continue
            if not isinstance(data, dict):
                continue
            if match := ADVANCEMENT.fullmatch(name):
                advancements[f"{match[1]}:{match[2]}"] = data
            else:
                texts |= {key: value for key, value in data.items() if isinstance(value, str)}
    return texts, advancements


def _files(source: Path | io.BytesIO) -> Iterator[tuple[str, bytes]]:
    """The language files and advancements in a jar and in the jars inside it."""
    try:
        with zipfile.ZipFile(source) as jar:
            for name in jar.namelist():
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    yield from _files(io.BytesIO(jar.read(name)))
                elif LANGUAGE.fullmatch(name) or (ADVANCEMENT.fullmatch(name) and "/recipes/" not in name):
                    yield name, jar.read(name)
    except zipfile.BadZipFile:
        return


def _advancement(data: Any, texts: Mapping[str, str]) -> str:
    """What an advancement asks for: its description, or its title if it has none."""
    display = data.get("display") if isinstance(data, dict) else None
    if not isinstance(display, dict):
        return ""
    return plain_text(display.get("description"), texts) or plain_text(display.get("title"), texts)


def plain_text(component: Any, texts: Mapping[str, str]) -> str:
    """The words of one of Minecraft's text components."""
    if isinstance(component, str):
        return component
    if isinstance(component, list):
        return "".join(plain_text(part, texts) for part in component)
    if not isinstance(component, dict):
        return ""
    key = component.get("translate")
    text = texts.get(key) if isinstance(key, str) else None
    for field in ("text", "fallback"):
        if text is None and isinstance(component.get(field), str):
            text = component[field]
    return (text or "") + plain_text(component.get("extra"), texts)
