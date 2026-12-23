from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import project

from packtools import cli, site, site_meta
from packtools.core import TYPE_PATHS, Pack, SetupError

MakePack = Callable[..., Pack]


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(ids: list[str]) -> dict[str, site_meta.ProjectMeta]:
        raise OSError("network disabled in tests")

    monkeypatch.setattr(site_meta, "fetch_projects", unavailable)


def write_meta(pack: Pack, entries: dict[str, dict[str, Any]]) -> None:
    path = pack.dir / "build" / "site-meta.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries))


def write_site(pack: Pack, content: dict[str, Any]) -> None:
    (pack.dir / "site.json").write_text(json.dumps(content))


def put_file(pack: Pack, relative: str, content: str = "secret-content-marker") -> Path:
    path = pack.dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def test_only_exported_projects_are_shown(make_pack: MakePack) -> None:
    pack = make_pack(project("visible"), project("hidden"), projects={"hidden": {"export": False}})
    page = site.load_page(pack)
    assert [entry.name for entry in page.projects] == ["visible"]
    rendered = site.render_page(page)
    assert ">visible</span>" in rendered
    assert '<span class="name">hidden</span>' not in rendered
    assert 'Showing <strong id="shown">1</strong> of 1 projects' in rendered


def test_projects_sort_by_casefolded_name(make_pack: MakePack) -> None:
    pack = make_pack(project("zeta"), project("Alpha"), project("beta"))
    page = site.load_page(pack)
    assert [entry.name for entry in page.projects] == ["Alpha", "beta", "zeta"]


def test_missing_side_slugs_and_names_fall_back(make_pack: MakePack) -> None:
    lonely = project("lonely")
    lonely.pop("side")
    lonely["name"] = {"curseforge": "Only CF"}
    lonely["slug"] = {"curseforge": "only-cf"}
    nameless = project("nameless", side="server")
    nameless["name"] = {}
    nameless["slug"] = {}
    nameless["id"] = {}
    nameless["pakku_id"] = "fallback-id"
    pack = make_pack(lonely, nameless)
    page = site.load_page(pack)
    by_name = {entry.name: entry for entry in page.projects}
    assert by_name["Only CF"].side == "BOTH"
    assert [link.url for link in by_name["Only CF"].links] == ["https://www.curseforge.com/minecraft/mc-mods/only-cf"]
    assert by_name["fallback-id"].side == "SERVER"
    assert by_name["fallback-id"].links == ()
    rendered = site.render_page(page)
    assert "badge-both" in rendered and ">Both<" in rendered
    assert "No link" in rendered


def test_platform_links_use_canonical_type_paths(make_pack: MakePack) -> None:
    pack = make_pack(
        project("mymod"),
        project("myshader", type="SHADER", side="CLIENT"),
        project("mypack", type="RESOURCE_PACK"),
        project("mydata", type="DATA_PACK"),
    )
    page = site.load_page(pack)
    urls = {entry.name: [link.url for link in entry.links] for entry in page.projects}
    assert urls["mymod"] == [
        "https://modrinth.com/mod/mymod",
        "https://www.curseforge.com/minecraft/mc-mods/mymod",
    ]
    assert urls["myshader"] == [
        "https://modrinth.com/shader/myshader",
        "https://www.curseforge.com/minecraft/shaders/myshader",
    ]
    assert urls["mypack"] == [
        "https://modrinth.com/resourcepack/mypack",
        "https://www.curseforge.com/minecraft/texture-packs/mypack",
    ]
    assert urls["mydata"] == ["https://modrinth.com/datapack/mydata"]


def test_every_pakku_type_has_labels_and_a_place(make_pack: MakePack) -> None:
    assert set(site.TYPE_ORDER) == set(site.TYPE_LABELS) == set(site.TYPE_SUMMARIES) == set(TYPE_PATHS)
    page = site.load_page(make_pack(project("one", type="DATA_PACK"), project("two", type="DATA_PACK")))
    rendered = site.render_page(page)
    assert ">Data packs</h2>" in rendered
    assert "2 data packs" in rendered


