from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from packtools.instance import remove_broken_version


@pytest.mark.parametrize(("content", "kept"), [(b"whole", True), (b"who", False)])
def test_an_incomplete_game_jar_is_removed_with_the_loaders_on_it(tmp_path: Path, content: bytes, kept: bool) -> None:
    sha1 = hashlib.sha1(b"whole").hexdigest()
    manifests = {
        "1.21.1": {"downloads": {"client": {"sha1": sha1}}},
        "neoforge-21.1.268": {"inheritsFrom": "1.21.1"},
        "neoforge-20.1.1": {"inheritsFrom": "1.20.1"},
    }
    for name, manifest in manifests.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / f"{name}.json").write_text(json.dumps(manifest))
    (tmp_path / "1.21.1" / "1.21.1.jar").write_bytes(content)
    remove_broken_version(tmp_path, "1.21.1")
    assert [(tmp_path / name).exists() for name in manifests] == [kept, kept, True]
