# LunarShore

Imported from `lunarshore-0.1.0-modrinth.mrpack`, built by the `polymerium` project.

## Decisions

- The archive bundled 22 mods as jars that exist only on CurseForge. The ones still in the pack are pinned to the same CurseForge files, checked by SHA-1.
- On 2026-12-27 mods that exist only on CurseForge were replaced or removed, so that the Modrinth export bundles fewer jars. Chisel Reborn replaces Chisel Chipped Integration, ItemMerge replaces Leaky, and Put A Plug In It (PAPI) replaces AllTheLeaks and fix GPU memory leak. Neo Mantle (no mod here needs it), Building Gadgets 2 and Prone was Pressed are gone without a replacement. Cupboard stays, because Recipe Essentials and Structure Essentials need it.
- Crafting Recipes For Create stands in for Create: Chipped, but is not the same: it adds Create saw recipes for the blocks of Chipped, and has none of the roughly 595 blocks that Create: Chipped added. It is added without Create Fabric, which its Modrinth page wrongly lists as a dependency for NeoForge. Its licence allows it in free modpacks that credit its author, BrayDog2010.
- On 2026-12-27, 50 mods that Pakku knew only on Modrinth were joined to their CurseForge pages, which have other names there. The files on both platforms are identical, matched by CurseForge's fingerprint and SHA-1. The CurseForge export refers to them instead of containing them. To do this for another mod, remove it with `rm -D` and add it with `add -D prj --cf <slug>:<file id> --mr <slug>:<version id>`. Without the removal, Pakku leaves links to a project ID that no longer exists. Then add its own dependencies again with `link <dependency> <mod>`, in that order.
- Smart Diesel Generator, Delightful Creators and SnAssets Library have a newer file on CurseForge than on Modrinth. After `pakku update` the two platforms can differ, so check that servers and clients still match.
- The CurseForge export still contains nine mods whose authors block downloads by other programs than the CurseForge app: 3D Skin Layers, ATi Structures, Advanced Weather, Dreams & Desires, Frogport Reworked, Oxidized, Ore Distribution Scanner, Ragdoll Push and Wavey Capes. AeroEngine, Create: Avionics, No Chat Reports, Noisium and SPBR have a CurseForge page that was not available on that day.
- Create: Avionics comes from its author's Modrinth page, instead of a copy on CurseForge that contained the older 0.4.0. It is on Modrinth only, so the CurseForge export contains the jar. It is MIT.
- Existing worlds lose the placed blocks and the items of the removed mods, among them those of Create: Chipped and Chisel Chipped Integration. `just test` passed on the server and the client with new worlds on 2026-12-27; an existing world was not tried.
- `export_server_side_projects_to_client` is on. Pakku marks 38 mods, mostly world generation, as server-only, but the archive also gives them to the client. Singleplayer worlds need them.
- Mods are updated to the latest version on each platform, so they are newer than in the archive.
- Forgematica is pinned (`update_strategy: NONE`) to 0.4.2 on Modrinth and 0.4.3 on CurseForge. Its 0.4.3 release on Modrinth lists the sources jar as the main file, and Pakku would ship that.
- Polytone is left out. It is on the Distant Horizons [list of incompatible mods](https://gitlab.com/distant-horizons-team/distant-horizons/-/wikis/1-user-guide/1-frequently-asked-questions/4-mod-support/Mod-Support), and nothing in the pack needs it.
- Chunky is left out. Distant Horizons warns that it can leave holes in distant terrain, and has its own pre-generation.
- Distant Horizons SeedGen is left out. Version 0.9.1 does not work with Distant Horizons 3.4.1: it logs errors at startup, and the server never finishes shutting down.
- Turbo for Distant Horizons is an addon that generates the distant terrain. It needs 1.7.1 or newer here, because 1.7.0 crashes on startup with C2ME. Pakku removes Distant Horizons along with it, so check for that when removing Turbo.
- Warp Book comes from Modrinth only. CurseForge stopped at 3.5.0, and one version on both platforms keeps servers and clients compatible. Its licence (GPL-3.0) allows bundling it in the CurseForge export.
- Advanced Weather and Ore Distribution Scanner come from Modrinth only, at the same versions as before. Their authors turned off third-party downloads on CurseForge, so the CurseForge CDN answers 403 and the server pack export failed. The CurseForge export bundles both jars. Advanced Weather is MIT. Ore Distribution Scanner uses the [Alkeari licence](https://alkeari.com/license/), which allows modpacks that reference or install the mod from an official source, and does not clearly allow a jar inside an archive. Before publishing the CurseForge export or the server pack, ask the author or remove that mod.
- Create: Power Grid is there because Create: Power Chip needs it.
- Create Aeronautics: Explosion Physics is in no export, because its licence is All Rights Reserved.
- BiomeSpy, Construction Wands Revived, Weightworks, Lift-n-Load, Rubberworks and Disenchant Anvil are pinned to the newest version that both platforms have. Otherwise the server pack takes the CurseForge version, and it refuses Modrinth clients over Construction Wands and Lift-n-Load.
- Rubberworks 1.1.6 and newer also need Titam Library. `pakku update` does not add new dependencies.
- Nature's Spirit is pinned to 2.3.2. Its 2.4 betas moved classes that Nature's Delight 1.13.2 uses, which stops the server and the client.
- AxonOS Keybinds and AxonOS Core exist only on CurseForge and are client-only. Their licence is All Rights Reserved, but the pages of [Keybinds](https://www.curseforge.com/minecraft/mc-mods/axonos-keybinds) and [Core](https://www.curseforge.com/minecraft/mc-mods/axonos-core) allow them in any modpack. The Modrinth export bundles both jars.
- AxonOS Keybinds replaces the key bindings screen of Controlling. Hold Shift while opening it to get that one instead.
- Ember's Atlas replaces Xaero's maps. Its [licence](https://tysontheember.dev/legal/eml-v2.0.md) allows modpacks that download it from CurseForge or Modrinth, but not archives that contain it. The server pack contains it, so do not publish that archive.
- EMI is the recipe viewer instead of JEI. Most mods here, Create among them, only have a JEI plugin, so [TooManyRecipeViewers](https://modrinth.com/mod/tmrv) (TMRV, client only) runs those plugins in EMI. Do not add JEI back next to it: the two are incompatible. TMRV is OSL-3.0; both exports reference the file and do not contain it.
- TMRV reports itself as JEI 19.27, but LDLib2, Polymorph and three Sophisticated mods ask for a newer JEI. `dependencyOverrides` in `config/fml.toml` drops that check. When a mod update stops the client with a complaint about the JEI version, add the mod there.
- Mods that need JEI itself are gone. Create JEI Compat uses a JEI class that TMRV does not have, and stopped the client at startup. EMI Loot and JEI/REI/EMI WorldGen (it needs no JEI, despite its name) replace Just Enough Resources and JEI Ores, and EMI Professions replaces Just Enough Professions. EMI Trades Reborn shows villager trades. It logs an error for about four trades from other mods, because C2ME blocks how it reads them, and leaves those out.
- Just Enough Effect Descriptions and Just Enough Breeding stay, because both have an EMI plugin of their own.
- Refined Storage has its EMI integration instead of the JEI one. JEIOptimizer went away with JEI. Mezz Config is installed on its own.
- The creative tabs and the collapsed groups in EMI's item list come from Reliable EMI. EMI++ can do both as well, but its tabs are off by default and it has no groups of its own. Leave its tabs off, or the list gets two tab bars.
- EMI Structures is left out. Version 0.1.1 analyses every structure when a server starts, which blocked it for 20 to 41 seconds, and has no setting against it. That failed `just test`, and once the server's watchdog stopped the server.
- Create Sequenced Pager and EMI For Create Stock are on Modrinth only, so the CurseForge export contains their jars. Both are MIT.
- Regions Unexplored adds biomes. In an existing world they appear only in new chunks, so borders with older terrain can be abrupt.
- MalisisDoors Reborn is pinned to 1.0.5, the newest version on Modrinth. CurseForge is ahead (1.0.22 on 2026-12-26). Its licence is All Rights Reserved, so the newer jar must not be bundled in the Modrinth export. Unpin it when Modrinth catches up.
- Moog's Mineshafts Reimagined is left out, because YUNG's Better Mineshafts is there. Each replaces the vanilla mineshafts without regard to the other, so both kinds would generate and run into each other. Moog's Structure Lib has to stay: the End and Nether structures need it, but Pakku removes it along with a mod that uses it.
- Improved Inventory Tabs stands in for two others: Inventory Tabs Next has no version for Minecraft 1.21.1, and the original Inventory Tabs is a Fabric mod there, although it is listed for NeoForge, so it needs Sinytra Connector. It is client-only, so the platforms can have different versions (1.5.0 on CurseForge, 1.4.1 on Modrinth). The client test uses the Modrinth one.
- Controlify is client-only. Version 3.0.1 loads a client class on a dedicated server and stops it.
- Vein Miner is a data pack (7.1.1 for 1.21.1), not a mod. [Global Packs](https://modrinth.com/mod/globalpacks) loads it from `datapacks/` when a world is created, so an existing world needs it copied into `world/datapacks`. Its licence is GPL-3.0; it is on Modrinth only, so the CurseForge export contains the zip. Crouch and break a log to use it. Cleaning up leaves needs its separate Leave Decay add-on, which is not installed.

## Configs

- New players start in a window at 60 FPS with GUI scale 3. These defaults are in `config/defaultoptions`.
- Complementary Reimagined with Euphoria Patches is the default shader and is on. F6 turns shaders off. Euphoria Patcher makes this shader's folder at startup, and its name holds both versions, so change `shaderPack` in `config/iris.properties` after updating either one.
- Alex's Caves has `biome_ambient_light_coloring` off, as the [Distant Horizons wiki](https://gitlab.com/distant-horizons-team/distant-horizons/-/wikis/1-user-guide/1-frequently-asked-questions/4-mod-support/Mod-Support) advises. Otherwise distant terrain does not render.
- Distant Horizons has `showModCompatibilityWarningsOnStartup` off, because it keeps asking for that Alex's Caves change. This also hides its warnings about mods added later.
- Distant Horizons has horizontal and vertical quality on HIGH (the mod's default is MEDIUM), which costs more GPU, memory and CPU, so lower it in its settings on a weaker machine. It has 4 threads, down from 6, to leave more of the processor to the game. Distant terrain can appear more slowly; that is not measured.
- `config/defaultoptions/keybindings.txt` keeps one general action on each busy key and moves the others. Actions for a held tool, a vehicle or a screen still share keys; `keybind-shares.json` lists each share with its reason, and the keys that mods keep in their own configs. Unbound are the lantern debug keys, Punchy's sword inspect keys, the physics goggles overlays, Synaxis's last camera, the Gadgets 'n' Gizmos tutorial and the Deep Learner in a curio slot.
- Many always-available actions need Alt: Curios, Accessories, the marker list, the map ping, the Ender IO magnet and travel staff, and the backpack on a chest. Near a Create toolbox, Alt opens its menu first.
- Forgematica uses the comma where it had M, because M is the map. Its two settings screens have no key of their own; its menu opens them. `config/defaultoptions/extra/config/litematica.json` holds this, and Default Options copies it only for players without that file.
- The brightness key is F12, because MiniHUD's light overlay has F7 (`config/minihud.json`).
- Ember's Atlas uses the keys that Xaero's maps had: M for the map, Alt+U for markers, Insert for a new marker, Y for settings. Its own defaults clash with the backpack (B), the stock ticker (=), the cyberware menu (-) and Let It Walk (Z).
- Ember's Atlas has a round minimap of 104 px that shows the time, the FPS and the day, with a smaller pointer and smaller marker icons. These defaults are in `config/embersatlas/client.json`.
- Vein Miner uses the data pack's own trigger list: all ores and all log families. Trees need no special tool, and ores need a pickaxe. Logs of modded trees are not included; add them to one of the `#veinminer:family/custom_*` tags with a KubeJS tag file (`kubejs/data/veinminer/tags/block/`).
- Horse actions that shared a key with a menu need Ctrl, like the mod's own rider panel (Ctrl+E). Effortless Building uses Ctrl+Z and Ctrl+Y.

## World generation

Measured on 2026-12-27 with `just profile lunarshore --worldgen` on a 6-core Ryzen 5 3600. Runs with the same settings differ by up to 8 %, so compare several, in turns.

- Streams Reflowing reads the land more coarsely: `terrainAccuracyLevel=LOW` and `adaptiveGridRead=false`. Rivers, streams and lakes stay on, but their courses follow the land less closely. Four runs averaged 25.8 chunks per second, against 24.2 in seven runs without it, and the slowest part took 11.6 s instead of 13.5 s. This counts only for new worlds.
- C2ME has its default limit on chunk loads at the same time again (`maxConcurrentChunkLoads`, 45), where the imported pack allowed 2. This is for loading chunks around a player, which the measurement does not cover.
- Turbo for Distant Horizons has `exact_radius = 0`. With its default of 16 it generates all chunks in that radius in full in the background, in singleplayer. Without it, distant terrain just outside the render distance has less detail.
- Tried and not used: 9 C2ME threads instead of 6 (4 to 10 % slower, 30 % more CPU per chunk), Fast Noise instead of Noisium (no faster), and `-XX:+UseTransparentHugePages` (no faster).

## Servers

- Distant Horizons must have the same version on the server and on every client.
- Pre-generate distant terrain while nobody plays, for example `/dh pregen start overworld 0 0 256` for 256 chunks around the centre. `/dh pregen status` shows the progress.

## Memory and Java options

Exports cannot carry these to players, who set them in their launcher: 10 GB of memory (`-Xmx10G`) and

```
-XX:ReservedCodeCacheSize=512m -XX:+UseZGC -XX:+ZGenerational
```

The [Distant Horizons wiki](https://gitlab.com/distant-horizons-team/distant-horizons/-/wikis/1-user-guide/1-frequently-asked-questions/2-problems-and-solutions/Problems-and-Solutions) advises ZGC against stutter. Java 21 needs [both options](https://inside.java/2023/11/28/gen-zgc-explainer/) for its newer version. Its effect on this pack is not measured yet. Do not combine them with "Aikar's flags" or other G1 options.
