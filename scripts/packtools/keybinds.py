"""A pack's default keys: what a prepared client starts with, what new players get, and a page of the planned keys."""

from __future__ import annotations

import html
import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from .core import ROOT, CheckFailed, Pack, SetupError, check, say
from .packops import Client
from .quests import has_mod

# Where the Default Options mod keeps the keys that new players start with.
SHIPPED = Path("config/defaultoptions/keybindings.txt")
# The shares a person accepted. Packops reads only "shares" in it; "hidden" is ours.
SHARES = "keybind-shares.json"
PACKOPS_SHARES = Path("config/packops/keybinds.json")
TEMPLATE = ROOT / "templates" / "keymap.html"

UNBOUND = "key.keyboard.unknown"
# As Default Options 21.1.8 reads it. The game writes the same lines in options.txt, without the last colon.
LINE = re.compile(r"key_([^:]+):([^:]+)(?::(.+)?)?")
KEY_NAME = re.compile(r"(key\.(keyboard|mouse)|scancode)\.[a-z0-9.]+")
MODIFIERS = ("NONE", "CONTROL", "SHIFT", "ALT")
# Keys that Minecraft reads without a mapping. Packops refuses the same ones.
RESERVED = (
    ("key.keyboard.f1", "NONE", "Minecraft: hides the HUD"),
    ("key.keyboard.f3", "NONE", "Minecraft: debug screen and its shortcuts"),
    ("key.keyboard.escape", "NONE", "Minecraft: pause menu"),
    ("key.keyboard.b", "CONTROL", "Minecraft: narrator"),
)
LISTED_KEYS = 20

# A key and its modifier, "NONE" for none.
Chord = tuple[str, str]


def read_keys(path: Path) -> dict[str, Chord]:
    """The key of each mapping in an options.txt or a keybindings.txt. Of two lines, the last one counts."""
    if not path.is_file():
        return {}
    matches = (LINE.fullmatch(line) for line in path.read_text(encoding="utf-8").splitlines())
    return {match[1]: (match[2], match[3] or "NONE") for match in matches if match}


# --- the prepared client -------------------------------------------------------------------------


def require_default_options(pack: Pack) -> None:
    if not has_mod(pack, "defaultoptions"):
        raise SetupError(
            f"{pack.slug} does not have the Default Options mod, so nothing gives new players its keys. "
            f"Add it with: bin/pakku {pack.slug} add default-options"
        )


def link_shares(pack: Pack, folder: Path) -> None:
    """Lets Packops read the shares in the pack, so that they are in git and there is only one copy."""
    link, source = folder / PACKOPS_SHARES, pack.dir / SHARES
    if link.is_symlink():
        link.unlink()
    elif link.exists():
        saved = _backup(pack, link)
        link.unlink()
        say(f"Moved the keybind shares of this client to {_relative(saved)}. Packops now reads {_relative(source)}.")
    link.parent.mkdir(parents=True, exist_ok=True)
    # Packops takes a link to a missing file as no shares.
    link.symlink_to(source)


def forget_keys(pack: Pack, folder: Path) -> None:
    """Lets the client start with the pack's keys. Default Options skips every mapping that options.txt has."""
    options = folder / "options.txt"
    lines = options.read_text(encoding="utf-8").splitlines(keepends=True) if options.is_file() else []
    kept = [line for line in lines if not line.startswith("key_")]
    if len(kept) == len(lines):
        return
    saved = _backup(pack, options)
    options.write_text("".join(kept), encoding="utf-8")
    say(f"The client starts with the pack's keys again. Its old options are in {_relative(saved)}.")


