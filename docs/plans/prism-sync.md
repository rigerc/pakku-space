# Plan: sync packs straight into Prism

Status: proposed on 2026-12-27. Steps 1 to 4 and 6 are done, tried on a copy of the LunarShore instance. Step 7 is done too: the synced LunarShore instance starts. Step 5 (`prism-pull`) is open.

## Goal

`just prism <slug>` updates the instance in Prism by itself: no dialogs, no lost settings, for every pack. Config changes made while playing can go back to the pack with one command.

## What is wrong now

`just prism` hands an `.mrpack` to Prism's importer. In Prism 12.0.0 that means:

| Problem | Cause |
|---|---|
| Three dialogs per update | The import window, "Update existing instance", and a warning about mods that are not from Modrinth. LunarShore bundles 23 of those. Prism has no option to skip them |
| Your settings are lost | Prism deletes every file from the pack's last `overrides` and writes the new ones, [also when only you changed them](https://github.com/PrismLauncher/PrismLauncher/blob/12.0.0/launcher/modplatform/modrinth/ModrinthInstanceCreationTask.cpp) |
| CurseForge-only packs are refused | The command needs a Modrinth export. `neomized-horizons` has none |
| Java options arrive late | Only `just prism-launch` sets them, not the import |
| Changes go one way | The README says to copy config changes into the pack by hand first |

Measured on LunarShore, comparing the last import, the current export and the instance:

| Files | Changed by | Prism's importer | This plan |
|---|---|---|---|
| 837 | nobody | rewrites the configs | leaves them |
| 40 | only the instance, all configs | **replaces them** | keeps them |
| 39 | only the pack | applies | applies |
| 3 | both; the pack removed them | deletes them | deletes them, with a backup |

Of the 43 configs that changed in the instance, 11 differ only in order, comments or spacing.

## Design

packtools writes the files itself and remembers what it wrote. For each file it compares three versions: the last sync, the new export, and the instance.

| Pack | Instance | Result |
|---|---|---|
| same | changed | keep the instance's |
| changed | same | take the pack's |
| changed | changed | take the pack's, back up the instance's, and list it |

Exceptions and details:

- **Mods you disabled or deleted** stay that way when the pack updates them, and are listed. The new jar replaces the old one as `.disabled`.
- **Files the pack never shipped** are not touched: worlds, `options.txt`, your own mods and shaders. Your own mods are listed, as they can clash with the pack's.
- **The memory of the last sync** is `.packtools-sync.json` in the instance: path, hash and project of each file. It is written last, so an interrupted sync is repaired by running it again.
- **Backups** go to `.run/<slug>/prism-backup/<time>/`. If mods change, worlds are copied too, but only where the file system can do that without using space (btrfs here). The last three are kept.
- **Minecraft and loader versions** are set in `mmc-pack.json`, and Java options in `instance.cfg`, in the same run.
- **A running game** in that instance stops the sync. An open Prism should not: its source reads both files again at each launch. Step 4 showed that changes made while Prism is open survive, but not a launch, as the copy had no login. So `just prism` works while Prism is open, and `just prism-launch` still asks to close it if the Java options differ.
- **The checks stay:** the pack must pass `just check` first, and the exported archive is the source, so Prism gets what players get.

### Commands

| Command | Does |
|---|---|
| `just prism <slug>` | Check, export and sync. Makes the instance the first time |
| `just prism <slug> --dry-run` | Only list what would change |
| `just prism <slug> --reset <path>` | Take the pack's version of a file you changed |
| `just prism-pull <slug>` | List the configs you changed, without those that differ only in formatting |
| `just prism-pull <slug> <path>...` | Copy these into the pack, to where the pack keeps them. Then run `just check`, which also looks for secrets |
| `just prism-launch <slug>` | As now, and says so if the pack changed since the last sync |

`prism-pull` never copies everything: most changes are written by the mods themselves, and this repository is public.

### Instances that exist already

The first sync starts from Prism's own record in `mrpack/`, plus `.run/<slug>/prism/<slug>.mrpack` if that is the archive it was made from. LunarShore has both. Without them, the pack's version wins and every replaced file is backed up.

The sync keeps `mrpack/` up to date, so importing by hand in Prism still works.

## Steps

1. **Share the file list.** Split `_install_client` in `instance.py` into "which files does a client get" and "place them", for both platforms. `just client` and `just test` keep working the same.
2. **Compare.** New `prism_sync.py`: a function without side effects that turns the three versions into a list of actions. Add `--dry-run`. Test every row above, disabled mods, and existing instances.
3. **Apply.** Write, back up, set versions and Java options, make new instances. Remove the import from `prism.py`.
4. **Try it on a copy** of the LunarShore instance, with `PRISM_DIR` on a scratch folder. Expect 40 kept, 39 applied, 3 backed up. A second run must change nothing. Then launch it with Prism open and closed.
5. **`prism-pull`**, and the note in `prism-launch`.
6. **Documents:** README, `AGNOSTIC_AI.md` and the questline skill, which say that `just prism` opens a window. Then `agnostic-ai sync` and `just lint`.
7. **The real instance**, after a dry run that the user has seen.

Steps 1 to 4 solve the daily problem. Step 5 can follow separately.

## Not chosen

- **Links from the instance to the pack folder:** always up to date, but the game would write into a public repository, and server-only mods would load.
- **Syncing when you press Play in Prism**, with its pre-launch command: it could start a half-edited pack, or wait for a full export. It is easy to add later.
- **Clicking through Prism's dialogs automatically:** still loses the settings, and breaks with Prism updates.

## Limits

- New default keys reach only new instances: the Default Options mod does not change an existing `options.txt`. The sync says so when that file changed.
- It depends on Prism's instance files, which are not an official interface. Step 4 is the test to repeat after a big Prism update.
