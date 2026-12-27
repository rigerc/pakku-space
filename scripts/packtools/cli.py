"""The command line behind the justfile."""

from __future__ import annotations

import argparse
import asyncio
import signal
import sys
from collections.abc import Callable
from pathlib import Path
from types import FrameType

from . import (
    build,
    clean,
    client_perf,
    clients,
    importer,
    keybinds,
    levels,
    pakku,
    perf,
    pregen,
    prepare,
    prism,
    prism_sync,
    process,
    quests,
    readme,
    site_pages,
    spark,
    spark_perf,
    worldgen,
)
from .core import PACKS, ROOT, Cancelled, CheckFailed, Pack, SetupError, say

TARGETS = ["multiplatform", "modrinth", "curseforge"]


def main(arguments: list[str]) -> int:
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, _on_signal)
    # Pakku's own arguments are not for this parser.
    if arguments[:1] == ["pakku"] and len(arguments) > 1:
        return _guarded(lambda: pakku.run(arguments[1], arguments[2:]))
    options = _parser().parse_args(arguments)
    code = _guarded(lambda: _run(options))
    if options.command == "check" and code != 0:
        # Last and on stdout, so that a shortened output still has the result.
        say(f"[{options.slug}] FAILED.")
    return code


def _guarded(action: Callable[[], int]) -> int:
    try:
        return action()
    except CheckFailed as error:
        print(f"FAILED: {error}", file=sys.stderr)
        return 1
    except SetupError as error:
        print(f"Cannot run: {error}", file=sys.stderr)
        return 2
    except Cancelled:
        print("Interrupted.", file=sys.stderr)
        return 130
    finally:
        process.kill_all()


