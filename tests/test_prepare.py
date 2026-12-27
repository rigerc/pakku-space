from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from packtools import packops, perf, prepare, spark
from packtools.core import CheckFailed, Pack, SetupError
from packtools.jvm import CLIENT_FILE, SERVER_FILE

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
        prepare.client(make_pack(), with_packops=False, with_spark=False)


def test_packops_config_tells_where_to_ask(tmp_path: Path) -> None:
    assert packops.configured_port(tmp_path) is None
    packops.configure(tmp_path, 1234)
    assert packops.configured_port(tmp_path) == 1234
    packops.remove_config(tmp_path)
    assert packops.configured_port(tmp_path) is None


@pytest.fixture
def installed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[list[str]]:
    """Prepares without exporting, installing or registering. Collects the mods that were added each time."""
    added: list[list[str]] = []

    def install(pack: Pack, folder: Path, *rest: object, mods: list[Path], **options: object) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        # The export brings its own options each time.
        (folder / SERVER_FILE).write_text("-Xmx4G\n")
        (folder / "run.sh").write_text(RUN_SH)
        added.append([mod.name for mod in mods])

    def install_inspect(pack: Pack, port: int, mcp_port: int, mods: list[Path], *rest: object) -> None:
        install(pack, pack.run_dir("inspect"), mods=mods)

    monkeypatch.setattr(prepare, "require_login", lambda: None)
    monkeypatch.setattr(prepare, "place_control_mod", lambda pack: None)
    monkeypatch.setattr(prepare, "export_if_changed", lambda pack: None)
    monkeypatch.setattr(prepare, "register", lambda *arguments: None)
    monkeypatch.setattr(prepare, "install_client", install)
    monkeypatch.setattr(perf, "install_inspect_server", install_inspect)
    monkeypatch.setattr(packops, "jar_for", lambda pack: Path("packops.jar"))
    monkeypatch.setattr(spark, "pinned_mod", lambda pack, name: Path(f"{name}.jar"))
    return added


def test_spark_is_only_there_when_asked_for(
    make_pack: Callable[..., Pack], installed: list[list[str]], capsys: pytest.CaptureFixture[str]
) -> None:
    pack = make_pack()
    options = pack.run_dir("mcp-client") / CLIENT_FILE
    prepare.client(pack, with_packops=False, with_spark=True)
    assert options.read_text().splitlines() == ["-Xmx10G", *spark.OPTIONS]
    output = capsys.readouterr().out
    assert 'game_command {"command": "/sparkc profiler stop --save-to-file"}' in output
    assert "just spark-report demo --client" in output
    prepare.client(pack, with_packops=False, with_spark=False)
    assert options.read_text() == "-Xmx10G\n"
    assert "spark" not in capsys.readouterr().out

    options = pack.run_dir("inspect") / SERVER_FILE
    prepare.server(pack, None, False, with_spark=True)
    assert options.read_text().splitlines() == ["-Xmx4G", *spark.OPTIONS]
    assert 'server_command {"command": "spark profiler stop --save-to-file"}' in capsys.readouterr().out
    prepare.server(pack, None, False, with_spark=False)
    assert options.read_text() == "-Xmx4G\n"
    assert installed == [["spark.jar"], [], ["packops.jar", "spark.jar"], ["packops.jar"]]
