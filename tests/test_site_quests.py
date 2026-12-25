from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import project

from packtools import cli, core, site, site_names, site_pages, site_quests
from packtools.core import Pack, SetupError
from packtools.site_names import Names
from packtools.site_quests import Link

MakePack = Callable[..., Pack]
MAIN = "books/main/chapters"
SECRET = "secret-marker"


@pytest.fixture
def pack(make_pack: MakePack, monkeypatch: pytest.MonkeyPatch) -> Pack:
    monkeypatch.setattr(site.site_meta, "resolve_meta", lambda *_, **__: {})
    return make_pack(project("embersquesting-1"), project("jei"), overrides=["config"])


def put(pack: Pack, files: dict[str, Any]) -> None:
    for name, content in files.items():
        path = pack.dir / "config" / "embersquesting" / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content))


def put_quests(pack: Pack, chapter: dict[str, Any] | None = None, **quests: dict[str, Any]) -> None:
    put(pack, {f"{MAIN}/start/chapter": {"title": "Start", **(chapter or {})}})
    put(pack, {f"{MAIN}/start/{name}": {"title": name.capitalize(), **data} for name, data in quests.items()})


def quest(pack: Pack, **data: Any) -> site_quests.Quest:
    put_quests(pack, one=data)
    return site_quests.load_chapters(pack)[0].quests[0]


def order(pack: Pack) -> list[str]:
    return [quest.title for chapter in site_quests.load_chapters(pack) for quest in chapter.quests]


def test_quests_need_the_mod_and_the_exported_folder(make_pack: MakePack) -> None:
    for projects, overrides in (([project("jei")], ["config"]), ([project("embersquesting-1")], ["kubejs"])):
        pack = make_pack(*projects, overrides=overrides)
        put_quests(pack, one={})
        assert site_quests.load_chapters(pack) == ()
    pack = make_pack(
        project("embersquesting-1"), overrides=["config"], projects={"embersquesting-1": {"export": False}}
    )
    assert site_quests.load_chapters(pack) == ()


def test_quests_come_after_what_they_need(pack: Pack) -> None:
    put_quests(
        pack,
        last={"x": 0, "deps": {"all": ["start/middle"]}},
        middle={"x": 5, "deps": {"any": ["first"]}},
        first={"x": 9},
        beside={"x": 9, "y": -1},
    )
    assert order(pack) == ["Beside", "First", "Middle", "Last"]


def test_quests_in_a_circle_are_all_shown(pack: Pack) -> None:
    put_quests(
        pack,
        a={"x": 2, "deps": {"all": ["b"]}},
        b={"x": 1, "deps": {"all": ["a"]}},
        itself={"x": 3, "deps": {"all": ["itself"]}},
    )
    assert order(pack) == ["Itself", "B", "A"]


def test_books_and_chapters_in_order_and_the_older_folder_wins(pack: Pack) -> None:
    put(
        pack,
        {
            "books/extra/book": {"order": -5},
            "books/extra/chapters/bonus/chapter": {"title": "Bonus"},
            "books/extra/chapters/bonus/one": {"title": "Bonus quest"},
            f"{MAIN}/late/chapter": {"title": "Late", "order": 2},
            f"{MAIN}/late/one": {"title": "Late quest"},
            f"{MAIN}/early/chapter": {"title": "Early", "order": 1},
            f"{MAIN}/early/one": {"title": "New copy"},
            "chapters/early/one": {"title": "Old copy"},
            f"{MAIN}/empty/chapter": {"title": "Empty"},
        },
    )
    assert order(pack) == ["Old copy", "Late quest", "Bonus quest"]


