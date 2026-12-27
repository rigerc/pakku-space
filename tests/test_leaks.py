from __future__ import annotations

from collections.abc import Callable

import pytest

from packtools import leaks
from packtools.core import Pack

MakePack = Callable[..., Pack]
# Put together here, so that no scanner takes this file for a leak.
VALUE = "0a1b2c3d" * 4


@pytest.mark.parametrize(
    ("name", "text", "found"),
    [
        ("a.json", f'{{"host": "x", "token": "{VALUE}", "readToken": "{VALUE}"}}', ["token", "readToken"]),
        ("a.json", '{"password": "hunter22"}', ["password"]),
        ("a.toml", f"api_key = '{VALUE}'", ["api_key"]),
        ("a.properties", "rcon.password=hunter22\nrcon.port=1", ["rcon.password"]),
        ("a.js", f"const apiKey = '{VALUE}'; let token = readToken1234567890()", ["apiKey"]),
        ("a.txt", "-----BEGIN RSA " + "PRIVATE KEY-----", ["a private key"]),
        ("a.md", "https://discord.com/api/" + "webhooks/123/abc", ["a Discord webhook"]),
        # Not secrets.
        ("a.json", '{"password": "", "token": null, "secret": true}', []),
        ("a.json", '{"password": "changeme", "token": "${SOME_LONG_TOKEN_1}"}', []),
        ("a.json", '{"token": "minecraft:gold_ingot_block_1", "token_count": "1234567890123456"}', []),
        ("a.json", '{"token": "a short text with 1 number"}', []),
        ("block.properties", "block.1=secret_oak_door:open=true secretroomsmod:one_way_glass", []),
        ("assets/x/lang/en_us.json", '{"gui.password": "Wachtwoord"}', []),
        ("a.md", "password: hunter22", []),
    ],
)
def test_secrets(make_pack: MakePack, name: str, text: str, found: list[str]) -> None:
    pack = make_pack()
    file = pack.dir / "config" / name
    file.parent.mkdir(parents=True)
    file.write_text(text)
    problems, _ = leaks.find(pack)
    assert problems == [f"config/{name}: {what}" for what in found]
    assert not any("hunter22" in problem or VALUE in problem for problem in problems)


def test_a_finding_can_be_allowed(make_pack: MakePack) -> None:
    pack = make_pack()
    (pack.dir / "a.json").write_text('{"password": "hunter22"}')
    (problem,) = leaks.find(pack)[0]
    (pack.dir / leaks.ALLOWED).write_text(f"{problem}\n")
    assert leaks.find(pack) == ([], [])


def test_account_files_and_player_settings(make_pack: MakePack) -> None:
    pack = make_pack()
    (pack.dir / "usercache.json").write_text('[{"name": "x"}]')
    (pack.dir / "ops.json").write_text("[]")
    (pack.dir / "skins.json").write_text('{"players": {"00000000-0000-4000-8000-000000000000": {}}}')
    problems, notes = leaks.find(pack)
    assert problems == ["usercache.json: names accounts"]
    assert len(notes) == 1 and notes[0].startswith("skins.json has settings for each player")


def test_downloads_and_exports_are_not_read(make_pack: MakePack) -> None:
    pack = make_pack()
    for folder in ("mods", "build/.cache", ".pakku/shelf", ".pakku/overrides"):
        (pack.dir / folder).mkdir(parents=True)
        (pack.dir / folder / "a.json").write_text('{"password": "hunter22"}')
    assert leaks.find(pack)[0] == [".pakku/overrides/a.json: password"]
