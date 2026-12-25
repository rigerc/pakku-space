from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from conftest import project

from packtools import cli, core, site, site_meta, site_needs, site_pages, site_themes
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
    rendered = site_pages.render_page(page)
    # The name leads to the first platform page.
    assert re.findall(r'<a class="name" href="([^"]+)"[^>]*>([^<]+)</a>', rendered) == [
        ("https://modrinth.com/mod/visible", "visible")
    ]
    assert 'placeholder="Search 1 projects"' in rendered


def test_projects_sort_by_casefolded_name(make_pack: MakePack) -> None:
    pack = make_pack(project("zeta"), project("Alpha"), project("beta"), project("[Let's Do] Vinery"))
    page = site.load_page(pack)
    assert [entry.name for entry in page.projects] == ["Alpha", "beta", "[Let's Do] Vinery", "zeta"]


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
    # An ID means nothing to a reader.
    assert by_name["Unnamed mod"].side == "SERVER"
    assert by_name["Unnamed mod"].links == ()
    rendered = site_pages.render_page(page)
    assert 'data-side="BOTH"' in rendered and "</span>Server</span>" in rendered
    # Both is the usual case: only screen readers hear it.
    assert '<span class="side"><span class="vh">Needed on: Both</span></span>' in rendered
    assert "No page" in rendered
    assert '<span class="name">Unnamed mod</span>' in rendered and "fallback-id" not in rendered


def test_placeholders_from_pakku_are_not_names(make_pack: MakePack) -> None:
    unknown = project("unknown")
    unknown["name"] = {"curseforge": "project-1671150"}
    unknown["slug"] = {"curseforge": "project-1671150"}
    page = site.load_page(make_pack(unknown))
    assert [(entry.name, entry.links) for entry in page.projects] == [("Unnamed mod", ())]
    assert "project-1671150" not in site_pages.render_page(page)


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
    assert set(site.TYPE_ORDER) == set(site.TYPE_LABELS) == set(TYPE_PATHS)
    page = site.load_page(make_pack(project("one", type="DATA_PACK"), project("two", type="DATA_PACK")))
    rendered = site_pages.render_page(page)
    assert '<h2>Data packs <span class="n">2</span></h2>' in rendered


