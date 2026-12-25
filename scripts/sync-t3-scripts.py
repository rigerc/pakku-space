#!/usr/bin/env python3
"""Add just, Taskfile and Makefile commands to t3.json as T3 Code scripts.

Entries written by this script are named "just: <recipe>", "task: <task>" or
"make: <target>". On every run those entries are rebuilt from the task runners'
own listings; every other entry in t3.json is left untouched.

Usage:
    python3 scripts/sync-t3-scripts.py            # update t3.json
    python3 scripts/sync-t3-scripts.py --check    # exit 1 if t3.json is stale
    python3 scripts/sync-t3-scripts.py --dry-run  # print the result, write nothing
"""

from __future__ import annotations

import argparse
import json
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

SCHEMA_URL = "https://t3.codes/schema/t3.json"
PREFIXES = ("just", "task", "make")

JUSTFILES = ("justfile", ".justfile", "Justfile")
TASKFILES = (
    "Taskfile.yml",
    "Taskfile.yaml",
    "taskfile.yml",
    "taskfile.yaml",
    "Taskfile.dist.yml",
    "Taskfile.dist.yaml",
)
MAKEFILES = ("GNUmakefile", "makefile", "Makefile")

# First matching keyword wins; anything else gets T3's default "play" icon.
ICON_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("test", ("test", "check", "verify", "e2e", "bench")),
    ("lint", ("lint", "fmt", "format", "vet", "typecheck", "tidy")),
    ("build", ("build", "compile", "dist", "package", "bundle", "release")),
    ("debug", ("debug",)),
    (
        "configure",
        ("setup", "install", "config", "init", "sync", "update", "bootstrap"),
    ),
)

Script = dict[str, Any]


def run(cmd: list[str], cwd: Path, ok: tuple[int, ...] = (0,)) -> str | None:
    """Run a command and return stdout, or None when it is missing or fails."""
    if shutil.which(cmd[0]) is None:
        print(f"warning: `{cmd[0]}` not found, skipping", file=sys.stderr)
        return None
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
    if proc.returncode not in ok:
        detail = proc.stderr.strip().splitlines()[-1:] or ["unknown error"]
        print(f"warning: `{' '.join(cmd)}` failed: {detail[0]}", file=sys.stderr)
        return None
    return proc.stdout


def find_file(root: Path, candidates: tuple[str, ...]) -> str | None:
    return next((name for name in candidates if (root / name).is_file()), None)


def icon_for(name: str) -> str:
    lowered = name.lower()
    for icon, keywords in ICON_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return icon
    return "play"


def make_script(runner: str, name: str) -> Script:
    return {
        "name": f"{runner}: {name}",
        "icon": icon_for(name),
        "command": f"{runner} {shlex.quote(name)}",
    }


def just_recipes(root: Path) -> list[str]:
    """Public just recipes that can run without arguments."""
    justfile = find_file(root, JUSTFILES)
    if justfile is None:
        return []
    out = run(["just", "--justfile", justfile, "--dump", "--dump-format", "json"], root)
    if out is None:
        return []
    names: list[str] = []
    for recipe in json.loads(out).get("recipes", {}).values():
        if recipe.get("private"):
            continue
        # A parameter with no default (and not a `*star` variadic) cannot run bare.
        needs_args = any(p.get("default") is None and p.get("kind") != "star" for p in recipe.get("parameters", []))
        if not needs_args:
            names.append(recipe["name"])
    return names


def task_tasks(root: Path) -> list[str]:
    """Tasks that `task --list-all` reports (internal tasks are already excluded)."""
    if find_file(root, TASKFILES) is None:
        return []
    out = run(["task", "--list-all", "--json"], root)
    if out is None:
        return []
    return [t["name"] for t in json.loads(out).get("tasks", [])]


def make_targets(root: Path) -> list[str]:
    """Explicit Makefile targets, read from GNU make's rule database (nothing is built)."""
    makefile = find_file(root, MAKEFILES)
    if makefile is None:
        return []
    # `make -q` exits 1 when the default goal is out of date; only 2 means an error.
    out = run(["make", "-f", makefile, "-pRrq"], root, ok=(0, 1))
    if out is None:
        return []
    names: list[str] = []
    in_files = False
    not_a_target = False
    for line in out.splitlines():
        if line.startswith("# Files"):
            in_files = True
            continue
        if not in_files:
            continue
        if line.startswith("# Not a target"):
            not_a_target = True
            continue
        if line.startswith(("#", "\t")) or not line.strip():
            continue
        target, sep, _ = line.partition(":")
        skip = not_a_target
        not_a_target = False
        if not sep or skip or target in names or target == makefile:
            continue
        if target.startswith(".") or any(c in target for c in " %$/=\\"):
            continue
        names.append(target)
    return names


def managed(script: Script) -> bool:
    name = script.get("name", "")
    return isinstance(name, str) and name.startswith(tuple(f"{p}: " for p in PREFIXES))


def build(config: dict[str, Any], generated: list[Script]) -> dict[str, Any]:
    config = dict(config)
    config.setdefault("$schema", SCHEMA_URL)
    kept = [s for s in config.get("scripts", []) if not managed(s)]
    # Skip commands a hand-written entry already runs, so the menu has no duplicates.
    taken = {s.get("command") for s in kept}
    config["scripts"] = kept + [s for s in generated if s["command"] not in taken]
    return config


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="exit 1 if t3.json is out of date")
    mode.add_argument("--dry-run", action="store_true", help="print the result, write nothing")
    args = parser.parse_args()

    root: Path = args.root.resolve()
    path = root / "t3.json"
    original = path.read_text(encoding="utf-8") if path.exists() else ""
    config: dict[str, Any] = json.loads(original) if original.strip() else {}

    sources: tuple[tuple[str, Callable[[Path], list[str]]], ...] = (
        ("just", just_recipes),
        ("task", task_tasks),
        ("make", make_targets),
    )
    generated = [make_script(runner, n) for runner, find in sources for n in find(root)]
    result = build(config, generated)
    count = sum(managed(s) for s in result["scripts"])
    updated = json.dumps(result, indent=2, ensure_ascii=False) + "\n"

    if args.dry_run:
        sys.stdout.write(updated)
        return 0
    if updated == original:
        print(f"t3.json up to date ({count} generated scripts)")
        return 0
    if args.check:
        print("t3.json is out of date; run scripts/sync-t3-scripts.py", file=sys.stderr)
        return 1
    path.write_text(updated, encoding="utf-8")
    print(f"t3.json updated ({count} generated scripts)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