def _backup(pack: Pack, file: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = pack.run_dir("keys", f"{stamp}-{file.name}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(file, target)
    return target


def _relative(path: Path) -> Path:
    return path.relative_to(ROOT) if path.is_relative_to(ROOT) else path


# --- what a new player gets ----------------------------------------------------------------------


def report_arrival(folder: Path) -> dict[str, Any] | None:
    """Compares the keys of a client that started as a new player with those the pack ships."""
    shipped, game = read_keys(folder / SHIPPED), read_keys(folder / "options.txt")
    if not shipped or not game:
        return None
    wrong = {name: chord for name, chord in shipped.items() if name in game and game[name] != chord}
    without_key, without_mapping = sorted(game.keys() - shipped.keys()), sorted(shipped.keys() - game.keys())
    report = {
        "shipped": len(shipped),
        "not_arrived": {name: {"shipped": _text(chord), "got": _text(game[name])} for name, chord in wrong.items()},
        "without_shipped_key": without_key,
        "without_mapping": without_mapping,
    }
    arrived = len(shipped) - len(wrong) - len(without_mapping)
    say(f"  keys: {arrived} of {len(shipped)} shipped keys arrived")
    for name, chord in list(wrong.items())[:LISTED_KEYS]:
        say(f"    {name}: ships {_text(chord)}, a new player gets {_text(game[name])}")
    if len(wrong) > LISTED_KEYS:
        say(f"    and {len(wrong) - LISTED_KEYS} more, all in results.json")
    if without_mapping:
        say(f"    {len(without_mapping)} shipped keys are for actions that no mod has")
    if without_key:
        say(f"    {len(without_key)} actions have no shipped key and use their mod's own")
    return report


def _text(chord: Chord) -> str:
    key, modifier = chord
    name = "unbound" if key == UNBOUND else key
    return name if modifier == "NONE" else f"{modifier} + {name}"


# --- the keymap page -----------------------------------------------------------------------------


def write_keymap(pack: Pack, client: Client) -> Path:
    """Draws the keys of the running client next to those in the pack."""
    if "packops_keybinds_list" not in {tool["name"] for tool in client.tools()}:
        raise SetupError(f"Only a client has keybinds. Stop the server, then: just prepare {pack.slug} --packops")
    data = keymap(pack, client)
    # In a script element only "<" can end the data, and the page never reads names as HTML.
    text = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    page = (
        TEMPLATE.read_text(encoding="utf-8").replace("{{title}}", html.escape(data["name"])).replace("{{data}}", text)
    )
    target = pack.run_dir("keys", "keymap.html")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(page, encoding="utf-8")
    counts = data["counts"]
    before = "?" if counts["clashes_before"] is None else counts["clashes_before"]
    say(
        f"[{pack.slug}] {counts['actions']} actions: {counts['moved']} moved, {counts['unbound']} unbound, "
        f"{counts['bound']} newly bound. Clashes: {before} in the pack, {counts['clashes']} now."
    )
    say(str(target))
    return target


def keymap(pack: Pack, client: Client) -> dict[str, Any]:
    rows, revision = _pages(client, "packops_keybinds_list", "keybinds", 500)
    groups, seen = _pages(client, "packops_keybinds_conflicts", "groups", 200, include_explained=True)
    check(revision == seen, "The keys changed while they were read. Run this again.")

    shipped = read_keys(pack.dir / SHIPPED)
    actions = [_action(row, shipped) for row in rows]
    changed = [action for action in actions if action["change"]]
    before, solved = _clashes_before(client, changed)
    chord_of = {action["id"]: action["now"] for action in actions}
    counts = {
        "actions": len(actions),
        **{kind: sum(action["change"] == kind for action in actions) for kind in ("moved", "unbound", "bound")},
        "unshipped": sum(not action["shipped"] for action in actions),
        "clashes": sum(group["pairs"] for group in groups),
    }
    return {
        "slug": pack.slug,
        "name": pack.config["name"],
        "version": pack.version,
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "counts": {**counts, "clashes_before": counts["clashes"] if before is None and not changed else before},
        "actions": actions,
        "clashes": [_chord(group) for group in groups if group["pairs"]],
        "shares": [
            {"a": share["a"], "b": share["b"], "reason": share["reason"], "chord": chord_of[share["a"]]}
            for group in groups
            for share in group.get("explained", [])
        ],
        "solved": solved,
        "hidden": [
            *({"key": key, "modifier": modifier, "by": by} for key, modifier, by in RESERVED),
            *({"key": key, "modifier": "NONE", "by": by} for key, by in hidden_keys(pack).items()),
        ],
        "labels": _labels(rows),
    }


def hidden_keys(pack: Pack) -> dict[str, str]:
    """Keys that mods read without a mapping, and which mod that is. Packops cannot see these."""
    file = pack.dir / SHARES
    if not file.is_file():
        return {}
    try:
        content = json.loads(file.read_text(encoding="utf-8"))
    except ValueError as error:
        raise CheckFailed(f"{_relative(file)} is not valid JSON: {error}") from error
    hidden = content.get("hidden", {}) if isinstance(content, dict) else None
    valid = isinstance(hidden, dict) and all(
        KEY_NAME.fullmatch(key) and isinstance(by, str) and by for key, by in hidden.items()
    )
    check(valid, f'"hidden" in {_relative(file)} must look like {{"key.keyboard.m": "Forgematica"}}.')
    assert isinstance(hidden, dict)
    return hidden


def _pages(client: Client, tool: str, field: str, limit: int, **arguments: Any) -> tuple[list[dict[str, Any]], str]:
    """Every row of a tool that answers in pages, and the revision of the keys."""
    rows: list[dict[str, Any]] = []
    revision = ""
    while True:
        answer = client.call(tool, offset=len(rows), limit=limit, **arguments)
        check(revision in ("", answer["revision"]), "The keys changed while they were read. Run this again.")
        revision = answer["revision"]
        rows += answer[field]
        if not answer["truncated"] or not answer[field]:
            return rows, revision


def _chord(row: dict[str, Any], prefix: str = "") -> dict[str, str]:
    return {"key": row[f"{prefix}key"], "modifier": row.get(f"{prefix}modifier", "NONE")}


def _action(row: dict[str, Any], shipped: dict[str, Chord]) -> dict[str, Any]:
    now = _chord(row)
    line = shipped.get(row["mapping"])
    # Without a shipped key, players get the mod's own. The game leaves that out when the mapping still has it.
    old = _chord(row, "default_") if "default_key" in row else now
    if line:
        old = {"key": line[0], "modifier": line[1]}
    change = ""
    if now != old and not now["key"] == old["key"] == UNBOUND:
        change = "unbound" if now["key"] == UNBOUND else "bound" if old["key"] == UNBOUND else "moved"
    return {
        "id": row["mapping"],
        "title": row["title"],
        "mod": row.get("mod", "unknown"),
        "category": row["category"],
        "now": now,
        "old": old,
        "change": change,
        "shipped": line is not None,
        "clash": bool(row.get("clashing")) and not row.get("same_mod"),
        "own_clash": bool(row.get("same_mod")),
    }


def _clashes_before(client: Client, changed: list[dict[str, Any]]) -> tuple[int | None, list[dict[str, str]]]:
    """How many clashes the pack has now, and the keys where the plan solves them. Packops only tries the old keys."""
    if not changed:
        return None, []
    back = [{"mapping": action["id"], **action["old"]} for action in changed]
    try:
        answer = client.call("packops_keybinds_apply", changes=back, dry_run=True)
    except CheckFailed as error:
        # The pack may ship a key that Packops refuses, such as F3.
        say(f"Warning: the clashes in the pack could not be counted. {error}")
        return None, []
    return answer["clashes_after"], [_chord(clash) for clash in answer["new_clashes"]]


def _labels(rows: list[dict[str, Any]]) -> dict[str, str]:
    """What the user's own keyboard has on each key. The game tells it only for keys that are in use."""
    labels = {}
    for row in rows:
        if row["key"] != UNBOUND:
            title = row["key_title"]
            labels[row["key"]] = title.rsplit(" + ", 1)[-1] if "modifier" in row else title
    return labels
