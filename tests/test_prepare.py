from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from packtools import packops, prepare
from packtools.core import CheckFailed, Pack, SetupError

RUN_SH = '#!/usr/bin/env sh\n# java options\njava @user_jvm_args.txt @libraries/unix_args.txt "$@"\n'


def test_the_server_script_becomes_java(tmp_path: Path) -> None:
    script = tmp_path / "run.sh"
    script.write_text(RUN_SH)
    prepare.become_java(script)
    assert script.read_text().endswith('\nexec java @user_jvm_args.txt @libraries/unix_args.txt nogui "$@"\n')
    with pytest.raises(CheckFailed, match="does not start Java"):
        prepare.become_java(script)


def test_registers_only_what_changed(
    make_pack: Callable[..., Pack], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = []

    class FakeSession:
        def __enter__(self) -> FakeSession:
            return self

        def __exit__(self, *error: object) -> None:
            pass

        def hmc(self, command: str) -> None:
            commands.append(command)
            words = command.replace('"', "").split()
            version = dict(zip(("platform", "version", "build"), words[-3:], strict=True))
            saved = {"version": version, "path": Path(words[words.index("-d") + 1]).as_uri() + "/"}
            file = tmp_path / "profiles" / f"{words[words.index('-n') + 1]}.json"
            file.parent.mkdir(exist_ok=True)
            assert not file.exists()  # HeadlessMC refuses to replace a profile
            file.write_text(json.dumps(saved))

    monkeypatch.setattr(prepare, "FILES", tmp_path)
    monkeypatch.setattr(prepare, "Session", FakeSession)
    folder = tmp_path / "client"
    prepare.register(make_pack(), "profile", "demo", folder)
    prepare.register(make_pack(), "profile", "demo", folder)
    assert commands == [f'profile add -n demo -d "{folder}" neoforge 1.21.1 268']
    prepare.register(make_pack(lock={"loaders": {"neoforge": "21.1.269"}}), "profile", "demo", folder)
    assert len(commands) == 2
    prepare.register(make_pack(), "server", "demo-server", folder)
    assert commands[2].startswith("server add -f -n demo-server ")


def test_a_client_needs_a_login(
    make_pack: Callable[..., Pack], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(prepare, "CACHE", tmp_path)
    with pytest.raises(SetupError, match="account login"):
        prepare.client(make_pack(), with_packops=False)


def test_packops_config_tells_where_to_ask(tmp_path: Path) -> None:
    assert packops.configured_port(tmp_path) is None
    packops.configure(tmp_path, 1234)
    assert packops.configured_port(tmp_path) == 1234
    packops.remove_config(tmp_path)
    assert packops.configured_port(tmp_path) is None