def test_links_between_quests(pack: Pack) -> None:
    deps = {
        "all": ["a", "start/b"],
        "any": ["a", "chapter:start"],
        "min": {"count": 2, "of": ["a", "b", "c"]},
        "exclusive": ["c"],
    }
    put_quests(pack, a={}, b={}, c={}, last={"title": "<b>Last</b>", "x": 1, "deps": deps})
    chapter = site_quests.load_chapters(pack)[0]
    assert chapter.quests[-1].links == (
        Link("all", ("start/a", "start/b")),
        Link("any", ("start/a", "start")),
        Link("min", ("start/a", "start/b", "start/c"), 2),
        Link("exclusive", ("start/c",)),
    )
    rendered = site_pages.render_page(site.load_page(pack))
    a, b, c = (f'<a href="#quest/start/{name}" target="_self">{name.upper()}</a>' for name in "abc")
    assert f"<dt>After</dt><dd>{a} and {b}</dd>" in rendered
    assert f'<dd>{a} or <a href="#quest/start" target="_self">all of Start</a></dd>' in rendered
    assert f"<dd>2 of {a}, {b}, {c}</dd>" in rendered
    assert f"<dt>Rules out</dt><dd>{c}</dd>" in rendered
    assert 'id="quest/start/a"' in rendered and 'id="quest/start"' in rendered


@pytest.mark.parametrize(
    "data",
    [
        {"visibility": "always_hidden"},
        {"visibility": "hidden"},
        {"visibility": "unknown"},
        {"invisible_until_complete": True},
        {"invisible_until_tasks": 2},
        {"invisible_until_quests": ["start/plain"]},
        {"show_flag": "night"},
        {"hide_text_until_complete": True},
    ],
)
def test_hidden_quests_leave_no_trace(pack: Pack, capsys: pytest.CaptureFixture[str], data: dict[str, Any]) -> None:
    hidden = {"title": SECRET, "description": [SECRET], **data}
    put_quests(
        pack,
        plain={"visibility": "full", "invisible_until_tasks": 0},
        after={"deps": {"all": [SECRET, "plain"], "any": ["plain", SECRET]}},
        **{SECRET: hidden},
    )
    page = site.load_page(pack)
    assert page.chapters[0].quests[1].links == (Link("all", ("start/plain",)),)
    assert SECRET not in site_pages.render_page(page)
    assert "left out 1 hidden quest." in capsys.readouterr().out


def test_defaults_groups_and_chapters_can_hide_quests(pack: Pack) -> None:
    put_quests(pack, {"defaults": {"visibility": "hidden"}}, one={}, shown={"visibility": "full"})
    assert order(pack) == ["Shown"]
    put_quests(pack, {"visibility": "always_hidden"}, one={})
    assert order(pack) == []
    put(pack, {"books/main/book": {"groups": {"g": {"hidden": True}}}})
    put_quests(pack, {"group": "g"}, one={})
    assert order(pack) == []
    put(pack, {"books/main/book": {"defaults": {"invisible_until_deps_visible": True}}})
    put_quests(pack, one={}, shown={"visibility": "full", "invisible_until_deps_visible": False})
    assert order(pack) == ["Shown"]


def test_task_wording(pack: Pack) -> None:
    tasks = [
        {"type": "item", "item": "create:belt_connector", "count": 2},
        {"type": "item", "tag": "c:ingots/iron", "mode": "consume"},
        {"type": "craft", "items": ["torch", "minecraft:oak_log[axis=x]"]},
        {"type": "kill", "entity": "minecraft:zombie", "count": 5},
        {"type": "break_block", "block": "#minecraft:logs"},
        {"type": "advancement", "advancement": "create:burner"},
        {"type": "location", "biome": "minecraft:plains"},
        {"type": "xp", "levels": 1},
        {"type": "checkmark", "optional": True},
        {"type": "item", "item": "minecraft:coal", "title": "&6Stoke <b>the fire</b>"},
        {"type": "answer", "answers": [SECRET], "prompt": SECRET},
    ]
    assert quest(pack, tasks=tasks).tasks == (
        "Gather 2 × Belt connector",
        "Hand in 1 × any iron ingots",
        "Craft 1 × Torch or Oak log",
        "Kill 5 × zombie",
        "Break 1 × any logs",
        "Burner",
        "Visit plains",
        "Reach 1 level",
        "Tick it off in the quest book (optional)",
        "Stoke the fire",
        "Answer",
    )


