# Project instructions

This repo holds several independent Minecraft modpacks, managed with Pakku, in `packs/<slug>/`. New packs default to Minecraft 1.21.1, NeoForge 21.1.268, Java 21, CurseForge and Modrinth, client and server.

## Commands

- `just new <slug>`: create a pack.
- `just import <slug> <file>`: create a pack from a `.mrpack` or CurseForge `.zip`. It fails if it had to leave anything out, but keeps the new pack and lists what is missing.
- `bin/pakku <slug> <command>`: change a pack, such as `bin/pakku my-pack add jei`. Never use plain `pakku`: it runs a different, global copy.
- `just check <slug>`: download, export and verify. Run it after every change to a pack.
- `just test <slug> [--only server|client]`: export the pack, start and stop its server, then start its client and load a new world. The client opens a window on the user's desktop for a few minutes. `just test-all` checks and tests every pack.
- `just profile <slug> [--save-baseline]` and `just profile-compare <slug>`: performance, with spark and the newest local Questy build.
- `just inspect <slug>`: keeps a server running so that `bin/questy <slug> [tool] [json]` can question it.
- `just lint`: run it after changing `scripts/` or `tests/`.

## Rules

- Read the Minecraft and loader versions from `pakku-lock.json`. Do not repeat them elsewhere.
- Change mods through `bin/pakku`, and never edit `pakku-lock.json` by hand. Commit it together with `pakku.json`.
- Put config files in the pack folder, in a folder listed under `overrides` in `pakku.json` (`config`, `defaultconfigs` and `kubejs` by default). Loose files, and files for one side only, go in `.pakku/overrides`, `.pakku/server-overrides` or `.pakku/client-overrides`.
- Java options: `.pakku/server-overrides/user_jvm_args.txt` for the server and `client_jvm_args.txt` for the client, both 10 GB by default. Add other options only when `just profile` shows that they help. If a test says too little memory is free, tell the user; `PACK_SERVER_MEMORY` and `PACK_CLIENT_MEMORY` allow less for one run.
- Files that mods write during a test stay in `.run/`. Copy the ones worth keeping into the pack.
- Pakku can exit with code 0 after a failure. Trust `just check`, not Pakku's exit code.
- `just check` notes folders that are in no export, and mods found on only one platform. The jar of such a mod is bundled into the other platform's export, so check that the licence allows it.
- Start servers and clients only through these commands, never with `nohup` or `&`. The scripts accept the Minecraft EULA and stop what they start.
- Questy and the test mods belong only in `.run/`, never in a pack. Questy is private and must not be published.
- Never print, copy or commit `.env`: it holds the CurseForge key.
- Release tags are per pack: `<slug>-v1.2.0`.

## Agent configuration

The shared working agreement (tone, toolchain, verification, security, confidence levels) comes from the `core-instructions` rule in the `agent-pack` pack.

CLAUDE.md, AGENTS.md, and the other AI tool files are generated from `.agnostic-ai/` and the installed packs. Edit `.agnostic-ai/AGNOSTIC_AI.md` and the project specs, then run `agnostic-ai sync`.