def _on_signal(number: int, frame: FrameType | None) -> None:
    raise Cancelled


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="just", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    new = commands.add_parser("new", help="create a pack")
    new.add_argument("slug")
    new.add_argument("--mc", default=build.DEFAULT_MC)
    new.add_argument("--loader", default=build.DEFAULT_LOADER, metavar="NAME=VERSION")
    new.add_argument("--target", default=build.DEFAULT_TARGET, choices=TARGETS)

    source = commands.add_parser("import", help="make a pack from a .mrpack or CurseForge .zip")
    source.add_argument("slug")
    source.add_argument("file", type=Path)
    source.add_argument("--target", default=build.DEFAULT_TARGET, choices=TARGETS)

    for name in ("fetch", "check", "export", "client", "prism-launch"):
        commands.add_parser(name).add_argument("slug")

    instance = commands.add_parser("prism", help="update the pack's instance in Prism Launcher, or make it")
    instance.add_argument("slug")
    instance.add_argument("--dry-run", action="store_true", help="only list what would change in the instance")
    instance.add_argument(
        "--reset", action="append", default=[], metavar="PATH", help="take the pack's version of this file or folder"
    )

    server = commands.add_parser("server")
    server.add_argument("slug")
    server.add_argument("--port", type=int, default=25565)

    test = commands.add_parser("test")
    test.add_argument("slug")
    test.add_argument("--only", choices=levels.TESTS)

    commands.add_parser("test-all")

    profile = commands.add_parser("profile")
    profile.add_argument("slug")
    profile.add_argument("--seconds", type=int, help="length of each measurement, 5 to 300. Default: 60")
    profile.add_argument("--load", type=int, help="multiplies the mobs")
    profile.add_argument("--save-baseline", action="store_true")
    profile.add_argument("--client", action="store_true", help="the game client instead of the server")
    profile.add_argument("--world", type=Path, metavar="FOLDER", help="a copy of this played world, as it is")
    profile.add_argument("--new-scene", action="store_true", help="with --client: build its world again")
    profile.add_argument("--worldgen", action="store_true", help="how fast the server makes new terrain")
    profile.add_argument("--spark", action="store_true", help="also the time per mod")

    comparison = commands.add_parser("profile-compare")
    comparison.add_argument("slug")
    comparison.add_argument("--client", action="store_true", help="the client's results")
    comparison.add_argument("--world", type=Path, metavar="FOLDER", help="the results of this played world")
    comparison.add_argument("--worldgen", action="store_true", help="the results of new terrain")

    times = commands.add_parser("spark-report", help="show the time per mod from a profile that spark saved")
    times.add_argument("slug")
    times.add_argument("file", type=Path, nargs="?", help="default: the newest of the prepared server or client")
    times.add_argument("--client", action="store_true", help="the client's render thread")

    world = commands.add_parser("pregen", help="make a world and generate it in advance")
    world.add_argument("slug")
    world.add_argument("--name", default="pregen", help="the folder of the world")
    world.add_argument("--seed", help="a number or text; default: a random one")
    world.add_argument(
        "--world-type",
        type=pregen.game_id,
        metavar="ID",
        help="normal, large_biomes, amplified, flat, or one that a mod adds",
    )
    world.add_argument("--biome", type=pregen.game_id, metavar="ID", help="make the whole overworld this biome")
    world.add_argument(
        "--structures", action=argparse.BooleanOptionalAction, help="villages, mineshafts and so on; default: with them"
    )
    world.add_argument("--radius", type=int, default=128, help="in chunks around the spawn point, 32 or more")
    world.add_argument(
        "--dimension", action="append", metavar="ID", help=f"can be repeated; default: {pregen.OVERWORLD}"
    )
    world.add_argument("--no-zip", action="store_true", help="only the folder, without a zip file of it")

    pack_world = commands.add_parser("zip-world", help="zip a world that pregen made")
    pack_world.add_argument("slug")
    pack_world.add_argument("name", nargs="?", default="pregen", help="the folder of the world")

    commands.add_parser("quests-pull").add_argument("slug")
    commands.add_parser("keymap", help="draw the keys of the running client").add_argument("slug")

    install = commands.add_parser("prepare", help="install a pack for headlessmc-mcp")
    install.add_argument("slug")
    install.add_argument("--server", action="store_true", help="the server, with Packops")
    install.add_argument("--packops", action="store_true", help="add Packops to the client")
    install.add_argument("--spark", action="store_true", help="add spark, to record the time per mod")
    install.add_argument("--questpack", metavar="ID", help="the Boundless questpack to edit; a new ID starts one")
    install.add_argument("--fresh-quests", action="store_true", help="drop quest edits of the last session")
    install.add_argument("--fresh-keys", action="store_true", help="start the client with the pack's own keys")

    packops = commands.add_parser("packops")
    packops.add_argument("slug")
    packops.add_argument("tool", nargs="?")
    packops.add_argument("arguments", nargs="?", default="{}", help="JSON, or @file.json")
    packops.add_argument("--schema", metavar="TOOL", help="show a tool's arguments")
    packops.add_argument("--skill", metavar="NAME", help="show a guide that Packops ships")

    leftovers = commands.add_parser("clean", help="list what can be made again, and delete it with --yes")
    leftovers.add_argument("slug", nargs="?")
    leftovers.add_argument("--yes", action="store_true", help="delete it")

    removal = commands.add_parser("remove", help="remove a pack and its leftovers")
    removal.add_argument("slug")
    removal.add_argument("--yes", action="store_true", help="do it, instead of listing what would go")

    short = commands.add_parser("readme", help="write the README.md of a pack, or of every pack")
    short.add_argument("slug", nargs="?")

    page = commands.add_parser("site", help="write a public page for players")
    page.add_argument("slug")
    page.add_argument("--output", type=Path)
    page.add_argument("--refresh-meta", action="store_true")
    page.add_argument("--require-meta", action="store_true", help="fail if Modrinth cannot be reached")
    page.add_argument("--refresh-names", action="store_true", help="read item names for quests from the mods")

    index = commands.add_parser("site-index", help="write the front page and the page of every listed pack")
    index.add_argument("--refresh-meta", action="store_true")
    index.add_argument("--require-meta", action="store_true", help="fail if Modrinth cannot be reached")
    index.add_argument("--refresh-names", action="store_true", help="read item names for quests from the mods")

    sites = commands.add_parser("sites", help="write the pages of every pack and remove those of packs that are gone")
    sites.add_argument("--refresh-meta", action="store_true")
    sites.add_argument("--require-meta", action="store_true", help="fail if Modrinth cannot be reached")
    sites.add_argument("--refresh-names", action="store_true", help="read item names for quests from the mods")
    return parser