def test_reward_wording(pack: Pack, capsys: pytest.CaptureFixture[str]) -> None:
    bread, coal = {"type": "item", "item": "minecraft:bread", "count": 4}, {"type": "item", "item": "minecraft:coal"}
    put(
        pack,
        {
            "books/main/reward_tables/open": {"options": [bread, coal]},
            "books/main/reward_tables/closed": {"options": [{"type": "xp", "title": SECRET}], "hide_contents": True},
        },
    )
    rewards = [
        {"type": "xp", "points": 10, "levels": 2},
        {"type": "choice", "options": [bread, coal]},
        {"type": "random", "options": [bread, coal], "rolls": 2, "empty": 1},
        {"type": "table", "table": "open"},
        {"type": "table", "table": "open", "mode": "all"},
        {"type": "table", "table": "closed"},
        {"type": "command", "command": f"/say {SECRET}"},
        {**coal, "components": SECRET},
    ]
    assert quest(pack, rewards=rewards).rewards == (
        "2 levels and 10 XP",
        "your choice of 4 × Bread or 1 × Coal",
        "2 at random from 4 × Bread or 1 × Coal or nothing",
        "one at random from 4 × Bread or 1 × Coal",
        "4 × Bread, 1 × Coal",
        "Random reward",
        "Command",
        "1 × Coal",
    )
    assert "in general words only: command reward." in capsys.readouterr().out


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("&6Gold &#FF6F01and&r §lbold", "Gold and bold"),
        ("<wave a=1>Hi</wave> there, 1 < 2 & 3 > 2", "Hi there, 1 < 2 & 3 > 2"),
        ("**Bold**, *italic*, ~~gone~~, `code`, snake_case_name and [a quest](start/one)", None),
        ("## Heading", "Heading"),
        ("- item", "• item"),
        ("---", ""),
        (r"\*literal\* \<b>", "*literal* <b>"),
        ('{"text": "Hello ", "extra": [{"text": "you"}]}', "Hello you"),
        ("[Notes] about {this}", "[Notes] about {this}"),
        ("Use <item value=minecraft:oak_log count=2/> and <key value=key.jump>", "Use oak log and jump"),
    ],
)
def test_markup_becomes_plain_text(text: str, expected: str | None) -> None:
    wanted = "Bold, italic, gone, code, snake_case_name and a quest" if expected is None else expected
    assert site_quests.clean(text, Names({})) == wanted


def test_descriptions_use_macros_and_skip_pictures(pack: Pack) -> None:
    put(pack, {"books/main/book": {"macros": {"@wood": "<b>oak</b>"}}})
    lines = ["Get @wood.", {"type": "image", "texture": SECRET}, {"type": "label", "text": "Good luck"}, ""]
    assert quest(pack, description=lines).description == ("Get oak.", "Good luck")


def test_broken_files_are_named(pack: Pack) -> None:
    put(pack, {f"{MAIN}/start/one": "{oops"})
    with pytest.raises(SetupError, match=r"chapters/start/one\.json"):
        site_quests.load_chapters(pack)
    put(pack, {f"{MAIN}/start/one": {"title": "One"}})
    with pytest.raises(SetupError, match=r"start has no chapter\.json"):
        site_quests.load_chapters(pack)


def test_page_shows_escaped_quests_and_hides_their_files(pack: Pack) -> None:
    put_quests(
        pack,
        {"title": "A & B"},
        one={"title": "1 < 2", "description": ["5 > 4"], "optional": True, "rewards": [{"type": "xp", "points": 5}]},
    )
    (pack.dir / "config" / "other.toml").write_text("")
    page = site.load_page(pack)
    assert page.config_groups == (site.ConfigGroup("config", ("other.toml",)),)
    rendered = site_pages.render_page(page)
    assert '<h3 tabindex="-1">A &amp; B <span class="n">1</span></h3>' in rendered
    assert '<h4 class="name" tabindex="-1">1 &lt; 2</h4><span class="tag">Optional</span>' in rendered
    assert '<p class="desc">5 &gt; 4</p>' in rendered and '<dt>Rewards</dt><dd class="reward">5 XP</dd>' in rendered
    assert 'placeholder="Search 2 projects and 1 quest"' in rendered
    tabs = [part.split('"')[0] for part in rendered.split('data-tab="')[1:4]]
    assert tabs == ["mod", "quests", "config"]


