"""Finds secrets and account data in a pack's own files. This repository is public."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

from .core import TYPE_PATHS, Pack

# Lines of a finding that is no secret, as 'just check' prints it: "config/a.json: token".
ALLOWED = "not-secret.txt"
MAX_BYTES = 5_000_000

CODE = {".js", ".ts", ".zs", ".java", ".glsl", ".fsh", ".vsh"}
TEXT = {".md", ".html"}
# Minecraft and launchers write these. They name accounts, or log in to one.
ACCOUNT_FILES = {
    "banned-ips.json", "banned-players.json", "launcher_accounts.json", "ops.json",
    "usercache.json", "usernamecache.json", "whitelist.json",
}  # fmt: skip

SETTING = re.compile(
    r"""(?P<key>[\w.-]+)["']?\s*[:=]\s*(?:"(?P<double>(?:\\.|[^"\\\n])*)"|'(?P<single>[^'\n]*)'|(?P<bare>[^\s"',;{}\[\]]+))"""
)
PASSWORDS = {"password", "passwd", "passphrase"}
TOKENS = {"token", "secret", "webhook", "credential", "credentials"}
KEYS = {"api", "access", "private", "auth", "secret"}
PLACEHOLDER = re.compile(r"(?i)change.?me|your|example|placeholder|none|null|true|false|[<$%{*]")
GAME_ID = re.compile(r"#?[a-z0-9_.-]+:[a-z0-9_./-]+")
KNOWN = {
    "a private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "a Discord webhook": re.compile(r"https://(?:\w+\.)?discord(?:app)?\.com/api/webhooks/\d+/"),
    "a GitHub token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_\w{40,})"),
    "a login token": re.compile(r"\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}"),
}
PLAYER = re.compile(r'"[0-9a-f]{8}-[0-9a-f]{4}-[34][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}(?:/[^"\n]*)?"\s*:')


def find(pack: Pack) -> tuple[list[str], list[str]]:
    """Problems and notes. They name the place, and never the value."""
    listed = pack.dir / ALLOWED
    allowed = {line.strip() for line in listed.read_text().splitlines()} if listed.is_file() else set()
    problems, notes = [], []
    for path in own_files(pack):
        name = path.relative_to(pack.dir).as_posix()
        text = _text(path)
        if text is None:
            continue
        # A server writes an empty list when it has none.
        if path.name in ACCOUNT_FILES and text.strip() not in ("", "[]", "{}"):
            problems.append(f"{name}: names accounts")
        problems += [f"{name}: {what}" for what in dict.fromkeys(secrets_in(text, path))]
        if PLAYER.search(text):
            notes.append(f"{name} has settings for each player, by account ID. Leave it out unless the pack needs it.")
    return [problem for problem in problems if problem not in allowed], notes


def advice(pack: Pack) -> str:
    return (
        "\nEmpty the value, or delete the file if the mod makes it again. If it was ever pushed or shared, replace it "
        f"where it is used too. If it is no secret, add its line above to packs/{pack.slug}/{ALLOWED}."
    )


def own_files(pack: Pack) -> Iterator[Path]:
    """The pack's files that Git keeps: not its downloads, exports and Pakku's working folders."""
    managed = {"build", *(pack.folder(kind).split("/")[0] for kind in TYPE_PATHS)}
    working = {(".pakku", name) for name in ("parent", "remote", "shelf")}
    for path in sorted(pack.dir.rglob("*")):
        parts = path.relative_to(pack.dir).parts
        if parts[0] not in managed and parts[:2] not in working and path.is_file():
            yield path


def secrets_in(text: str, path: Path) -> Iterator[str]:
    for what, pattern in KNOWN.items():
        if pattern.search(text):
            yield what
    # Translations have texts such as "Password", and documents talk about them.
    if path.suffix in TEXT or "lang" in path.parts:
        return
    for match in SETTING.finditer(text):
        key = match["key"]
        value = match["double"] or match["single"] or ("" if path.suffix in CODE else match["bare"]) or ""
        if _is_secret(key, value):
            yield key


def _is_secret(key: str, value: str) -> bool:
    words = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", key.rpartition(".")[2])
    last = [word.lower() for word in words[-2:]]
    # Not "token_count" or "secret_oak_door": what matters is the last word.
    if not last or PLACEHOLDER.search(value) or re.search(r"\s", value) or GAME_ID.fullmatch(value):
        return False
    if last[-1] in PASSWORDS:
        return len(value) >= 4 and value.lower() != last[-1]
    if last[-1] in TOKENS or last[-1] in ("apikey", "accesskey") or (last[-1] == "key" and last[0] in KEYS):
        return len(value) >= 16 and bool(re.search(r"\d", value))
    return False


def _text(path: Path) -> str | None:
    if path.stat().st_size > MAX_BYTES:
        return None
    content = path.read_bytes()
    return None if b"\0" in content[:4096] else content.decode("utf-8", errors="replace")
