"""Keeps the quests edited on the server of `just prepare --server`, and turns those edits into a patch for the pack."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from .core import ROOT, Pack, SetupError, check, say

EMBERS = Path("config/embersquesting")
QUESTPACKS = Path("config/boundless/questpacks")
# Ember's Questing writes these itself. A pack may still ship its own textures in pack/, so they are never touched.
MADE_BY_EMBERS = {"pack", "previews", "problems.txt"}
QUESTPACK_ID = re.compile(r"[a-z0-9_-][a-z0-9._-]*")

# Quest files by their path in the pack, which is also their path on the server.
Quests = dict[Path, bytes]


class Session:
    """The quests on a pack's prepared server, next to those in the pack.

    The baseline is what the session started from. A file that differs from it was edited in the session.
    """

    def __init__(self, pack: Pack) -> None:
        self.pack = pack
        self.server = pack.run_dir("inspect")
        self.folder = pack.run_dir("quests")
        self.baseline = self.folder / "baseline"
        self._state = self.folder / "session.json"
        state = json.loads(self._state.read_text()) if self._state.is_file() else {}
        self.questpack: str = state.get("questpack", "")
        self.questpacks: set[str] = {*state.get("questpacks", []), *_questpacks(pack)}

    def choose_questpack(self, wanted: str | None) -> str:
        """The Boundless questpack Packops edits, or "" if the pack has no Boundless or the choice is open."""
        if not has_mod(self.pack, "boundless"):
            if wanted:
                raise SetupError(f"{self.pack.slug} does not have Boundless, so --questpack has no use.")
            return ""
        found = _questpacks(self.pack)
        if wanted is not None and not QUESTPACK_ID.fullmatch(wanted):
            raise SetupError(f"'{wanted}' is not a valid questpack: use lowercase letters, digits, '.', '_' and '-'.")
        chosen = wanted or self.questpack or (found[0] if len(found) == 1 else "")
        if chosen:
            self.questpack = chosen
            self.questpacks.add(chosen)
        else:
            say(f"The pack has {len(found)} questpacks. To edit one, or start a new one, add --questpack <id>.")
        return chosen

    def files(self, root: Path) -> Quests:
        found: Quests = {}
        for folder in (EMBERS, *(QUESTPACKS / name for name in sorted(self.questpacks))):
            for path in sorted((root / folder).rglob("*")):
                inner = path.relative_to(root / folder)
                if path.is_file() and not (folder == EMBERS and inner.parts[0] in MADE_BY_EMBERS):
                    found[folder / inner] = path.read_bytes()
        return found

    def edits(self) -> dict[Path, bytes | None]:
        """What the session changed and the pack does not have yet. None is a deleted file."""
        if not self.baseline.is_dir() or not self.server.is_dir():
            return {}
        before, now, pack = self.files(self.baseline), self.files(self.server), self.files(self.pack.dir)
        names = sorted({*before, *now})
        return {n: now.get(n) for n in names if now.get(n) != before.get(n) and now.get(n) != pack.get(n)}

    def sync(self, edits: dict[Path, bytes | None]) -> None:
        """Gives the server the pack's quests with these edits on top."""
        pack, before = self.files(self.pack.dir), self.files(self.baseline)
        self._write(self.server, _merge(pack, edits))
        if self.questpack:
            # Packops refuses a questpack that has no folder yet.
            (self.server / QUESTPACKS / self.questpack).mkdir(parents=True, exist_ok=True)
        # An edited file keeps its old baseline, which shows later whether the pack changed it too.
        self._write(self.baseline, _merge(pack, {name: before.get(name) for name in edits}))
        self.baseline.mkdir(parents=True, exist_ok=True)
        state = {"questpack": self.questpack, "questpacks": sorted(self.questpacks)}
        self._state.write_text(json.dumps(state, indent=2) + "\n")

    def _write(self, root: Path, files: Quests) -> None:
        for name in self.files(root):
            if name not in files:
                (root / name).unlink()
                _remove_empty_folders(root / name.parent, root)
        for name, content in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(content)

    def pull(self) -> Path | None:
        """Saves the edits as a patch for the pack as it is now. Never writes to the pack."""
        edits = self.edits()
        if not edits:
            return None
        pack, before = self.files(self.pack.dir), self.files(self.baseline)
        out = self._new_folder()
        patch = out / "changes.patch"
        patch.write_bytes(_patch(self.pack, {n: pack[n] for n in edits if n in pack}, _merge({}, edits)))
        report = {
            "added": _names(n for n in edits if n not in pack),
            "changed": _names(n for n, content in edits.items() if n in pack and content is not None),
            "deleted": _names(n for n, content in edits.items() if n in pack and content is None),
            # The patch would undo what someone else did to these files in the pack.
            "also_changed_in_pack": _names(n for n in edits if pack.get(n) != before.get(n)),
        }
        (out / "pull.json").write_text(json.dumps(report, indent=2) + "\n")
        return out

    def _new_folder(self) -> Path:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        out = self.folder / "pulls" / stamp
        out.mkdir(parents=True)
        return out