def test_a_pack_without_quests_has_no_trace_of_them(make_pack: MakePack, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(site.site_meta, "resolve_meta", lambda *_, **__: {})
    rendered = site_pages.render_page(site.load_page(make_pack(project("jei"), overrides=["config"])))
    body = rendered.split("</style>")[1].split("<script>")[0]
    assert "quest" not in body.lower()


def test_many_chapters_share_the_last_line() -> None:
    entry = site_quests.Quest("c/q", "Q", (), False, (), (), ())
    chapters = [site_quests.Chapter(f"c{index}", f"Chapter {index}", (entry,)) for index in range(16)]
    assert len(site_pages.chapter_lines(chapters[:14]).lines) == 14
    line_map = site_pages.chapter_lines(chapters)
    assert [line.label for line in line_map.lines][-2:] == ["Chapter 12", "Other chapters"]
    assert line_map.lines[-1].count == 3 and line_map.positions["c15"] == 13


def make_jar(files: dict[str, Any]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as jar:
        for name, content in files.items():
            jar.writestr(name, content if isinstance(content, bytes) else json.dumps(content))
    return buffer.getvalue()


def put_jars(pack: Pack) -> None:
    inner = make_jar(
        {
            "assets/create/lang/en_us.json": {"block.create.cog": "§6Cogwheel", "advancement.burner": "Tame a fire"},
            "data/create/advancement/burner.json": {"display": {"description": {"translate": "advancement.burner"}}},
            "data/create/advancement/bare.json": {"display": {"title": {"text": "Bare title"}}},
        }
    )
    outer = make_jar({"META-INF/jarjar/create.jar": inner, "assets/broken/lang/en_us.json": b"no json"})
    vanilla = make_jar({"assets/minecraft/lang/en_us.json": {"item.minecraft.redstone": "Redstone Dust"}})
    server = core.CACHE / "servers/neoforge/libraries/net/minecraft/server/1.21.1-1/server-1.21.1-1-extra.jar"
    for path, content in ((pack.dir / "mods" / "create.jar", outer), (server, vanilla)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def test_names_are_read_from_jars_and_kept(pack: Pack, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    tasks = [
        {"type": "item", "item": "create:cog"},
        {"type": "advancement", "advancement": "create:burner"},
        {"type": "advancement", "advancement": "create:bare"},
        {"type": "item", "item": "redstone"},
        {"type": "item", "item": "create:gone"},
    ]
    put_quests(pack, one={"tasks": tasks})
    file = pack.dir / site_names.FILE

    with pytest.raises(SetupError, match="just check demo"):
        site_quests.load_chapters(pack, refresh_names=True)
    (pack.dir / "mods").mkdir()
    (pack.dir / "mods" / "a.jar").write_bytes(b"not a jar")
    with pytest.raises(SetupError, match="just test demo --only server"):
        site_quests.load_chapters(pack, refresh_names=True)
    assert not file.exists()

    put_jars(pack)
    capsys.readouterr()
    fresh = site_quests.load_chapters(pack, refresh_names=True)
    assert fresh[0].quests[0].tasks == (
        "Gather 1 × Cogwheel",
        "Tame a fire",
        "Bare title",
        "Gather 1 × Redstone Dust",
        "Gather 1 × Gone",
    )
    assert "no names for 1 IDs in its quests (create:gone)" in capsys.readouterr().out
    assert json.loads(file.read_text())["items"] == {
        "create:cog": "Cogwheel",
        "minecraft:redstone": "Redstone Dust",
    }

    kept = file.read_bytes()
    site_quests.load_chapters(pack, refresh_names=True)
    assert file.read_bytes() == kept
    # The jars are not needed any more.
    for jar in (pack.dir / "mods").iterdir():
        jar.unlink()
    assert site_quests.load_chapters(pack) == fresh


def test_names_file_must_hold_names(pack: Pack) -> None:
    put_quests(pack, one={})
    for content in ("[]", '{"other": {}}', '{"items": {"a": 1}}', "{"):
        (pack.dir / site_names.FILE).write_text(content)
        with pytest.raises(SetupError, match=r"site-names\.json"):
            site_quests.load_chapters(pack)


def test_cli_refreshes_names() -> None:
    parser = cli._parser()
    assert parser.parse_args(["site", "demo", "--refresh-names"]).refresh_names is True
    assert parser.parse_args(["site-index"]).refresh_names is False
