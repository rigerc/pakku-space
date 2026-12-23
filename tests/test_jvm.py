from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from packtools import process
from packtools.core import TEMPLATE, Pack, SetupError
from packtools.jvm import (
    CLIENT_FILE,
    CLIENT_MEMORY,
    SERVER_FILE,
    SERVER_MEMORY,
    heap_mb,
    read_options,
    require_free_memory,
    write_options,
)  # fmt: skip


@pytest.fixture(autouse=True)
def no_memory_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SERVER_MEMORY, raising=False)
    monkeypatch.delenv(CLIENT_MEMORY, raising=False)


@pytest.mark.parametrize("name", [f".pakku/server-overrides/{SERVER_FILE}", CLIENT_FILE])
def test_new_packs_get_10_gb(name: str) -> None:
    assert (TEMPLATE / name).is_file()
    assert read_options(TEMPLATE / name, SERVER_MEMORY) == ["-Xmx10G"]


@pytest.mark.parametrize(
    ("text", "variable", "expected"),
    [
        (None, None, ["-Xmx10G"]),
        ("# only a comment\n", None, ["-Xmx10G"]),
        ("-XX:+UseZGC # why\n-Xmx6G", None, ["-XX:+UseZGC", "-Xmx6G"]),
        ("-Xms8G -Xmx8G\n-XX:+UseZGC", "4G", ["-XX:+UseZGC", "-Xmx4G"]),
        ('"-Da=b c"', "1536M", ["-Da=b c", "-Xmx1536M"]),
    ],
)
def test_read_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str | None, variable: str | None, expected: list[str]
) -> None:
    if text is not None:
        (tmp_path / "options").write_text(text)
    if variable:
        monkeypatch.setenv(SERVER_MEMORY, variable)
    assert read_options(tmp_path / "options", SERVER_MEMORY) == expected


def test_bad_values_are_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "options").write_text('"-Da')
    with pytest.raises(SetupError, match="Cannot read"):
        read_options(tmp_path / "options", SERVER_MEMORY)
    monkeypatch.setenv(SERVER_MEMORY, "lots")
    with pytest.raises(SetupError, match="must look like"):
        read_options(tmp_path / "missing", SERVER_MEMORY)
    with pytest.raises(SetupError, match="Write the memory limit"):
        heap_mb(["-Xmxlots"])


def test_heap_mb_takes_the_last_limit() -> None:
    assert heap_mb(["-Xmx1G", "-Xmx512m"]) == 512
    assert heap_mb(["-Xmx10G"]) == 10240


def test_options_survive_writing(tmp_path: Path) -> None:
    options = ["-Xmx1G", "-Da=b c", '-Dq="x"', "-Dp=a\\b", "-Dh=#1"]
    write_options(tmp_path / "options", options)
    assert read_options(tmp_path / "options", SERVER_MEMORY) == options


def test_too_little_memory_is_refused() -> None:
    with pytest.raises(SetupError, match="MB is free"):
        require_free_memory(["-Xmx99999G"])


@pytest.mark.parametrize("script", [True, False])
def test_servers_start_with_the_options_of_the_pack(
    make_pack: Callable[..., Pack], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, script: bool
) -> None:
    monkeypatch.setattr(process, "java_home", lambda pack: tmp_path)
    (tmp_path / SERVER_FILE).write_text("# note\n-Xmx64M -XX:+UseZGC")
    (tmp_path / ("run.sh" if script else "server.jar")).touch()
    server = process.Server(make_pack(), tmp_path, tmp_path / "log")
    assert server.jvm == ["-Xmx64M", "-XX:+UseZGC"]
    if script:
        assert (tmp_path / SERVER_FILE).read_text() == "-Xmx64M\n-XX:+UseZGC\n"
    else:
        assert server.command[1:] == ["-Xmx64M", "-XX:+UseZGC", "-jar", "server.jar", "nogui"]
