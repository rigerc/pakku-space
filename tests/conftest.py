from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from packtools import build, core, instance

JAR = b"the locked jar"


def project(name: str, **changes: Any) -> dict[str, Any]:
    sha1 = hashlib.sha1(JAR + name.encode()).hexdigest()
    file = {"file_name": f"{name}.jar", "hashes": {"sha1": sha1}}
    return {
        "pakku_id": f"id-{name}",
        "type": "MOD",
        "side": "BOTH",
        "slug": {"curseforge": name, "modrinth": name},
        "name": {"curseforge": name, "modrinth": name},
        "id": {"curseforge": "100", "modrinth": f"mr-{name}"},
        "files": [{**file, "type": "curseforge", "id": "200"}, {**file, "type": "modrinth", "id": "v1"}],
        **changes,
    }


@pytest.fixture
def make_pack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., core.Pack]:
    monkeypatch.setattr(core, "PACKS", tmp_path / "packs")
    monkeypatch.setattr(build, "PACKS", tmp_path / "packs")
    monkeypatch.setattr(core, "RUN", tmp_path / "run")
    monkeypatch.setattr(core, "WORLDS", tmp_path / "worlds")
    monkeypatch.setattr(core, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(instance, "RUN", tmp_path / "run")

    def make(*projects: dict[str, Any], lock: dict[str, Any] | None = None, **config: Any) -> core.Pack:
        directory = tmp_path / "packs" / "demo"
        directory.mkdir(parents=True, exist_ok=True)
        content = {
            "target": "multiplatform",
            "mc_versions": ["1.21.1"],
            "loaders": {"neoforge": "21.1.268"},
            "projects": list(projects),
            **(lock or {}),
        }
        (directory / "pakku-lock.json").write_text(json.dumps(content))
        (directory / "pakku.json").write_text(json.dumps({"name": "demo", "version": "1.0", **config}))
        return core.Pack("demo")

    return make
