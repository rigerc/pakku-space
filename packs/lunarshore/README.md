# LunarShore

Imported from `lunarshore-0.1.0-modrinth.mrpack`, built by the `polymerium` project.

## Decisions

- 22 mods that the archive bundled as jars exist only on CurseForge. They are pinned to the same CurseForge files, checked by SHA-1.
- `export_server_side_projects_to_client` is on. Pakku marks 38 mods, mostly world generation, as server-only, but the archive also gives them to the client. Singleplayer worlds need them.
- Mods are updated to the latest version on each platform, so they are newer than in the archive.
- Forgematica is pinned (`update_strategy: NONE`) to 0.4.2 on Modrinth and 0.4.3 on CurseForge. Its 0.4.3 release on Modrinth lists the sources jar as the main file, and Pakku would ship that.
- Polytone is left out. It is on the Distant Horizons [list of incompatible mods](https://gitlab.com/distant-horizons-team/distant-horizons/-/wikis/1-user-guide/1-frequently-asked-questions/4-mod-support/Mod-Support), and nothing in the pack needs it.
- Chunky is left out. Distant Horizons warns that it can leave holes in distant terrain, and has its own pre-generation.
- Distant Horizons SeedGen is left out. Version 0.9.1 does not work with Distant Horizons 3.4.1: it logs errors at startup, and the server never finishes shutting down.
- Turbo for Distant Horizons is an addon that generates the distant terrain. It needs 1.7.1 or newer here, because 1.7.0 crashes on startup with C2ME. Pakku removes Distant Horizons along with it, so check for that when removing Turbo.
- Warp Book comes from Modrinth only. CurseForge stopped at 3.5.0, and one version on both platforms keeps servers and clients compatible. Its licence (GPL-3.0) allows bundling it in the CurseForge export.
- Create: Power Grid is there because Create: Power Chip needs it.
- Create Aeronautics: Explosion Physics is in no export, because its licence is All Rights Reserved.
- BiomeSpy, Construction Wands Revived, Weightworks, Lift-n-Load, Rubberworks and Disenchant Anvil are pinned to the newest version that both platforms have. Otherwise the server pack takes the CurseForge version, and it refuses Modrinth clients over Construction Wands and Lift-n-Load.
- Rubberworks 1.1.6 and newer also need Titam Library. `pakku update` does not add new dependencies.
- Nature's Spirit is pinned to 2.3.2. Its 2.4 betas moved classes that Nature's Delight 1.13.2 uses, which stops the server and the client.
- AxonOS Keybinds and AxonOS Core exist only on CurseForge and are client-only. Their licence is All Rights Reserved, but the pages of [Keybinds](https://www.curseforge.com/minecraft/mc-mods/axonos-keybinds) and [Core](https://www.curseforge.com/minecraft/mc-mods/axonos-core) allow them in any modpack. The Modrinth export bundles both jars.
- AxonOS Keybinds replaces the key bindings screen of Controlling. Hold Shift while opening it to get that one instead.
- Ember's Atlas replaces Xaero's maps. Its [licence](https://tysontheember.dev/legal/eml-v2.0.md) allows modpacks that download it from CurseForge or Modrinth, but not archives that contain it. The server pack contains it, so do not publish that archive.
- Controlify is client-only. Version 3.0.1 loads a client class on a dedicated server and stops it.

## Configs

- Create: Pillagers Arise has a factor of 1 in `sparsestructures.json5`. It already spaces its structures 130 to 600 chunks apart, and the global factor of 3 made them almost impossible to find.
- New players start in a window at 60 FPS with GUI scale 3 and shaders off. F6 turns shaders on. These defaults are in `config/defaultoptions` and `config/iris.properties`.
- Alex's Caves has `biome_ambient_light_coloring` off, as the [Distant Horizons wiki](https://gitlab.com/distant-horizons-team/distant-horizons/-/wikis/1-user-guide/1-frequently-asked-questions/4-mod-support/Mod-Support) advises. Otherwise distant terrain does not render.
- Distant Horizons has `showModCompatibilityWarningsOnStartup` off, because it keeps asking for that Alex's Caves change. This also hides its warnings about mods added later.
- Distant Horizons has horizontal and vertical quality on HIGH (the mod's default is MEDIUM) and 6 threads instead of 4. Both cost more GPU, memory and CPU, so lower them in its settings on a weaker machine.
- `config/defaultoptions/keybindings.txt` keeps one general action on each busy key and moves the others. Actions for a held tool or a vehicle still share keys. Lantern debug keys and Punchy's sword inspect keys are unbound.
- Ember's Atlas uses the keys that Xaero's maps had: M for the map, U for markers, Insert for a new marker, Y for settings. Its own defaults clash with the backpack (B), the stock ticker (=), the cyberware menu (-) and Let It Walk (Z).
- Ember's Atlas has a round minimap of 104 px that shows the time, the FPS and the day, with a smaller pointer and smaller marker icons. These defaults are in `config/embersatlas/client.json`.
- Horse actions that shared a key with a menu need Ctrl, like the mod's own rider panel (Ctrl+E). Effortless Building uses Ctrl+Z and Ctrl+Y.

## Servers

- Distant Horizons must have the same version on the server and on every client.
- Pre-generate distant terrain while nobody plays, for example `/dh pregen start overworld 0 0 256` for 256 chunks around the centre. `/dh pregen status` shows the progress.

## Memory and Java options

Exports cannot carry these to players, who set them in their launcher: 10 GB of memory (`-Xmx10G`) and

```
-XX:ReservedCodeCacheSize=512m -XX:+UseZGC -XX:+ZGenerational
```

The [Distant Horizons wiki](https://gitlab.com/distant-horizons-team/distant-horizons/-/wikis/1-user-guide/1-frequently-asked-questions/2-problems-and-solutions/Problems-and-Solutions) advises ZGC against stutter. Java 21 needs [both options](https://inside.java/2023/11/28/gen-zgc-explainer/) for its newer version. Its effect on this pack is not measured yet. Do not combine them with "Aikar's flags" or other G1 options.
