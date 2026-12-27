<img src="assets/icon.svg" width="64" height="64" alt="">

# pakku-space

Several Minecraft modpacks in one repo, managed with [Pakku](https://github.com/juraj-hrivnak/Pakku), with commands to build, test and profile each of them. New packs start on Minecraft 1.21.1 with NeoForge, for CurseForge and Modrinth, client and server.

**[Browse the packs](https://rigerc.github.io/pakku-space/)**: the mods, config files and quests of each public pack.

## Setup

Linux x64 only. You need [mise](https://mise.jdx.dev), [just](https://just.systems), Python 3.12 or newer and [uv](https://docs.astral.sh/uv/).

1. Run `just setup` to install the pinned Pakku, HeadlessMC and Java.
2. Get a key from the [CurseForge developer console](https://console.curseforge.com), copy it, and pipe it in so it stays out of your shell history: `wl-paste | scripts/set-curseforge-key.sh`

## Make a pack

```bash
just new my-pack
bin/pakku my-pack add jei
just check my-pack
```

The archives end up in `packs/my-pack/build/`.

To start from an existing pack, import its `.mrpack` or CurseForge `.zip`:

```bash
just import my-pack ~/Downloads/some-pack.mrpack
```

This takes over the versions, mods, configs and scripts. It lists what it left out, such as jars bundled in the archive. The original platform keeps the exact mod versions; the other one gets the latest, and `just check` shows where they differ. It also lists settings that look like secrets, such as tokens and web panel passwords, because this repository is public.

## Config files

| Where in `packs/<slug>/` | Who gets it |
|---|---|
| `config/`, `defaultconfigs/`, `kubejs/` | Client and server |
| `.pakku/overrides/` | Client and server, for loose files |
| `.pakku/server-overrides/` | Server only, such as `server.properties` |
| `.pakku/client-overrides/` | Client only, such as `options.txt` |

To ship another folder, add its name to `overrides` in `pakku.json`. `just check` points out folders that are in no export.

## Memory and Java options

New packs allow the server and the client 10 GB each. Change that, or add other Java options, in the pack:

| File in `packs/<slug>/` | Used by |
|---|---|
| `.pakku/server-overrides/user_jvm_args.txt` | Every server run here, and people who install your server pack |
| `client_jvm_args.txt` | `just client`, `just prism-launch` and the client tests. Exports cannot contain it, so players set their own memory |

To allow less for one run: `PACK_SERVER_MEMORY=4G PACK_CLIENT_MEMORY=6G just test my-pack`. Tests refuse to start when the allowed memory is not free.

## Test and play

| Command | What it does |
|---|---|
| `just check <slug>` | Download, export and verify the archives, and update the pack's `README.md`. Fails on missing required mods and on secrets. The last line says PASSED or FAILED |
| `just test <slug>` | Export, start and stop the server, then start the client and load a new world. `--only server` or `--only client` picks one |
| `just test-all` | Check and test every pack |
| `just server <slug>` | Run the server in this terminal |
| `just client <slug>` | Play in a normal window. Log in once with `bin/hmc account login` |
| `just prism <slug>` | Check the pack and update its instance in Prism Launcher, or make it. `--dry-run` only lists the changes |
| `just prism-launch <slug>` | Play it in Prism, as last synced |
| `just pregen <slug>` | Make a world, generate it in advance, with real chunks and distant terrain, and zip it. See [Worlds generated in advance](#worlds-generated-in-advance) |
| `just zip-world <slug> [name]` | Zip a world that `just pregen` made |
| `just profile <slug>` | Measure the server's tick times and memory. `--save-baseline` keeps the result to compare with |
| `just profile <slug> --client` | Measure the FPS and memory of the game itself, in a window. `--new-scene` builds its world again |
| `just profile <slug> --world <folder>` | Measure a copy of a world you played, around the place where you left it. Also with `--client` |
| `just profile <slug> --worldgen` | Measure how fast the server makes new terrain, in chunks per second and CPU time per chunk |
| `just profile <slug> --spark` | The same measurement, and then which mods cost the server the most time. With `--client`, the most time per frame. Also with `--world`. With `--worldgen`, only the time per new chunk |
| `just profile-compare <slug>` | Show what changed since the baseline. `--client` for the client's, `--worldgen` for new terrain, `--world <folder>` for a played world's |
| `just spark-report <slug> [file]` | Show the time per mod from a `.sparkprofile` that spark saved. `--client` for the client's render thread |
| `just prepare <slug>` | Install the pack for an agent to launch and control. `--packops` adds Packops, `--spark` adds spark. `--fresh-keys` starts with the pack's own keys instead of those of the last session |
| `just prepare <slug> --server` | The same for its server, to question with `bin/packops <slug>` or to edit quests on. `--questpack ID` picks a Boundless questpack; `--fresh-quests` drops earlier quest edits |
| `just quests-pull <slug>` | Save the quests edited on that server as a patch for the pack |
| `just keymap <slug>` | Draw the keys of the client of `just prepare --packops`, next to the pack's own, as an HTML page |
| `just clean [slug]` | List what the other commands left behind and can make again. `--yes` deletes it. See [Disk space](#disk-space) |
| `just remove <slug>` | List what removing a pack would delete. `--yes` does it, and leaves the change in Git for you to commit |
| `just readme [slug]` | Write the short `README.md` of a pack, or of every pack. `just new`, `just import` and `just check` do it too. Write decisions, licence warnings and test results in the pack's `NOTES.md`, and a line about the pack as `tagline` in its `site.json` |
| `just site <slug>` | Write a public player page to `site/<slug>/index.html`, with its font next to it. `--output PATH` writes elsewhere; `--refresh-meta` refetches Modrinth metadata, including the download counts that decide which mods come first on the page. Run it once for a pack whose `build/site-meta.json` is from before 2026-12-24. A pack with Ember's Questing gets a Quests tab: after changing its quests, add `--refresh-names` once, which reads new item names from the mods into the pack's `site-names.json`. Commit that file |
| `just site-index` | Write the front page to `site/index.html`, and the page of every pack on it. `"listed": false` in a pack's `site.json` leaves the pack out. Readers can switch every page to compact rows |
| `just sites` | Does `just site-index`, then removes `site/<slug>` for every slug that is no longer a pack in `packs/`. It deletes only the page and font files it writes, and keeps a folder that holds anything else. Takes the same `--refresh-*` options |

The client test opens a normal game window on your desktop, uses your graphics card and closes by itself. Log in once with `bin/hmc account login`: without a login, HeadlessMC turns rendering off and the test fails. No client joins the server, so check that by hand if the server and client get different mod versions.

The client starts with the pack's default options, if it has the Default Options mod, but with a short view distance and no sound. The output lists the chat messages of that run, and `results.json` keeps them.

Only one client runs at a time: `just test`, `just client`, `just prism-launch`, `bin/hmc launch` and the launches of agents are refused while any Minecraft client is open, also one from another launcher.

`just test`, `client`, `profile`, `prepare` and `pregen` skip the export if nothing changed since the last one. `just check` and `just export` always make it.

These commands, except those for Prism, accept the [Minecraft EULA](https://aka.ms/MinecraftEULA) for you.

The client profile stands still in the same world with the same mobs each time, with V-Sync and the FPS limit off. The first run builds that world and keeps it in `.run/<slug>/scene-1/`, also when the pack changes, because a new world from the same seed can have other biomes. After adding mods that change the terrain, build a new one with `--new-scene` and save a new baseline. Keep its window visible and leave the computer alone while it runs. The window's size changes the FPS, so runs in different sizes are not compared. A screenshot next to the report shows what was measured.

Without `--world`, the terrain is Minecraft's normal one, always from the same seed. With it, nothing is added: the server only keeps the 15 by 15 chunks around your place running, and the client stands where you left. Close the world first; the original is never changed. Without a player on it, the server grows no crops and spawns no mobs. Each world has its own baseline, and the comparison warns if you played it since.

`just profile` adds no mods to the server: Minecraft itself reports the tick times, and Java the memory. The client gets Packops, which opens the world, and the control mods of headlessmc-mcp, which reads the FPS. The last lines of the output say how long each part of the run took. Older reports were made with spark and cannot be compared, so save a new baseline. For the times per mod, add `--spark`. That run adds spark, which first does nothing while the numbers are measured, and then records the same work. It is compared with your baseline, but never becomes one. With `--worldgen`, spark slows the work down even before it records, so that run only shows the times per mod. For a situation that only a player can cause, let an agent record a profile, see below.

Packops is the newest jar found in `~/.t3/projects/packops`. Set `PACKOPS_DIR` if it is elsewhere.

### Worlds generated in advance

`just pregen my-pack` makes a new world and lets Distant Horizons generate the area around its spawn point, on a server of its own. The pack needs Distant Horizons. The finished world is in `worlds/my-pack/<name>/`, which Git ignores: copy that folder into `saves/` of the game, or use it as the `world/` of a server. Its `pregen.json` records the settings, the area and the mods. Play it with the same version of Distant Horizons.

The same world is also in `worlds/my-pack/<name>.zip`, to share it or to keep it: unzip that file in `saves/`. `just zip-world my-pack <name>` makes the file for a world that has none. It refuses while a game has the world open, and never replaces a file.

| Option | Default | |
|---|---|---|
| `--name` | `pregen` | The folder of the world |
| `--seed` | Random | A number or text |
| `--world-type` | `normal` | `large_biomes`, `amplified`, `flat`, or the ID of one that a mod adds |
| `--biome` | All | One biome for the whole overworld, such as `desert` or `some_mod:some_biome` |
| `--no-structures` | With them | No villages, mineshafts and so on |
| `--radius` | 128 | In chunks, 32 or more. The area is a square |
| `--dimension` | `minecraft:overworld` | Can be repeated, for example with `minecraft:the_nether` |
| `--no-zip` | With it | Only the folder. This takes about half the disk space |

```bash
just pregen my-pack --name peaks --radius 64 --seed 42 --world-type amplified --biome snowy_slopes --no-structures
```

`--biome` goes with the types `normal`, `large_biomes` and `amplified`, and adds a small data pack to the world. The command stops when the pack makes another kind of world than you asked for. Without `--world-type` and `--no-structures`, the pack's own `server.properties` decides.

Agents have a command for it: `/pregen my-pack 128`.

To continue after Ctrl-C or a failure, run the same command again. A world keeps the settings that it was started with. The unfinished world is in `.run/my-pack/pregen/<name>/`, and `just clean` does not delete it. The command stops by itself when less than 3 GB of disk space is left.

A radius of 128 took 25 minutes and 1 GB with `lunarshore`, and the zip file is nearly as large again. A radius of 256 takes about four times as much. Other packs differ. Do it after the last change to the mods that make terrain: later changes leave visible borders.

The world is only called complete when every chunk is finished and has distant terrain. Distant Horizons reports success too early, and with the settings of most packs it saves no chunks. The command changes those settings on its own server only, and turns off Turbo for Distant Horizons there, which would also keep chunks from being saved.

### Public pages

The pack pages are at <https://rigerc.github.io/pakku-space/>. A push to `main` that changes a pack or the page generator builds and publishes them again, with `.github/workflows/site.yml`. To publish without such a change, start the "Site" workflow by hand: `gh workflow run site.yml`.

`site/` is not in Git: `just sites` writes it for you to look at before you push. The workflow uses `--require-meta`, so when Modrinth cannot be reached it fails and the published pages stay as they are.

The site shows the mods, the config file paths and the visible quests of every pack without `"listed": false` in its `site.json`.

### Let an agent play

Ask an agent, for example: "Launch my-pack and show me the title screen." It runs `just prepare my-pack` and then uses [headlessmc-mcp](https://github.com/headlesshq/headlessmc-mcp), which launches the game, reads its screens, clicks, types and takes screenshots. The commands here only do what headlessmc-mcp is bad at, such as exporting, testing and comparing.

- The game opens in a normal window. It needs the login of `bin/hmc account login` to be drawn, but plays in offline mode.
- It ends when the agent's session ends.
- To find out which mod is slow, ask for example: "Profile my-pack's client with spark in this village." It adds `--spark` to `just prepare`, records a profile while the game runs, and shows the time per mod with `just spark-report my-pack`. The profile stays on your computer: `--spark` also blocks spark's uploads.
- To fix clashing keys, ask for example: "Fix the keybinds of my-pack." It asks you to approve the design and the final changes, and draws the planned keys with `just keymap my-pack`. The pack needs the Default Options mod.
- Agents may not install versions or change profiles, and have to ask before they join a server.
- This works in Claude Code and OpenCode. The settings for Codex and Pi are included but not tested.

The server of `just prepare --server`, or the client of `just prepare --packops`, is also the MCP server `packops`, at `http://127.0.0.1:8766/mcp`. It only answers while that game runs, so an agent that was started earlier may have to reconnect. If the port is taken, `just prepare` uses another one and says so; `bin/packops <slug>` always finds the right server. `PACKOPS_PORT` changes the port of the server, but not the address agents use, which is in `.agnostic-ai/mcps/packops.yaml`.

### Disk space

Test servers, logs and reports are kept in `.run/`, `.cache/` and `.perf/`, which Git ignores. A test that passes deletes its server and client again, and keeps the logs. After a failure they stay, to look into.

`just clean` finds the rest: Pakku's copies of the exports, exports of older versions, the folders of tests and profiles, the world of the client profile, and the downloads of packs that are no longer in Git. It never touches your worlds, quest edits, keys, measurements, login or shared downloads. It names what only you can judge, such as `.pakku/shelf`, where `just check` puts files that are not in the lock file.

Git worktrees share the CurseForge key, the login, the downloads and the installed games of the main checkout. Their packs and test folders are their own, and go when you remove the worktree.

### Prism Launcher

`just client` is quickest while you edit a pack. Use Prism to get what players get, with your own account and worlds:

```bash
just prism my-pack
just prism-launch my-pack
```

`just prism` runs `just check` and writes the exported files into the pack's instance, or makes one. It opens no window, and Prism can stay open, but the game must be closed. With `--dry-run` it only lists what would change in the instance.

An update compares each file with the last sync:

| Changed by | Result |
|---|---|
| Only you | Yours stays |
| Only the pack | Updated |
| Both | The pack's version wins. Yours goes to `.run/<slug>/prism-backup/` and is listed |

Mods that you switched off or deleted stay so. Worlds, `options.txt` and mods you added are left alone. When mods change, the backup also gets a copy of your worlds, if the file system can do that without using space, such as Btrfs. The last three backups are kept.

To try the pack's own version of a file you changed: `just prism my-pack --reset config/some-file.toml`. A folder works too. The first sync of an instance that you imported in Prism uses Prism's record of that import.

Prism is found on the `PATH` or as `~/Applications/PrismLauncher*.AppImage`. Set `PRISM_BIN` to use another command, and `PRISM_DIR` if its data is not in `~/.local/share/PrismLauncher`.

Both commands put the memory and Java options from `client_jvm_args.txt` in the instance's settings, and replace what you set there. If `just prism-launch` has to change them while Prism is open, it asks you to close Prism first. The play button in Prism uses the options that are in the instance at that moment.

## Agent setup

Agentic workspace configured with [agnostic-ai](https://agnostic-ai.org/):

- Targets: Codex, OpenCode, Pi, Claude Code
- Shared instructions: edit `.agnostic-ai/AGNOSTIC_AI.md` and `.agnostic-ai/`, then run `agnostic-ai sync`
- Built-ins: `autosync` (sync on session start) and `handoff`
- T3 actions: `t3.json` includes worktree setup (`agnostic-ai packs update` then `agnostic-ai sync --keep-edits --quiet`). T3 Code runs it only after you import that action: without it, agents in new worktrees have no instructions, hooks, permissions or MCP servers
- Workflow rule: `agnostic-ai-workflow` (from agent-pack) tells agents to edit sources, never generated files, and run sync
- Guardrails: `agnostic-ai install-hook` adds the pre-commit check. `.github/workflows/check.yml` runs `just lint` and the same check on GitHub
- Shared specs: installed from the [agent-pack](https://github.com/rigerc/agent-pack) pack (skills, agents, rules, hooks, commands, Claude permissions). Pull its latest version with `agnostic-ai packs update --latest && agnostic-ai sync` (T3 action "Update agent pack"). Override one spec for this project by adding a spec with the same name under `.agnostic-ai/`.
- Project files: `.agnostic-ai/AGNOSTIC_AI.md` (project instructions) and `.agnostic-ai/overlays/` (Claude settings overlay and hook-event order)

Generated tool files are gitignored; the installed packs in `.agnostic-ai/packs/` are committed. Run `agnostic-ai packs update && agnostic-ai sync` after cloning. Import the actions from `t3.json` in T3 Code's actions menu once per project, and trust the generated Codex hooks in `/hooks`.
