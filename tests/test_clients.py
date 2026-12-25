from __future__ import annotations

from pathlib import Path

import pytest

from packtools import clients
from packtools.core import SetupError


def process(folder: Path, number: int, *arguments: str) -> None:
    (folder / str(number)).mkdir()
    (folder / str(number) / "cmdline").write_bytes("\0".join([*arguments, ""]).encode())
    (folder / str(number) / "cwd").symlink_to(f"/games/{number}")


def test_finds_clients_of_every_launcher_without_showing_the_token(tmp_path: Path) -> None:
    process(tmp_path, 1, "/jdk/bin/java", "Main", "--accessToken", "secret", "--assetIndex", "17")
    process(tmp_path, 2, "java", "org.prismlauncher.EntryPoint")
    assert clients.running_clients(tmp_path) == ["process 1 in /games/1", "process 2 in /games/2"]


def test_ignores_servers_and_other_programs(tmp_path: Path) -> None:
    process(tmp_path, 1, "java", "@user_jvm_args.txt", "nogui")
    process(tmp_path, 2, "grep", "--assetIndex")
    process(tmp_path, 3, "")
    (tmp_path / "4").mkdir()
    assert clients.running_clients(tmp_path) == []


def test_refuses_while_a_client_runs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(clients, "CACHE", tmp_path)
    monkeypatch.setattr(clients, "running_clients", lambda: ["process 1 in /games/1"])
    with pytest.raises(SetupError, match="process 1"), clients.only_client():
        pass


def test_only_one_command_can_hold_the_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(clients, "CACHE", tmp_path)
    monkeypatch.setattr(clients, "running_clients", list)
    with clients.only_client(), pytest.raises(SetupError, match="Another command"), clients.only_client():
        pass
    with clients.only_client():
        pass


def test_finds_the_game_in_a_folder(tmp_path: Path) -> None:
    process(tmp_path, 1, "/jdk/bin/java", "@user_jvm_args.txt")
    process(tmp_path, 2, "bash")
    assert clients.game_in(Path("/games/1"), tmp_path)
    assert not clients.game_in(Path("/games/2"), tmp_path)
    assert not clients.game_in(Path("/games/3"), tmp_path)
