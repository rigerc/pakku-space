from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from packtools import keybinds, packops, prepare
from packtools.core import CheckFailed, Pack, SetupError

MakePack = Callable[..., Pack]
DEFAULT_OPTIONS = {"files": [{"type": "modrinth", "file_name": "defaultoptions-neoforge-1.21.1-21.1.8.jar"}]}
NONE = keybinds.UNBOUND


def put(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def row(name: str, key: str, title: str, **more: Any) -> dict[str, Any]:
    return {
        "mapping": name,
        "title": name.title(),
        "mod": "demo",
        "category": "Demo",
        "key": key,
        "key_title": title,
    } | {
        "context": "UNIVERSAL",
        **more,
    }


class FakePackops(packops.Client):
    """Answers as Packops does, in pages of two."""

    def __init__(self, rows: list[dict[str, Any]], groups: list[dict[str, Any]] | None = None, **dry_run: Any) -> None:
        super().__init__(1)
        self.rows, self.groups = rows, groups or []
        self.dry_run = {"clashes_after": 0, "new_clashes": [], **dry_run}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.revisions = ["r1"]

    def tools(self) -> list[dict[str, Any]]:
        return [{"name": "packops_keybinds_list"}]

    def call(self, tool: str, timeout: float = 120, **arguments: Any) -> dict[str, Any]:
        self.calls.append((tool, arguments))
        if tool == "packops_keybinds_apply":
            assert arguments["dry_run"] is True
            if "error" in self.dry_run:
                raise CheckFailed(self.dry_run["error"])
            return self.dry_run
        field, rows = ("keybinds", self.rows) if tool == "packops_keybinds_list" else ("groups", self.groups)
        start = arguments["offset"]
        page = rows[start : start + 2]
        revision = self.revisions.pop(0) if len(self.revisions) > 1 else self.revisions[0]
        return {"revision": revision, field: page, "truncated": start + len(page) < len(rows)}


def page_data(page: Path) -> dict[str, Any]:
    found = re.search(r'<script type="application/json" id="data">(.*?)</script>', page.read_text(), re.DOTALL)
    assert found
    return json.loads(found[1])


# --- the prepared client -------------------------------------------------------------------------


def test_reads_the_keys_of_both_files(tmp_path: Path) -> None:
    text = "key_a:key.keyboard.k:ALT\nkey_b:key.keyboard.b:\nkey_c:key.mouse.4\nfov:0.0\nkey_a:key.keyboard.j\n"
    expected = {
        "a": ("key.keyboard.j", "NONE"),
        "b": ("key.keyboard.b", "NONE"),
        "c": ("key.mouse.4", "NONE"),
    }
    assert keybinds.read_keys(put(tmp_path / "options.txt", text)) == expected
    assert keybinds.read_keys(tmp_path / "missing.txt") == {}


def test_packops_reads_the_shares_in_the_pack(make_pack: MakePack, tmp_path: Path) -> None:
    pack, link = make_pack(), tmp_path / "client" / keybinds.PACKOPS_SHARES
    keybinds.link_shares(pack, tmp_path / "client")
    # The pack has no shares yet, and preparing does not make any.
    assert link.is_symlink() and not link.exists()
    put(pack.dir / keybinds.SHARES, "new")
    keybinds.link_shares(pack, tmp_path / "client")
    assert link.read_text() == "new"


def test_shares_written_in_the_client_are_not_lost(
    make_pack: MakePack, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pack = make_pack()
    link = put(tmp_path / "client" / keybinds.PACKOPS_SHARES, "by hand")
    keybinds.link_shares(pack, tmp_path / "client")
    assert link.is_symlink()
    assert [file.read_text() for file in pack.run_dir("keys").iterdir()] == ["by hand"]
    assert "Moved the keybind shares" in capsys.readouterr().out


def test_fresh_keys_forgets_only_keys_and_saves_them(make_pack: MakePack, tmp_path: Path) -> None:
    pack, old = make_pack(), "fov:0.5\nkey_key.jump:key.keyboard.j\nlang:en_us\n"
    options = put(tmp_path / "options.txt", old)
    keybinds.forget_keys(pack, tmp_path)
    keybinds.forget_keys(pack, tmp_path)
    assert options.read_text() == "fov:0.5\nlang:en_us\n"
    assert [file.read_text() for file in pack.run_dir("keys").iterdir()] == [old]


@pytest.fixture
def prepared(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Prepares a client without exporting, installing or registering. Collects the exports."""
    exports: list[str] = []
    monkeypatch.setattr(prepare, "require_login", lambda: None)
    monkeypatch.setattr(prepare, "place_control_mod", lambda pack: None)
    monkeypatch.setattr(prepare, "export_if_changed", lambda pack: exports.append(pack.slug))
    monkeypatch.setattr(prepare, "register", lambda *arguments: None)
    monkeypatch.setattr(prepare, "install_client", lambda pack, folder, **rest: folder.mkdir(exist_ok=True))
    monkeypatch.setattr(prepare, "is_free", lambda port: True)
    monkeypatch.setattr(packops, "jar_for", lambda pack: Path("packops.jar"))
    return exports


def test_prepare_keeps_keys_unless_asked(make_pack: MakePack, prepared: list[str]) -> None:
    pack = make_pack(DEFAULT_OPTIONS)
    folder = pack.run_dir("mcp-client")
    options = put(folder / "options.txt", "key_key.jump:key.keyboard.j\n")
    prepare.client(pack, with_packops=True, with_spark=False)
    assert "key_key.jump:key.keyboard.j" in options.read_text()
    assert (folder / keybinds.PACKOPS_SHARES).is_symlink()
    prepare.client(pack, with_packops=True, with_spark=False, fresh_keys=True)
    assert "key_" not in options.read_text()


def test_fresh_keys_needs_default_options(make_pack: MakePack, prepared: list[str]) -> None:
    with pytest.raises(SetupError, match="add default-options"):
        prepare.client(make_pack(), with_packops=True, with_spark=False, fresh_keys=True)
    assert prepared == []


# --- what a new player gets ----------------------------------------------------------------------


def test_reports_keys_that_did_not_arrive(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    put(tmp_path / keybinds.SHIPPED, "key_a:key.keyboard.k:ALT\nkey_b:key.keyboard.b:\nkey_gone:key.keyboard.g:\n")
    put(tmp_path / "options.txt", "key_a:key.keyboard.k\nkey_b:key.keyboard.b\nkey_new:key.keyboard.n\n")
    assert keybinds.report_arrival(tmp_path) == {
        "shipped": 3,
        "not_arrived": {"a": {"shipped": "ALT + key.keyboard.k", "got": "key.keyboard.k"}},
        "without_shipped_key": ["new"],
        "without_mapping": ["gone"],
    }
    output = capsys.readouterr().out
    assert "1 of 3 shipped keys arrived" in output
    assert "a: ships ALT + key.keyboard.k, a new player gets key.keyboard.k" in output


def test_says_nothing_about_a_pack_without_keys(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    put(tmp_path / "options.txt", "key_a:key.keyboard.k\n")
    assert keybinds.report_arrival(tmp_path) is None
    assert capsys.readouterr().out == ""


# --- the keymap page -----------------------------------------------------------------------------


def test_the_page_compares_the_game_with_the_pack(make_pack: MakePack, capsys: pytest.CaptureFixture[str]) -> None:
    pack = make_pack()
    # After a restart the game calls exported keys its defaults, so the pack's file has to win from default_key.
    put(
        pack.dir / keybinds.SHIPPED,
        f"key_moved:key.keyboard.k:\nkey_off:key.keyboard.o:\nkey_on:{NONE}:\nkey_same:{NONE}:\n",
    )
    put(pack.dir / keybinds.SHARES, '{"shares": [], "hidden": {"key.keyboard.m": "Forgematica"}}')
    rows = [
        row("moved", "key.keyboard.k", "Alt + K", modifier="ALT", default_key="key.keyboard.x"),
        row("off", NONE, "Not bound"),
        row("on", "key.keyboard.semicolon", "M", clashing=True),
        row("same", NONE, "Not bound", default_key="key.keyboard.p"),
        row("fresh", "key.keyboard.semicolon", "M", default_key="key.keyboard.f", clashing=True),
        row("own", "key.mouse.4", "Button 4", clashing=True, same_mod=True),
    ]
    groups = [
        {"key": "key.keyboard.semicolon", "pairs": 1},
        {
            "key": "key.keyboard.k",
            "modifier": "ALT",
            "pairs": 0,
            "explained": [{"a": "moved", "b": "own", "reason": "Different screens"}],
        },
    ]
    old_clash = {"a": "moved", "b": "off", "key": "key.keyboard.k"}
    client = FakePackops(rows, groups, clashes_after=7, new_clashes=[old_clash])
    data = page_data(keybinds.write_keymap(pack, client))

    actions = {action["id"]: action for action in data["actions"]}
    changes = {"moved": "moved", "off": "unbound", "on": "bound", "same": "", "fresh": "moved", "own": ""}
    assert {name: action["change"] for name, action in actions.items()} == changes
    assert actions["moved"]["old"] == {"key": "key.keyboard.k", "modifier": "NONE"}
    assert actions["fresh"]["old"] == {"key": "key.keyboard.f", "modifier": "NONE"}
    assert [name for name, action in actions.items() if not action["shipped"]] == ["fresh", "own"]
    assert actions["on"]["clash"] and not actions["own"]["clash"] and actions["own"]["own_clash"]
    assert data["counts"] == {
        "actions": 6, "moved": 2, "unbound": 1, "bound": 1, "unshipped": 2, "clashes": 1, "clashes_before": 7,
    }  # fmt: skip
    assert data["clashes"] == [{"key": "key.keyboard.semicolon", "modifier": "NONE"}]
    assert data["solved"] == [{"key": "key.keyboard.k", "modifier": "NONE"}]
    assert data["shares"][0]["chord"] == {"key": "key.keyboard.k", "modifier": "ALT"}
    assert {"key": "key.keyboard.m", "modifier": "NONE", "by": "Forgematica"} in data["hidden"]
    # As on the user's keyboard, without the modifier.
    assert data["labels"]["key.keyboard.semicolon"] == "M"
    assert data["labels"]["key.keyboard.k"] == "K"
    # The old keys were only tried.
    sent = client.calls[-1][1]["changes"]
    assert {"mapping": "off", "key": "key.keyboard.o", "modifier": "NONE"} in sent
    assert "Clashes: 7 in the pack, 1 now" in capsys.readouterr().out


def test_names_from_mods_cannot_become_html(make_pack: MakePack) -> None:
    evil = '</script><img src=x onerror="alert(1)">{{title}}'
    page = keybinds.write_keymap(
        make_pack(name="A <b>pack</b>"), FakePackops([row("a", "key.keyboard.k", "K", mod=evil)])
    )
    text = page.read_text()
    assert "<img" not in text and "<b>" not in text
    assert page_data(page)["actions"][0]["mod"] == evil
    assert "http" not in text.replace("http-equiv", "")


def test_clashes_before_can_be_unknown(make_pack: MakePack, capsys: pytest.CaptureFixture[str]) -> None:
    client = FakePackops([row("a", "key.keyboard.k", "K", default_key="key.keyboard.f3")], error="F3 is reserved")
    assert page_data(keybinds.write_keymap(make_pack(), client))["counts"]["clashes_before"] is None
    assert "F3 is reserved" in capsys.readouterr().out


def test_without_changes_nothing_is_tried(make_pack: MakePack) -> None:
    group = {"key": "key.keyboard.k", "pairs": 3}
    client = FakePackops([row("a", "key.keyboard.k", "K")], [group])
    assert page_data(keybinds.write_keymap(make_pack(), client))["counts"]["clashes_before"] == 3
    assert "packops_keybinds_apply" not in [tool for tool, _ in client.calls]


def test_refuses_keys_that_change_meanwhile(make_pack: MakePack) -> None:
    client = FakePackops([row("a", "key.keyboard.k", "K")])
    client.revisions = ["r1", "r2"]
    with pytest.raises(CheckFailed, match="Run this again"):
        keybinds.write_keymap(make_pack(), client)


def test_a_server_has_no_keymap(make_pack: MakePack, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(FakePackops, "tools", lambda self: [{"name": "packops_status"}])
    with pytest.raises(SetupError, match="--packops"):
        keybinds.write_keymap(make_pack(), FakePackops([]))


@pytest.mark.parametrize("text", ["{", "[]", '{"hidden": ["m"]}', '{"hidden": {"M": "Forgematica"}}'])
def test_refuses_malformed_hidden_keys(make_pack: MakePack, text: str) -> None:
    pack = make_pack()
    put(pack.dir / keybinds.SHARES, text)
    with pytest.raises(CheckFailed, match=keybinds.SHARES):
        keybinds.hidden_keys(pack)
