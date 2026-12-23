# LunarShore

Imported from `lunarshore-0.1.0-modrinth.mrpack`, built by the `polymerium` project.

## Decisions

- 22 mods that the archive bundled as jars exist only on CurseForge. They are pinned to the same CurseForge files, checked by SHA-1.
- `export_server_side_projects_to_client` is on. Pakku marks 39 mods, mostly world generation, as server-only, but the archive also gives them to the client. Singleplayer worlds need them.
- Mods are updated to the latest version on each platform, so they are newer than in the archive.
- Forgematica is pinned (`update_strategy: NONE`) to 0.4.2 on Modrinth and 0.4.3 on CurseForge. Its 0.4.3 release on Modrinth lists the sources jar as the main file, and Pakku would ship that.
- Chunky is marked as redistributable, because its licence is GPLv3.
- Create Aeronautics: Explosion Physics is in no export, because its licence is All Rights Reserved.
- BiomeSpy, Construction Wands Revived, CoroUtil, Weightworks, Lift-n-Load, Rubberworks and Disenchant Anvil are pinned to the newest version that both platforms have. Otherwise the server pack takes the CurseForge version, and it refuses Modrinth clients over Construction Wands and Lift-n-Load.
- Rubberworks 1.1.6 and newer also need Titam Library. `pakku update` does not add new dependencies.
- Nature's Spirit is pinned to 2.3.2. Its 2.4 betas moved classes that Nature's Delight 1.13.2 uses, which stops the server and the client.
- Controlify is client-only. Version 3.0.1 loads a client class on a dedicated server and stops it.

## Configs

- Create: Pillagers Arise has a factor of 1 in `sparsestructures.json5`. It already spaces its structures 130 to 600 chunks apart, and the global factor of 3 made them almost impossible to find.
- New players start in a window at 60 FPS with GUI scale 3 and shaders off. F6 turns shaders on. These defaults are in `config/defaultoptions` and `config/iris.properties`.
- Alex's Caves has `biome_ambient_light_coloring` off. It recolours the light map that Distant Horizons also uses, and [players report](https://forums.minecraftforge.net/topic/151534-problem-found-not-resolved-distant-horizons-not-keeping-chunks-rendered) that distant terrain then fails to render. Distant Horizons shows its chat warning either way.
- `config/defaultoptions/keybindings.txt` keeps one general action on each busy key and moves the others. Actions for a held tool or a vehicle still share keys. Voice group and icon keys, lantern debug keys and Punchy's sword inspect keys are unbound.
- Horse actions that shared a key with a menu need Ctrl, like the mod's own rider panel (Ctrl+E). Effortless Building uses Ctrl+Z and Ctrl+Y.

## Memory and Java options

Exports cannot carry these to players, who set them in their launcher: 10 GB of memory (`-Xmx10G`) and

```
-XX:ReservedCodeCacheSize=512m -XX:-G1UseAdaptiveIHOP -XX:InitiatingHeapOccupancyPercent=60
```

Measurements in the `polymerium` project showed less garbage collector work, but no better tick times. Do not combine them with ZGC or "Aikar's flags".
