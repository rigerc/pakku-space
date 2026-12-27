# Shore

Imported from `shore-0.1.0-modrinth.mrpack`, built by the `polymerium` project. Not started here yet: only `just check` was run.

## Decisions

- The mods have the versions of the archive, checked by SHA-1, except Synaxis. On CurseForge, 20 mods are set back to the versions that `polymerium` pins, because the import took newer ones.
- 11 mods had a newer version on CurseForge than on Modrinth, and the server pack took that one, so it could refuse Modrinth clients. 10 of them now have the version of the archive on both platforms: Construction Wands Revived, CoroUtil, Create: Enchantment Industry, Lift n' Load, Rubberworks, Disenchant Anvil, Jade, MezzConfig, Polymorph and Simple Voice Chat.
- Synaxis went from 1.6.3 to 1.5.0, the newest version that both platforms have.
- Six of these are pinned (`update_strategy: NONE`), because their newest versions differ between the platforms: Construction Wands Revived, CoroUtil, Lift n' Load, Rubberworks, Disenchant Anvil and Synaxis.
- 22 mods that the archive bundled as jars exist only on CurseForge. They are pinned to the same CurseForge files.
- `export_server_side_projects_to_client` is on. Pakku marks 37 mods, mostly world generation, as server-only, but the archive also gives them to the client. Singleplayer worlds need them.
- Controlify is client-only. It loads a client class on a dedicated server and stops it.
- Create Aeronautics: Explosion Physics is in no export, because its licence is All Rights Reserved. The original archive did contain it.
- Chunky is marked as redistributable. Its licence is GPL-3.0, but CurseForge does not offer its file to other programs, so Pakku would leave it out of the CurseForge and server packs.
- Advanced Weather and Ore Distribution Scanner come from Modrinth only, with the same files as before. Their authors turned off third-party downloads on CurseForge. Pakku then makes the address itself, wrongly for 8-digit file numbers, so a new clone could not download them or build the server pack.
- Files with access tokens, a password or player accounts are left out of the configs, or emptied.

## Known problems

- Six mods are older on CurseForge than on Modrinth, as in `polymerium`, and the server pack has the Modrinth version. It may refuse CurseForge clients: CC: Tweaked, Nearby Crafting, Ragdoll Reactions, Recipe Book Access API, Sable CleanUp, Sable: Ragdolls.
- Biome Spawn Point and BiomeSpy are newer in the server pack than in the Modrinth pack. Pakku marks both as server-only.
- The CurseForge export now bundles the jars of Advanced Weather (MIT) and Ore Distribution Scanner. The [licence](https://alkeari.com/license/) of the second allows modpacks that install it from an official source, and does not clearly allow a jar inside an archive. Ask the author or remove it before publishing the CurseForge export or the server pack.
- The CurseForge export bundles jars that exist only on Modrinth. These are All Rights Reserved, so get permission before publishing it: AeroEngine, SnAssets Library, Punchy!, ATi Structures, Create: Smart Diesel Generator Addon, Sable: Ragdoll Corpse, Sable: Physics Compat, Create: Frogport Reworked. The art of Create: Dreams & Desires is too.
- The Modrinth export bundles 21 jars that exist only on CurseForge. Their licences are not checked.

## Memory and Java options

`.pakku/overrides/PERFORMANCE.md` ships with the pack and lists the memory and Java options for players. `client_jvm_args.txt` has only the memory: the other options are not measured with `just profile` yet.