def test_pack_text_may_look_like_a_template_field(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"), overrides=["config"])
    put_file(pack, "config/{{x}}.json")
    write_site(pack, {"tagline": "Hello {{player}}, not {{version}}"})
    rendered = site_pages.render_page(site.load_page(pack))
    assert "Hello {{player}}, not {{version}}" in rendered
    assert ">{{x}}.json</li>" in rendered


def test_unknown_template_field_fails(make_pack: MakePack, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, content in (("page.html", "{{title}} {{mystery}}"), ("site.css", ""), ("site.js", "")):
        (tmp_path / name).write_text(content)
    monkeypatch.setattr(site_pages, "TEMPLATES", tmp_path)
    page = site.load_page(make_pack(project("jei")))
    with pytest.raises(RuntimeError, match="mystery"):
        site_pages.render_page(page)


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
    rendered = site_pages.render_page(page)
    entries = {entry.name: entry for entry in page.projects}
    assert entries["Alpha"].categories == ("optimization", "utility")
    assert entries["Plain"].description == ""
    assert entries["Plain"].categories == ()
    assert "https://cdn.modrinth.com/data/abc/icon.webp" in rendered
    assert "No description available" in rendered
    assert 'data-lines="optimization utility"' in rendered
    assert 'data-lines=""' in rendered
    assert "Game mechanics" in rendered
    assert [line["id"] for line in lines_of(rendered)[""]] == ["optimization", "utility", "game-mechanics"]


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
    rendered = site_pages.render_page(page)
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
        {"listed": "no"},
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
    assert page.tagline is None
    assert page.listed is True
    assert page.links == ()
    assert page.description == ()
    rendered = site_pages.render_page(page)
    assert "Version 1.0, Minecraft 1.21.1, NeoForge 21.1.268" in rendered and ", CurseForge and Modrinth<" in rendered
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
    rendered = site_pages.render_page(page)
    assert '<h2>Config files <span class="n">6</span></h2>' in rendered
    assert '<h3>.pakku/client-overrides <span class="n">1</span></h3>' in rendered
    assert ">a/z.json</li>" in rendered
    assert ">.hidden</li>" not in rendered and ".gitkeep" not in rendered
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
        site_pages.write_page("demo", folder)
    assert not (tmp_path / "out.tmp").exists()


def test_no_config_files_hides_the_tab(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"), overrides=["config", "kubejs"])
    page = site.load_page(pack)
    assert page.config_groups == ()
    rendered = site_pages.render_page(page)
    assert 'data-section="config"' not in rendered
    assert "Config files" not in rendered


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
    rendered = site_pages.render_page(page)
    assert '<strong>Distant Horizons</strong><span class="tag">Client</span>' in rendered
    assert "<code>config/DistantHorizons.toml</code>" in rendered
    assert '<h2>Config files <span class="n">1</span></h2>' in rendered
    assert "No file" in rendered
    assert "Still a highlight." in rendered


def test_without_curated_configs_only_files_are_shown(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"), overrides=["config"])
    put_file(pack, "config/a.toml")
    page = site.load_page(pack)
    rendered = site_pages.render_page(page)
    assert '<ul class="highlights">' not in rendered
    assert ">a.toml</li>" in rendered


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
    rendered = site_pages.render_page(site.load_page(pack))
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
    first = site_pages.render_page(site.load_page(pack))
    second = site_pages.render_page(site.load_page(pack))
    assert first == second

    custom = tmp_path / "nested" / "page.html"
    written = site_pages.write_page("demo", custom)
    assert written == custom
    assert custom.read_text() == first
    assert {path.name for path in custom.parent.iterdir()} == {"page.html", *site_pages.FONT_FILES}
    assert str(custom) in capsys.readouterr().out

    default = site_pages.write_page("demo")
    assert default == pack.dir.parent.parent / "site" / "demo" / "index.html"
    assert default.read_text() == first


def entry(name: str, *categories: str, keys: tuple[str, ...] = (), type: str = "MOD") -> site.ProjectEntry:
    return site.ProjectEntry(name, "", "X", type, "BOTH", categories, None, (), keys)


def page_of(slug: str, *projects: site.ProjectEntry) -> site.Page:
    return site.Page(slug, slug.title(), "1", "1.21.1", "NeoForge", "1", (), None, (), (), (), (), projects, True)


def with_needs(name: str, *, ids: dict[str, str], links: tuple[str, ...] = (), **needs: list[str]) -> dict[str, Any]:
    raw = project(name, id=ids, pakku_links=list(links))
    for file in raw["files"]:
        file["required_dependencies"] = needs.get(file["type"], [])
    return raw


def test_needs_come_from_both_platforms_and_links(make_pack: MakePack) -> None:
    pack = make_pack(
        with_needs("addon", ids={"modrinth": "m1", "curseforge": "1"}, modrinth=["m2", "absent"], curseforge=["3"]),
        with_needs("base", ids={"modrinth": "m2"}, modrinth=["m2"]),
        with_needs("cobble", ids={"curseforge": "3"}, curseforge=["m2", "5"]),
        with_needs("linked", ids={"modrinth": "m4"}, links=("id-base", "id-absent")),
        with_needs("hidden", ids={"curseforge": "5"}),
        projects={"hidden": {"export": False}},
    )
    # A project does not need itself, IDs of one platform do not match the other, and absent projects are left out.
    found = {entry.name: entry.needs for entry in site.load_page(pack).projects}
    assert found == {"addon": (1, 2), "base": (), "cobble": (), "linked": (1,)}


def needing(name: str, *needs: int, library: bool = False, type: str = "MOD") -> site.ProjectEntry:
    categories = ("library",) if library else ()
    return site.ProjectEntry(name, "", "X", type, "BOTH", categories, None, (), (), name.lower(), needs)


def groups(projects: list[site.ProjectEntry]) -> dict[str, str | None]:
    needs = site_needs.map_needs(projects)
    return {
        projects[mod].name: None if need.group is None else projects[need.group].name
        for mod, need in needs.by_position.items()
    }


def test_a_mod_is_listed_under_its_nearest_line() -> None:
    projects = [
        needing("Base"),
        needing("Lib", library=True),
        needing("Addon", 0, 1),
        *(needing(f"Extra {number}", 2) for number in range(3)),
        needing("Plain", 0, 1),
        needing("Only lib", 1),
        needing("Alone"),
        needing("Pack", 0, type="RESOURCE_PACK"),
    ]
    needs = site_needs.map_needs(projects)
    # Extra mods need Base through Addon. The resource pack does not count.
    assert [(projects[line].name, needs.by_position[line].dependents) for line in needs.lines] == [
        ("Lib", 6),
        ("Base", 5),
        ("Addon", 3),
    ]
    assert needs.by_position[3].direct == (2,) and needs.by_position[3].indirect == (0, 1)
    found = groups(projects)
    assert found["Base"] == "Base" and found["Addon"] == "Addon"
    assert found["Extra 0"] == "Addon"
    assert found["Plain"] == "Base", "a real mod comes before a library"
    assert found["Only lib"] == "Lib"
    assert found["Alone"] is None
    assert "Pack" not in found


def test_equally_near_lines_and_circles() -> None:
    projects = [
        needing("Big", 1),
        needing("Ring", 0),
        needing("Small"),
        needing("Both", 0, 2),
        needing("a", 0),
        needing("b", 2),
        needing("c", 2),
    ]
    needs = site_needs.map_needs(projects)
    assert needs.by_position[0].dependents == 3 and needs.by_position[2].dependents == 3
    assert needs.by_position[0].direct == (1,) and needs.by_position[0].indirect == ()
    assert groups(projects)["Both"] == "Big"


def test_real_mods_get_lines_before_libraries() -> None:
    count = site_needs.MAX_NEED_LINES
    libraries = [needing(f"Lib {number:02d}", library=True) for number in range(count)]
    users = [needing(f"User {number}", *range(count)) for number in range(4)]
    base = needing("Zed")
    addons = [needing(f"Addon {number}", count + 4) for number in range(3)]
    projects = [*libraries, *users, base, *addons]
    lines = [projects[line].name for line in site_needs.map_needs(projects).lines]
    assert len(lines) == count
    assert lines[-1] == "Zed" and "Lib 00" in lines and f"Lib {count - 1:02d}" not in lines


def test_dependencies_on_the_page() -> None:
    assert len(site_pages.NEED_COLORS) == site_needs.MAX_NEED_LINES == len(set(site_pages.NEED_COLORS))
    assert set(site_pages.NEED_COLORS) <= set(site_pages.CATEGORY_COLORS)
    projects = [needing("Base <1>"), needing("BASE  1", 0), needing("b", 0), needing("c", 1, 2)]
    rendered = site_pages.render_page(page_of("demo", *projects))
    assert 'data-view="needs"' in rendered
    assert 'data-id="base-1" data-under="base-1"' in rendered
    assert 'data-id="base-1-2" data-needs="base-1" data-under="base-1"' in rendered
    assert 'data-needs="base-1-2 b base-1" data-under="base-1"' in rendered
    assert '<a class="by">Needed by 3 mods</a>' in rendered and "Needed by 1 mod<" in rendered
    assert "Needs <a>Base &lt;1&gt;</a>" in rendered
    assert lines_of(rendered)["needs"] == [{"id": "base-1", "label": "Base <1>", "css": "k-technology"}]

    # Without a mod that enough others need, there is nothing to group by.
    plain = site_pages.render_page(page_of("demo", *projects[:3]))
    assert "needs" not in lines_of(plain)
    assert 'data-view="needs"' not in plain and "data-needs=" not in plain and "Needed by" not in plain


def test_every_category_gets_a_line() -> None:
    slugs = [f"cat-{number:02d}" for number in range(20)]
    line_map = site_pages.category_lines([entry("all", *slugs), entry("one", "cat-05"), entry("none")])
    assert [line.id for line in line_map.lines] == ["cat-05", *(slug for slug in slugs if slug != "cat-05")]
    assert line_map.lines[0].count == 2
    assert line_map.ids(("cat-06", "cat-05", "unknown")) == "cat-05 cat-06"
    assert line_map.ids(()) == ""


def lines_of(rendered: str) -> dict[str, list[dict[str, str]]]:
    """The lines that the page hands to its script."""
    found = re.search(r'<script type="application/json" id="lines">(.*?)</script>', rendered)
    assert found
    data: dict[str, list[dict[str, str]]] = json.loads(found.group(1))
    return data


def themes_of(*projects: site.ProjectEntry) -> dict[str, tuple[int, list[str]]]:
    themes = site_themes.map_themes(projects, site_needs.map_needs(projects))
    return {theme.category: (theme.count, [projects[mod].name for mod in theme.mods]) for theme in themes}


def test_themes_show_the_mods_that_define_them() -> None:
    base = replace(entry("Base", "technology", "utility"), downloads=1)
    projects = [
        base,
        *(replace(entry(f"Addon {number}", "library"), needs=(0,)) for number in range(3)),
        replace(entry("Known", "technology"), downloads=50),
        replace(entry("Better known", "technology"), downloads=60),
        replace(entry("Helper", "technology", "utility"), downloads=900),
        replace(entry("Looks", "technology"), downloads=999, side="CLIENT"),
        replace(entry("Engine", "technology", "optimization"), downloads=999),
        entry("Shader", "technology", type="SHADER"),
    ]
    # A mod that others are built on comes first, utilities last, and the count still includes every mod.
    assert themes_of(*projects) == {"technology": (6, ["Base", "Better known", "Known", "Helper"])}


def test_small_themes_and_plain_categories_are_left_out() -> None:
    projects = [entry(f"m{number}", "utility", "magic") for number in range(2)]
    projects += [replace(entry(f"c{number}", "decoration"), side="CLIENT") for number in range(5)]
    assert themes_of(*projects) == {}
    rendered = site_pages.render_page(page_of("demo", *projects))
    assert 'id="network"' not in rendered and "biggest" not in rendered


def test_one_series_does_not_fill_a_theme() -> None:
    projects = [replace(entry(f"YUNG's {number}", "worldgen"), downloads=100 - number) for number in range(9)]
    projects.append(entry("Other", "worldgen"))
    count, names = themes_of(*projects)["worldgen"]
    assert count == 10 and len(names) == site_themes.MAX_STOPS
    assert names[:4] == ["YUNG's 0", "YUNG's 1", "Other", "YUNG's 2"]


def test_a_stop_shows_every_line_it_is_on() -> None:
    projects = [
        replace(entry("Both - more words", "magic", "storage"), slug="both", downloads=9999),
        *(entry(f"one{number}", "magic") for number in range(9)),
        *(entry(f"two{number}", "storage") for number in range(2)),
    ]
    page = page_of("demo", *projects)
    rendered = site_pages.render_page(page)
    ring = "--ring:conic-gradient(var(--k-magic) 0% 50%,var(--k-storage) 50% 100%)"
    assert rendered.count(ring) == 2 == rendered.count('data-mod="both"')
    assert '<span class="stop-name">Both</span>' in rendered
    assert '<span class="disc">+2</span>' in rendered, "10 mods, 8 of them on the line"
    assert "The biggest themes are magic and storage." in rendered
    assert "9999" not in rendered, "downloads only put the mods in order"
    # On the front page the lines are packs, so the ring shows packs.
    other = page_of("other", *(replace(item, keys=(item.name,)) for item in projects))
    first = page_of("first", *(replace(item, keys=(item.name,)) for item in projects))
    index = site_pages.render_index([first, other])
    assert "conic-gradient(var(--p-0) 0% 50%,var(--p-1) 50% 100%)" in index and "conic-gradient(var(--k-" not in index


def test_line_names_cannot_end_the_script_element() -> None:
    page = replace(page_of("demo", entry("a")), name="</script><b>")
    rendered = site_pages.render_index([page])
    assert lines_of(rendered)[""][0]["label"] == "</script><b>"
    assert "</script><b>" not in rendered


def test_line_colors_are_readable_in_both_themes() -> None:
    def luminance(color: str) -> float:
        channels = [int(color[start : start + 2], 16) / 255 for start in (1, 3, 5)]
        linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    def contrast(one: str, two: str) -> float:
        dark, light = sorted((luminance(one), luminance(two)))
        return (light + 0.05) / (dark + 0.05)

    for light, dark in (*site_pages.CATEGORY_COLORS.values(), *site_pages.PACK_COLORS):
        assert contrast(light, "#ffffff") >= 4.5, light
        assert contrast(dark, "#0a1a4a") >= 4.5, dark
        assert contrast(dark, "#0a0f24") >= 4.5, dark


def test_packs_share_projects_by_identity_and_not_by_name() -> None:
    first = page_of(
        "first",
        entry("Shared", keys=("modrinth a", "curseforge MOD shared")),
        entry("Same name", keys=("modrinth b",)),
    )
    second = page_of(
        "second",
        entry("Renamed", keys=("curseforge MOD shared",)),
        entry("Same name", keys=("modrinth c",)),
        entry("No keys"),
    )
    shared = site_pages.shared_projects([first, second])
    assert [(item.project.name, [page.slug for page in item.packs]) for item in shared] == [
        ("No keys", ["second"]),
        ("Same name", ["first"]),
        ("Same name", ["second"]),
        ("Shared", ["first", "second"]),
    ]
    rendered = site_pages.render_index([first, second])
    assert "1 of 4 are in more than one pack." in rendered
    assert 'data-lines="first second"' in rendered
    assert 'href="second/index.html#q=Same%20name"' in rendered
    assert "curseforge MOD shared" not in rendered and "modrinth a" not in rendered


def test_index_lists_packs_and_links_both_ways(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"))
    folder = pack.dir.parent.parent / "site"
    alone = site_pages.write_page("demo")
    assert 'href="../index.html"' not in alone.read_text()

    hidden = core.PACKS / "hidden"
    hidden.mkdir()
    for name in ("pakku.json", "pakku-lock.json"):
        (hidden / name).write_text((pack.dir / name).read_text())
    (hidden / "site.json").write_text('{"listed": false}')

    index = site_pages.write_index()
    assert index == folder / "index.html"
    first = index.read_text()
    assert 'href="demo/index.html"' in first and "hidden" not in re.findall(r'href="([a-z]+)/index', first)
    assert not (folder / "hidden").exists()
    linked = (folder / "demo" / "index.html").read_text()
    assert 'href="../index.html"' in linked
    assert site_pages.write_page("demo").read_text() == linked
    assert 'href="../index.html"' not in site_pages.write_page("hidden").read_text()
    assert site_pages.write_index().read_text() == first


def test_sites_removes_pages_of_packs_that_are_gone(make_pack: MakePack) -> None:
    make_pack(project("jei"))
    folder = core.PACKS.parent / "site"
    gone = folder / "gone"
    gone.mkdir(parents=True)
    (gone / "index.html").write_text("old")
    (gone / "cabin.woff2").write_text("font")
    kept = folder / "kept"
    kept.mkdir()
    (kept / "index.html").write_text("old")
    (kept / "notes.txt").write_text("mine")

    site_pages.write_sites()

    assert (folder / "index.html").exists() and (folder / "demo" / "index.html").exists()
    assert not gone.exists()
    assert (kept / "notes.txt").exists() and not (kept / "index.html").exists()


def test_sites_removes_nothing_without_packs(make_pack: MakePack) -> None:
    write_site(make_pack(project("jei")), {"listed": False})
    stale = core.PACKS.parent / "site" / "gone"
    stale.mkdir(parents=True)
    (stale / "index.html").write_text("old")
    with pytest.raises(SetupError):
        site_pages.write_sites()
    assert (stale / "index.html").exists()


def test_long_lists_have_letters() -> None:
    names = ["3D", "?", "[Let's Do] Vinery", "lantern", "Éclair", *(f"b{number}" for number in range(40))]
    projects = sorted((entry(name) for name in names), key=lambda item: site.sort_key(item.name))
    page = page_of("demo", *projects)
    for rendered in (site_pages.render_page(page), site_pages.render_index([page])):
        assert re.findall(r'<li class="letter"><h3 tabindex="-1">([^<]+)</h3>', rendered) == ["#", "B", "L", "Other"]
    assert site_pages.render_page(page).count("No mark: needed on both") == 1
    short = site_pages.render_page(page_of("demo", *projects[: site_pages.MIN_LETTERED - 1]))
    assert '<li class="letter">' not in short


def test_config_folders_with_several_files_have_headings(make_pack: MakePack) -> None:
    pack = make_pack(project("jei"), overrides=["config"])
    for name in ("a.toml", "few/1.json", "few/2.json", "many/1.json", "many/2.json", "many/deep/<3>.json"):
        put_file(pack, f"config/{name}")
    rendered = site_pages.render_page(site.load_page(pack))
    assert "<li data-item data-counted>few/1.json</li>" in rendered
    assert re.findall(r'<h4>([^<]+) <span class="n">(\d+)</span>', rendered) == [("many", "3")]
    assert '<span class="vh">many/</span>deep/&lt;3&gt;.json</li>' in rendered
    assert rendered.count("data-counted>") == 6


def test_pack_blocks_say_what_sets_a_pack_apart() -> None:
    projects = [entry("a", "storage", "utility"), entry("b", "storage", "utility"), entry("c", "magic", "utility")]
    page = page_of("demo", *projects, entry("d", "magic", type="SHADER"))
    rendered = site_pages.render_index([page])
    # Categories such as Utility fit every pack, and shaders are not mods.
    assert '<span class="holds">3 mods, 1 shader</span><span>Includes 2 storage and 1 magic mods</span>' in rendered
    # The pack's own words are better than what its mods add up to.
    assert "<span>Fly &amp; build</span>" in site_pages.render_index([replace(page, tagline="Fly & build")])
    assert "Includes" not in site_pages.render_index([page_of("plain", entry("a", "utility"))])


def test_sides_can_be_chosen_with_what_both_need() -> None:
    options = re.findall(
        r'<option value="([A-Z]+)">([^<]+)</option>', site_pages.render_page(page_of("demo", entry("a")))
    )
    assert options == [("CLIENT", "Needed on client"), ("SERVER", "Needed on server"), ("BOTH", "Needed on both")]


def test_every_page_can_be_compact() -> None:
    page = page_of("demo", entry("a"))
    for rendered in (site_pages.render_page(page), site_pages.render_index([page])):
        assert rendered.count('<input id="compact" type="checkbox"') == 1
        # Read before the first paint, and written by the switch.
        assert "localStorage.getItem('pack-pages-rows')" in rendered.split("<style>")[0]
        assert "localStorage.setItem('pack-pages-rows'" in rendered


def test_index_needs_a_listed_pack(make_pack: MakePack) -> None:
    write_site(make_pack(project("jei")), {"listed": False})
    with pytest.raises(SetupError, match="no packs to list"):
        site_pages.write_index()


@pytest.mark.parametrize("command", [["site", "demo"], ["site-index"], ["sites"]])
def test_required_metadata_keeps_the_old_page(make_pack: MakePack, command: list[str]) -> None:
    make_pack(project("jei"))
    page = core.PACKS.parent / "site" / "demo" / "index.html"
    page.parent.mkdir(parents=True)
    page.write_text("old page")
    assert cli.main([*command, "--require-meta"]) == 1
    assert page.read_text() == "old page"
    assert cli.main(command) == 0
    assert page.read_text() != "old page"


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
            "downloads": 12,
        }
    )
    assert parsed == site_meta.ProjectMeta("Title", "Text", None, ("game-mechanics", "utility"), 12)
    for wrong in (-1, "7", True, None):
        assert site_meta.parse_entry({"title": "T", "downloads": wrong}) == site_meta.ProjectMeta("T", "")
    assert site_meta.parse_entry({"description": "no title"}) is None


def test_meta_cache_tolerates_corrupt_content(tmp_path: Path) -> None:
    cache = tmp_path / "site-meta.json"
    cache.write_text("{not json")
    assert site_meta.read_cache(cache) == {}
    cache.write_text(json.dumps({"a": {"title": 1}, "b": "nope"}))
    assert site_meta.read_cache(cache) == {}