def test_pack_text_may_look_like_a_template_field(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"), overrides=["config"])
    put_file(pack, "config/{{x}}.json")
    write_site(pack, {"tagline": "Hello {{player}}, not {{version}}"})
    rendered = site.render_page(site.load_page(pack))
    assert "Hello {{player}}, not {{version}}" in rendered
    assert "<li>{{x}}.json</li>" in rendered


def test_unknown_template_field_fails(make_pack: MakePack, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    template = tmp_path / "page.html"
    template.write_text("{{title}} {{mystery}}")
    monkeypatch.setattr(site, "SITE_TEMPLATE", template)
    page = site.load_page(make_pack(project("jei")))
    with pytest.raises(RuntimeError, match="mystery"):
        site.render_page(page)


def test_metadata_and_categories_render_with_fallbacks(make_pack: MakePack) -> None:
    plain = project("plain")
    plain["id"] = {"curseforge": "99"}
    plain["slug"] = {"curseforge": "plain"}
    plain["name"] = {"curseforge": "Plain"}
    pack = make_pack(
        project("alpha"),
        project("beta"),
        project("curseforge-only"),
        plain,
    )
    write_meta(
        pack,
        {
            "mr-alpha": {
                "title": "Alpha",
                "description": "First project",
                "icon_url": "https://cdn.modrinth.com/data/abc/icon.webp",
                "categories": ["utility", "optimization"],
            },
            "mr-beta": {
                "title": "Beta",
                "description": "Second project",
                "icon_url": None,
                "categories": ["utility"],
            },
            "mr-curseforge-only": {
                "title": "Too Many Metadata",
                "description": "Has metadata anyway",
                "icon_url": None,
                "categories": ["optimization", "game-mechanics"],
            },
        },
    )
    page = site.load_page(pack)
    rendered = site.render_page(page)
    entries = {entry.name: entry for entry in page.projects}
    assert entries["Alpha"].categories == ("optimization", "utility")
    assert entries["Plain"].description == ""
    assert entries["Plain"].categories == ()
    assert "https://cdn.modrinth.com/data/abc/icon.webp" in rendered
    assert "No description available" in rendered
    assert 'data-cats="optimization utility"' in rendered
    assert 'data-cats=""' in rendered
    assert "Game Mechanics" in rendered
    assert 'data-cat="game-mechanics"' in rendered
    order = re.findall(r'data-cat="([^"]*)" data-label="([^"]+)"', rendered)
    assert order == [
        ("", "All categories"),
        ("optimization", "Optimization"),
        ("utility", "Utility"),
        ("game-mechanics", "Game Mechanics"),
    ]


def test_escaping_in_copy_metadata_and_config(make_pack: MakePack) -> None:
    raw = project("evil")
    raw["name"] = {"modrinth": '<b>"Evil"</b>'}
    raw["slug"] = {"modrinth": "evil"}
    pack = make_pack(raw, overrides=["config"])
    write_meta(
        pack,
        {
            "mr-evil": {
                "title": '<b>"Evil"</b> & Co',
                "description": '</p><script>alert("x")</script>',
                "icon_url": "https://cdn.modrinth.com/data/abc/icon.webp",
                "categories": ["<bad>"],
            }
        },
    )
    put_file(pack, "config/x&y.toml", "TOP-SECRET-VALUE")
    write_site(
        pack,
        {
            "tagline": "A <tag> & line",
            "description": "First <script> paragraph.\n\nSecond & paragraph.",
            "links": [{"label": "Download <now>", "url": "https://example.com/page?a=1&b=2"}],
            "configs": [
                {
                    "name": "Rule <b>",
                    "description": "A & B <script>",
                    "tags": ["<tag>", "Game&Play"],
                    "file": "config/x&y.toml",
                }
            ],
        },
    )
    page = site.load_page(pack)
    rendered = site.render_page(page)
    assert '<script>alert("x")</script>' not in rendered
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in rendered
    assert "&lt;b&gt;&quot;Evil&quot;&lt;/b&gt; &amp; Co" in rendered
    assert "A &lt;tag&gt; &amp; line" in rendered
    assert "First &lt;script&gt; paragraph." in rendered
    assert "Second &amp; paragraph." in rendered
    assert "Download &lt;now&gt;" in rendered
    assert "https://example.com/page?a=1&amp;b=2" in rendered
    assert "Rule &lt;b&gt;" in rendered
    assert "Game&amp;Play" in rendered
    assert "config/x&amp;y.toml" in rendered
    assert "TOP-SECRET-VALUE" not in rendered


def test_site_json_rejects_unknown_keys_and_bad_types(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"))
    for content in (
        {"accent": "#000"},
        {"tagline": 12},
        {"description": []},
        {"links": {}},
        {"links": [{"label": "x", "url": "https://example.com", "extra": 1}]},
        {"links": [{"label": "x"}]},
        {"configs": {}},
        {"configs": [{"name": "x"}]},
        {"configs": [{"name": "x", "description": "y", "tags": "z"}]},
        {"configs": [{"name": "x", "description": "y", "tags": [""]}]},
        {"configs": [{"name": "x", "description": "y", "tags": [str(i) for i in range(9)]}]},
        {"configs": [{"name": "x", "description": "y", "extra": 1}]},
    ):
        write_site(pack, content)
        with pytest.raises(SetupError):
            site.load_page(pack)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "javascript:alert(1)",
        "data:text/html,hi",
        "https://",
        "https://exa mple.com",
        "ftp://x",
        "https://[x",
    ],
)
def test_site_json_requires_https_links(make_pack: MakePack, url: str) -> None:
    pack = make_pack(project("jei"))
    write_site(pack, {"links": [{"label": "Bad", "url": url}]})
    with pytest.raises(SetupError, match="https"):
        site.load_page(pack)


def test_site_json_limits_copy_lengths(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"))
    write_site(pack, {"tagline": "x" * 161})
    with pytest.raises(SetupError, match="longer"):
        site.load_page(pack)


def test_missing_site_json_falls_back(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"))
    page = site.load_page(pack)
    assert page.tagline == "A modpack for Minecraft 1.21.1 on NeoForge."
    assert page.links == ()
    assert page.description == ()
    rendered = site.render_page(page)
    assert "A modpack for Minecraft 1.21.1 on NeoForge." in rendered
    assert 'class="actions"' not in rendered
    assert 'class="about"' not in rendered


def test_config_inventory_and_hidden_files(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"), overrides=["config", "defaultconfigs", "kubejs"])
    put_file(pack, "config/b.toml")
    put_file(pack, "config/a/z.json")
    put_file(pack, "config/.gitkeep", "")
    put_file(pack, "config/.hidden")
    (pack.dir / "config" / "empty").mkdir(parents=True, exist_ok=True)
    put_file(pack, "kubejs/script.js")
    put_file(pack, ".pakku/overrides/options.txt")
    put_file(pack, ".pakku/client-overrides/client.txt")
    put_file(pack, ".pakku/server-overrides/server.properties")
    put_file(pack, "README.md", "README marker")

    page = site.load_page(pack)
    assert page.config_groups == (
        site.ConfigGroup("config", ("a/z.json", "b.toml")),
        site.ConfigGroup("kubejs", ("script.js",)),
        site.ConfigGroup(".pakku/overrides", ("options.txt",)),
        site.ConfigGroup(".pakku/client-overrides", ("client.txt",)),
        site.ConfigGroup(".pakku/server-overrides", ("server.properties",)),
    )
    assert [(group.name, len(group.files)) for group in page.config_groups] == [
        ("config", 2),
        ("kubejs", 1),
        (".pakku/overrides", 1),
        (".pakku/client-overrides", 1),
        (".pakku/server-overrides", 1),
    ]
    assert page.total_config_files == 6
    rendered = site.render_page(page)
    assert (
        "6<small>2 config · 1 kubejs · 1 .pakku/overrides · "
        "1 .pakku/client-overrides · 1 .pakku/server-overrides</small>"
    ) in rendered
    assert "6 files" in rendered
    assert "Browse 6 included config files" in rendered
    assert "<li>a/z.json</li>" in rendered
    assert "<li>.hidden</li>" not in rendered and ".gitkeep" not in rendered
    assert "config/.hidden" not in rendered
    assert "secret-content-marker" not in rendered
    assert "README marker" not in rendered


def test_bundled_projects_are_not_config_files(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"), overrides=["config"], paths={"shader_packs": "custom/shaders"})
    put_file(pack, "config/mods/kept.toml")
    put_file(pack, ".pakku/overrides/options.txt")
    put_file(pack, ".pakku/overrides/mods/bundled.jar")
    put_file(pack, ".pakku/overrides/custom/shaders/bundled.zip")
    put_file(pack, ".pakku/overrides/custom/kept.txt")
    put_file(pack, ".pakku/client-overrides/resourcepacks/pack/pack.mcmeta")
    assert site.load_page(pack).config_groups == (
        site.ConfigGroup("config", ("mods/kept.toml",)),
        site.ConfigGroup(".pakku/overrides", ("custom/kept.txt", "options.txt")),
    )


def test_output_must_not_be_a_folder(make_pack: MakePack, tmp_path: Path) -> None:
    make_pack(project("jei"))
    folder = tmp_path / "out"
    folder.mkdir()
    with pytest.raises(SetupError, match="is a folder"):
        site.write_page("demo", folder)
    assert not (tmp_path / "out.tmp").exists()


def test_no_config_files_hides_panel_and_fact(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"), overrides=["config", "kubejs"])
    page = site.load_page(pack)
    assert page.config_groups == ()
    rendered = site.render_page(page)
    assert 'id="configPanel"' not in rendered
    assert "<dt>Configs</dt>" not in rendered
    assert "Browse" not in rendered


def test_curated_config_highlights_render(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"), overrides=["config"])
    put_file(pack, "config/DistantHorizons.toml")
    write_site(
        pack,
        {
            "configs": [
                {
                    "name": "Distant Horizons",
                    "description": "LOD tuned for exploration.",
                    "tags": ["Client", "Performance"],
                    "file": "config/DistantHorizons.toml",
                },
                {"name": "No file", "description": "Still a highlight."},
            ]
        },
    )
    page = site.load_page(pack)
    rendered = site.render_page(page)
    assert "2 highlights · 1 files" in rendered
    assert '<span class="config-name">Distant Horizons</span>' in rendered
    assert '<span class="config-tag">Client</span>' in rendered
    assert '<code class="config-file">config/DistantHorizons.toml</code>' in rendered
    assert "No file" in rendered
    assert "Still a highlight." in rendered


def test_without_curated_configs_panel_shows_browser_only(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"), overrides=["config"])
    put_file(pack, "config/a.toml")
    page = site.load_page(pack)
    rendered = site.render_page(page)
    assert '<span class="config-meta">1 files</span>' in rendered
    assert '<ul class="configs">' not in rendered
    assert "Browse 1 included config files" in rendered


@pytest.mark.parametrize(
    ("relative", "message"),
    [
        ("config/missing.toml", "config inventory"),
        ("../outside.toml", "unsafe"),
        ("/etc/passwd", "unsafe"),
        ("config\\a.toml", "unsafe"),
    ],
)
def test_curated_config_file_must_exist_inside_overrides(make_pack: MakePack, relative: str, message: str) -> None:
    pack = make_pack(project("jei"), overrides=["config"])
    put_file(pack, "config/a.toml")
    write_site(pack, {"configs": [{"name": "Bad", "description": "Bad file", "file": relative}]})
    with pytest.raises(SetupError, match=message):
        site.load_page(pack)


def test_page_hides_internal_data(make_pack: MakePack) -> None:
    raw = project("jei")
    raw["pakku_id"] = "pakku-secret-123"
    raw["id"] = {"curseforge": "987654", "modrinth": "mr-jei"}
    raw["files"][0]["file_name"] = "secret-jar-name.jar"
    raw["files"][0]["hashes"]["sha1"] = "deadbeef-secret-hash"
    hidden = project("hidden-project")
    hidden["pakku_id"] = "hidden-pakku-id"
    pack = make_pack(raw, hidden, projects={"hidden-project": {"export": False}})
    write_meta(
        pack,
        {
            "mr-jei": {
                "title": "JEI",
                "description": "Recipe viewer",
                "icon_url": "https://cdn.modrinth.com/data/abc/icon.webp",
                "categories": ["utility"],
            }
        },
    )
    rendered = site.render_page(site.load_page(pack))
    for secret in (
        "pakku-secret-123",
        "987654",
        "mr-jei",
        "deadbeef-secret-hash",
        "secret-jar-name.jar",
        "hidden-project",
        "hidden-pakku-id",
        "export",
    ):
        assert secret not in rendered


def test_repeated_renders_are_byte_identical_and_write_atomically(
    make_pack: MakePack, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pack = make_pack(project("jei"), overrides=["config"])
    put_file(pack, "config/a.toml")
    write_meta(
        pack,
        {"mr-jei": {"title": "JEI", "description": "Recipe viewer", "icon_url": None, "categories": ["utility"]}},
    )
    write_site(
        pack,
        {
            "tagline": "A test pack.",
            "links": [{"label": "Download", "url": "https://example.com/download"}],
        },
    )
    first = site.render_page(site.load_page(pack))
    second = site.render_page(site.load_page(pack))
    assert first == second

    custom = tmp_path / "nested" / "page.html"
    written = site.write_page("demo", custom)
    assert written == custom
    assert custom.read_text() == first
    assert list(custom.parent.iterdir()) == [custom]
    assert str(custom) in capsys.readouterr().out

    default = site.write_page("demo")
    assert default == pack.dir.parent.parent / "site" / "demo" / "index.html"
    assert default.read_text() == first


def test_cli_site_options() -> None:
    options = cli._parser().parse_args(["site", "demo", "--output", "out/index.html", "--refresh-meta"])
    assert options.command == "site"
    assert options.slug == "demo"
    assert options.output == Path("out/index.html")
    assert options.refresh_meta is True


def test_meta_cache_reuse_and_missing_ids(tmp_path: Path) -> None:
    cache = tmp_path / "site-meta.json"
    cached = site_meta.ProjectMeta("Cached", "From cache", "https://cdn.example/icon.webp", ("utility",))
    site_meta.write_cache(cache, {"a": cached})
    calls: list[list[str]] = []

    def fetcher(ids: list[str]) -> dict[str, site_meta.ProjectMeta]:
        calls.append(ids)
        return {"b": site_meta.ProjectMeta("Fresh", "From network", None, ("optimization",))}

    result = site_meta.resolve_meta(cache, ["a"], fetcher=fetcher)
    assert calls == []
    assert result == {"a": cached}

    result = site_meta.resolve_meta(cache, ["a", "b"], fetcher=fetcher)
    assert calls == [["b"]]
    assert result["a"] == cached
    assert result["b"].title == "Fresh"
    assert site_meta.read_cache(cache) == result


def test_meta_cache_refresh_replaces_entries(tmp_path: Path) -> None:
    cache = tmp_path / "site-meta.json"
    old = site_meta.ProjectMeta("Old", "Old text", None, ("utility",))
    site_meta.write_cache(cache, {"a": old})
    calls: list[list[str]] = []

    def fetcher(ids: list[str]) -> dict[str, site_meta.ProjectMeta]:
        calls.append(ids)
        return {"a": site_meta.ProjectMeta("New", "New text", None, ("library",))}

    result = site_meta.resolve_meta(cache, ["a"], refresh=True, fetcher=fetcher)
    assert calls == [["a"]]
    assert result["a"].title == "New"
    assert site_meta.read_cache(cache)["a"].title == "New"


def test_meta_cache_failure_falls_back(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cache = tmp_path / "site-meta.json"
    cached = site_meta.ProjectMeta("Cached", "From cache", None, ())
    site_meta.write_cache(cache, {"a": cached})

    def failing(ids: list[str]) -> dict[str, site_meta.ProjectMeta]:
        raise OSError("offline")

    assert site_meta.resolve_meta(cache, ["a", "b"], fetcher=failing) == {"a": cached}
    assert "using cached Modrinth metadata" in capsys.readouterr().out
    assert set(site_meta.read_cache(cache)) == {"a"}

    empty_cache = tmp_path / "empty-meta.json"
    assert site_meta.resolve_meta(empty_cache, ["a"], fetcher=failing) == {}
    assert "without Modrinth metadata" in capsys.readouterr().out
    assert not empty_cache.exists()


def test_meta_cache_prunes_removed_projects(tmp_path: Path) -> None:
    cache = tmp_path / "site-meta.json"
    site_meta.write_cache(
        cache,
        {"a": site_meta.ProjectMeta("A", "", None, ()), "b": site_meta.ProjectMeta("B", "", None, ())},
    )
    assert site_meta.resolve_meta(cache, ["a"]) == {"a": site_meta.ProjectMeta("A", "", None, ())}
    assert set(site_meta.read_cache(cache)) == {"a"}


def test_meta_entry_normalizes_categories_and_icons() -> None:
    parsed = site_meta.parse_entry(
        {
            "title": "  Title  ",
            "description": "  Text  ",
            "icon_url": "http://cdn.example/icon.png",
            "categories": ["Utility", "utility", "Game-Mechanics", ""],
        }
    )
    assert parsed == site_meta.ProjectMeta("Title", "Text", None, ("game-mechanics", "utility"))
    assert site_meta.parse_entry({"description": "no title"}) is None


def test_meta_cache_tolerates_corrupt_content(tmp_path: Path) -> None:
    cache = tmp_path / "site-meta.json"
    cache.write_text("{not json")
    assert site_meta.read_cache(cache) == {}
    cache.write_text(json.dumps({"a": {"title": 1}, "b": "nope"}))
    assert site_meta.read_cache(cache) == {}
