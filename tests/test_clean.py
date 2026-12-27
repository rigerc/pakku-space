from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from packtools import clean, core, instance, levels
from packtools.core import Pack, SetupError
from packtools.instance import MARKER, locked

MakePack = Callable[..., Pack]


def put(path: Path, content: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def run_folder(slug: str, name: str) -> Path:
    return put(core.RUN / slug / name / MARKER).parent


def git(*arguments: str) -> None:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false")
    folder = str(core.PACKS.parent)
    subprocess.run(["git", "-C", folder, *identity, *arguments], check=True, capture_output=True)


def test_lists_first_and_deletes_only_with_yes(make_pack: MakePack, capsys: pytest.CaptureFixture[str]) -> None:
    pack = make_pack()
    cache = put(pack.dir / "build" / ".cache" / "mods" / "a.jar")
    clean.clean("demo", yes=False)
    assert cache.is_file()
    assert "just clean demo --yes" in capsys.readouterr().out
    clean.clean("demo", yes=True)
    assert not cache.exists()


def test_keeps_the_current_exports_and_everything_with_work_in_it(make_pack: MakePack) -> None:
    pack = make_pack()
    old, current = (put(pack.dir / "build" / "modrinth" / f"demo-{version}.mrpack") for version in ("0.9", "1.0"))
    rebuilt = [run_folder("demo", name) for name in clean.REBUILT]
    work = [run_folder("demo", name) for name in ("client", "server", "inspect", "mcp-client")]
    work += [put(core.RUN / "demo" / name) for name in ("quests/pulls/1/changes.patch", "test/logs/client.log")]
    mods, shelf = put(pack.dir / "mods" / "a.jar"), put(pack.dir / ".pakku" / "shelf" / "mods" / "own.jar")
    clean.clean(None, yes=True)
    assert not old.exists() and not any(folder.exists() for folder in rebuilt)
    assert all(path.exists() for path in (current, mods, shelf, *work))


def test_downloads_of_a_removed_pack_go_but_other_files_stay(
    make_pack: MakePack, capsys: pytest.CaptureFixture[str]
) -> None:
    make_pack()
    for name in ("mods/a.jar", "build/modrinth/a.mrpack", ".pakku/shelf/mods/b.jar"):
        put(core.PACKS / "gone" / name)
        put(core.PACKS / "played" / name)
    world = put(core.PACKS / "played" / "saves" / "world" / "level.dat")
    clean.clean(None, yes=True)
    assert not (core.PACKS / "gone").exists()
    assert world.is_file() and not (core.PACKS / "played" / "mods").exists()
    assert "kept: packs/played" in capsys.readouterr().out


def test_names_the_worlds_of_a_removed_pack_and_keeps_them(
    make_pack: MakePack, capsys: pytest.CaptureFixture[str]
) -> None:
    make_pack()
    worlds = [put(core.WORLDS / slug / "pregen" / "level.dat") for slug in ("demo", "gone")]
    clean.clean(None, yes=True)
    assert all(world.is_file() for world in worlds)
    output = capsys.readouterr().out
    assert "kept: worlds/gone" in output and "worlds/demo" not in output


def test_leaves_folders_that_are_in_use_or_not_ours(
    make_pack: MakePack, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    make_pack()
    monkeypatch.setattr(instance, "ROOT", core.RUN.parent)
    busy, running = run_folder("demo", "test/server"), run_folder("demo", "profile")
    foreign = put(core.RUN / "demo" / "profile-client" / "file").parent
    monkeypatch.setattr(clean, "game_in", lambda folder: folder == running)
    with locked(core.RUN / "demo" / "test" / ".lock"):
        clean.clean("demo", yes=True)
    assert busy.is_dir() and running.is_dir() and foreign.is_dir()
    assert capsys.readouterr().out.count("skipped") == 2


def test_the_world_of_the_client_profile_can_go(make_pack: MakePack, capsys: pytest.CaptureFixture[str]) -> None:
    make_pack()
    scene, foreign = run_folder("demo", "scene-1"), put(core.RUN / "demo" / "scene-mine" / "file")
    clean.clean("demo", yes=True)
    assert not scene.exists() and foreign.is_file()
    assert "its baseline needs a new run" in capsys.readouterr().out


def test_an_unknown_pack_is_refused(make_pack: MakePack) -> None:
    make_pack()
    with pytest.raises(SetupError, match="nothing of a pack"):
        clean.clean("typo", yes=True)


def test_removes_a_pack_that_is_in_git(make_pack: MakePack, capsys: pytest.CaptureFixture[str]) -> None:
    pack = make_pack()
    put(pack.dir / ".gitignore", "/mods/\n")
    put(pack.dir / "mods" / "a.jar")
    git("init", "--quiet")
    with pytest.raises(SetupError, match="not in Git"):
        clean.remove("demo", yes=True)
    git("add", "packs")
    git("commit", "--quiet", "-m", "pack")
    clean.remove("demo", yes=False)
    assert pack.dir.is_dir()
    clean.remove("demo", yes=True)
    assert not pack.dir.exists()
    assert "Commit it" in capsys.readouterr().out


@pytest.mark.parametrize("passes", [True, False])
def test_a_test_folder_stays_only_after_a_failure(
    make_pack: MakePack, monkeypatch: pytest.MonkeyPatch, passes: bool
) -> None:
    pack = make_pack()
    monkeypatch.setattr(levels, "ROOT", core.RUN.parent)

    def launch(pack: Pack, logs: Path) -> None:
        run_folder("demo", "test/server")
        core.check(passes, "crashed")

    monkeypatch.setattr(levels, "launch_server", launch)
    assert levels.run_tests(pack, ["server"]) is passes
    assert pack.run_dir("test", "server").exists() is not passes
    assert pack.run_dir("test", "results.json").is_file()


def test_a_worktree_finds_the_main_checkout(tmp_path: Path) -> None:
    worktree = tmp_path / "worktree"
    put(worktree / ".git", f"gitdir: {tmp_path}/main/.git/worktrees/worktree\n")
    (tmp_path / "main" / ".git").mkdir(parents=True)
    assert core.main_checkout(worktree) == tmp_path / "main"
    assert core.main_checkout(tmp_path / "main") == tmp_path / "main"
    put(tmp_path / "module" / ".git", "gitdir: ../main/.git/modules/module\n")
    assert core.main_checkout(tmp_path / "module") == tmp_path / "module"
