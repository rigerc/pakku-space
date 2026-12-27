from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from packtools import clients, levels
from packtools.core import Pack, SetupError


def test_client_test_needs_a_display(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    with pytest.raises(SetupError, match="--only server"):
        levels.require_display()


def test_any_display_will_do(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1")
    levels.require_display()


def test_chat_leaves_out_other_lines_colours_and_empty_messages() -> None:
    log = "\n".join(
        [
            "[23:05:37] [Render thread/INFO] [mixin/]:       BeforeConstant found LdcInsn [CHAT] {}",
            "[23:08:40] [Render thread/INFO] [minecraft/ChatComponent]: [CHAT] ",
            "[23:08:40] [Render thread/INFO] [minecraft/ChatComponent]: [CHAT] §cShaders§r failed [1]",
            "[23:08:41] [Render thread/INFO] (Minecraft) [CHAT] from Fabric",
            "[23:08:42] [Render thread/INFO]: [CHAT] from vanilla",
        ]
    )
    assert levels.chat_messages(log) == ["Shaders failed [1]", "from Fabric", "from vanilla"]


def test_long_chat_is_shortened_in_the_output_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    log = tmp_path / "client.log"
    log.write_text("".join(f"[1:00:00] [Render thread/INFO]: [CHAT] message {n}\n" for n in range(60)))
    assert len(levels.report_chat(log)) == 60
    output = capsys.readouterr().out
    assert "last 50 of 60" in output
    assert "message 9\n" not in output
    assert "message 59\n" in output


def test_client_starts_with_the_packs_default_options(tmp_path: Path) -> None:
    defaults = tmp_path / levels.DEFAULT_OPTIONS
    defaults.parent.mkdir(parents=True)
    defaults.write_text("guiScale:3\nfullscreen:true")
    levels.write_client_options(tmp_path)
    lines = (tmp_path / "options.txt").read_text().splitlines()
    # NeoForge does not start when an option is there twice.
    assert lines == ["guiScale:3", *levels.CLIENT_OPTIONS.splitlines()]


def test_options_the_pack_ships_replace_its_defaults(tmp_path: Path) -> None:
    (tmp_path / "options.txt").write_text("guiScale:2\n")
    levels.write_client_options(tmp_path)
    assert (tmp_path / "options.txt").read_text() == "guiScale:2\n" + levels.CLIENT_OPTIONS


def test_a_refused_test_leaves_the_exports_alone(
    make_pack: Callable[..., Pack], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exported: list[str] = []
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(levels.build, "export_if_changed", lambda pack: exported.append(pack.slug))
    monkeypatch.setattr(clients, "CACHE", tmp_path)
    monkeypatch.setattr(clients, "running_clients", lambda: ["process 1 in /games/1"])
    with pytest.raises(SetupError, match="process 1"):
        levels.run_tests(make_pack(), export=True)
    assert exported == []