def _questpacks(pack: Pack) -> list[str]:
    root = pack.dir / QUESTPACKS
    return sorted(path.name for path in root.iterdir() if path.is_dir()) if root.is_dir() else []


def has_mod(pack: Pack, prefix: str) -> bool:
    """Goes by file name, because the platforms name the project differently."""
    names = [file["file_name"] for project in pack.projects if project.exported for file in project.files]
    return any(re.match(rf"{prefix}-.*\.jar$", name) for name in names)


def _merge(files: Quests, changes: dict[Path, bytes | None]) -> Quests:
    return {name: content for name, content in {**files, **changes}.items() if content is not None}


def _names(paths: Iterable[Path]) -> list[str]:
    return [path.as_posix() for path in paths]


def _remove_empty_folders(folder: Path, root: Path) -> None:
    while folder != root and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent


def _patch(pack: Pack, before: Quests, after: Quests) -> bytes:
    with tempfile.TemporaryDirectory() as temporary:
        for side, files in (("a", before), ("b", after)):
            root = Path(temporary, side, "packs", pack.slug)
            root.mkdir(parents=True)
            for name, content in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes(content)
        command = ["git", "-c", "core.quotepath=off", "-c", "core.autocrlf=false", "diff", "--no-index", "--no-prefix"]
        command += ["--no-renames", "--binary", "--no-ext-diff", "--no-color", "a", "b"]
        environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        result = subprocess.run(command, cwd=temporary, env=environment, capture_output=True, check=False)
    # 1 means that the folders differ.
    check(result.returncode in (0, 1), f"git diff failed: {result.stderr.decode(errors='replace')}")
    return result.stdout


def start(pack: Pack, questpack: str | None, fresh: bool) -> tuple[Session, dict[Path, bytes | None]]:
    """Before the server is installed: finds the edits to keep. Pass both to sync() afterwards."""
    session = Session(pack)
    session.choose_questpack(questpack)
    edits = session.edits()
    if edits:
        saved = session.pull()
        what = "Setting aside" if fresh else "Keeping"
        say(f"{what} {len(edits)} quest files edited in the last session. Saved in {_relative(saved)}.")
    return session, {} if fresh else edits


def pull(pack: Pack) -> None:
    session = Session(pack)
    if not session.baseline.is_dir():
        raise SetupError(f"{pack.slug} has no quest session. Start one with: just prepare {pack.slug} --server")
    out = session.pull()
    if out is None:
        say("No quest edits that the pack does not have already.")
        return
    report = json.loads((out / "pull.json").read_text())
    for kind in ("added", "changed", "deleted"):
        for name in report[kind]:
            say(f"{kind:<8} {name}")
    if report["also_changed_in_pack"]:
        say("Warning: the pack changed these files too since the session started. The patch would undo that:")
        for name in report["also_changed_in_pack"]:
            say(f"  {name}")
    patch = _relative(out / "changes.patch")
    say(f"Saved in {_relative(out)}. After review, from the repository root:")
    say(f"  git apply --check {patch} && git apply {patch}")


def _relative(path: Path | None) -> Path:
    assert path is not None
    return path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