def _run(options: argparse.Namespace) -> int:
    match options.command:
        case "new":
            build.new(options.slug, options.mc, options.loader, options.target)
        case "import":
            importer.import_pack(options.slug, options.file, options.target)
        case "fetch":
            build.fetch(Pack(options.slug))
        case "check":
            build.static(Pack(options.slug))
        case "export":
            build.export(Pack(options.slug))
        case "server":
            return levels.play_server(Pack(options.slug), options.port)
        case "client":
            return levels.play_client(Pack(options.slug))
        case "prism":
            prism_sync.sync(Pack(options.slug), dry_run=options.dry_run, reset=options.reset)
        case "prism-launch":
            prism.launch(Pack(options.slug))
        case "test":
            wanted = [options.only] if options.only else levels.TESTS
            return 0 if levels.run_tests(Pack(options.slug), wanted, export=True) else 1
        case "test-all":
            return _test_all()
        case "profile":
            _profile(options)
        case "profile-compare":
            if options.worldgen:
                if options.client or options.world:
                    raise SetupError("--worldgen does not go with --client or --world.")
                worldgen.compare(Pack(options.slug))
            else:
                (client_perf if options.client else perf).compare(Pack(options.slug), options.world)
        case "spark-report":
            spark.report(Pack(options.slug), options.file, options.client)
        case "pregen":
            dimensions = options.dimension or [pregen.OVERWORLD]
            settings = pregen.Settings(options.seed, options.world_type, options.biome, options.structures)
            pregen.pregen(
                Pack(options.slug), options.name, settings, options.radius, dimensions, zipped=not options.no_zip
            )
        case "zip-world":
            pregen.zip_world(Pack(options.slug), options.name)
        case "prepare" if options.server:
            if options.fresh_keys:
                raise SetupError("--fresh-keys goes with the client: a server has no keys.")
            prepare.server(Pack(options.slug), options.questpack, options.fresh_quests, options.spark)
        case "prepare":
            if options.questpack or options.fresh_quests:
                raise SetupError("--questpack and --fresh-quests go with --server.")
            prepare.client(Pack(options.slug), options.packops, options.spark, options.fresh_keys)
        case "quests-pull":
            quests.pull(Pack(options.slug))
        case "keymap":
            pack = Pack(options.slug)
            keybinds.write_keymap(pack, perf.running_client(pack))
        case "packops" if options.schema:
            perf.show_schema(Pack(options.slug), options.schema)
        case "packops" if options.skill:
            perf.show_skill(Pack(options.slug), options.skill)
        case "packops":
            perf.call_tool(Pack(options.slug), options.tool, options.arguments)
        case "clean":
            clean.clean(options.slug, options.yes)
        case "remove":
            clean.remove(options.slug, options.yes)
        case "readme" if options.slug:
            readme.write(Pack(options.slug))
        case "readme":
            readme.write_all()
        case "site":
            site_pages.write_page(
                options.slug,
                options.output,
                refresh_meta=options.refresh_meta,
                require_meta=options.require_meta,
                refresh_names=options.refresh_names,
            )
        case "site-index":
            site_pages.write_index(
                refresh_meta=options.refresh_meta,
                require_meta=options.require_meta,
                refresh_names=options.refresh_names,
            )
        case "sites":
            site_pages.write_sites(
                refresh_meta=options.refresh_meta,
                require_meta=options.require_meta,
                refresh_names=options.refresh_names,
            )
    return 0


def _profile(options: argparse.Namespace) -> None:
    if options.spark and options.save_baseline:
        raise SetupError("--spark has no baseline of its own. Save one without it.")
    others = (options.seconds, options.load, options.world, options.client or None)
    if options.worldgen and any(other is not None for other in others):
        raise SetupError("--worldgen does not go with --client, --world, --seconds or --load.")
    seconds = 60 if options.seconds is None else options.seconds
    load = 1 if options.load is None else options.load
    if not 5 <= seconds <= 300 or load < 1:
        raise SetupError("--seconds takes 5 to 300, and --load 1 or more.")
    if options.world and load != 1:
        raise SetupError("--load does not go with --world: nothing is added to a played world.")
    if options.spark and seconds < 30:
        raise SetupError("--spark takes 30 seconds or more.")
    if options.new_scene and (options.world or not options.client):
        raise SetupError("--new-scene goes with --client, and not with --world.")
    pack, world = Pack(options.slug), options.world
    if options.client:
        client_perf.profile(pack, seconds, load, options.save_baseline, world, options.spark, options.new_scene)
        return
    test: perf.Test = worldgen.WorldgenTest() if options.worldgen else perf.TickTest(seconds, load, world)
    if options.spark:
        spark_perf.profile(pack, test)
    else:
        perf.profile(pack, test, options.save_baseline)


def _test_all() -> int:
    slugs = sorted(path.parent.name for path in PACKS.glob("*/pakku-lock.json"))
    if not slugs:
        raise SetupError("There are no packs yet. Create one with: just new <slug>")
    levels.require_display()
    clients.require_no_client()
    # Static checks mostly wait for downloads. Games need too much memory to run side by side.
    results = dict(zip(slugs, asyncio.run(_static_checks(slugs)), strict=True))
    for slug in slugs:
        if results[slug]:
            results[slug] = levels.run_tests(Pack(slug))
    say("\n" + "\n".join(f"{'PASSED' if passed else 'FAILED'}  {slug}" for slug, passed in results.items()))
    return 0 if all(results.values()) else 1


async def _static_checks(slugs: list[str]) -> list[bool]:
    limit = asyncio.Semaphore(4)

    async def one(slug: str) -> bool:
        async with limit:
            child = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "packtools", "check", slug,
                cwd=ROOT, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )  # fmt: skip
            output, _ = await child.communicate()
        say(output.decode(errors="replace").rstrip())
        return child.returncode == 0

    return await asyncio.gather(*(one(slug) for slug in slugs))
