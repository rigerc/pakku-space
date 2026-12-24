# Plan: questline-authoring skill

> Questy was renamed to Packops on 2026-12-24. This plan keeps the old names; `bin/questy` is now `bin/packops`.

Status: built. Last updated 2026-12-24. Steps 1 to 5 are done; step 6, the first real use, is open.

Changed while building:

- `just inspect-stop <slug>` was added. An agent's tool kills the background task outright, which stops the server without saving.
- A restart combines the session's edits with the pack's current quests, instead of keeping the whole old folder.
- `just quests-pull` makes the patch against the pack as it is now, and names files that both sides changed.
- Ember's Questing was tried on LunarShore, and its restart on the throwaway pack, because another session was using LunarShore.
- Questy does not reformat quest files: a changed title is a one-line patch.

## Goal

A skill in `.agnostic-ai/skills/questline-authoring/` that takes a questline from idea to reviewed files in `packs/<slug>/config/`. It edits a disposable server through Questy and covers every quest mod that Questy supports.

It is based on the skill of the same name in `~/.t3/projects/polymerium`. The gates, brief and design rules carry over. The commands and paths do not, because that repo has its own `packtool quest-server`.

## Quest mods

| Mod | In Questy | In the skill | Packs here |
|---|---|---|---|
| Ember's Questing 1.12.0+ | `eq_*` tools | Yes | LunarShore: 3 chapters, 96 quests |
| Boundless 12.2+ | Pack, quest and validation tools | Yes | None |
| FTB Quests | Planned, nothing built | Says "not supported yet" and stops. Add it when Questy has the tools | None |

The skill finds the mod in `pakku-lock.json` and confirms it with `questy_status`:

- **One supported mod:** use it without asking.
- **Both:** ask which one, unless the user named it. Pass it as `target` to the generation tools.
- **None:** stop. Never add a quest mod without permission.

Questy only runs on Minecraft 1.21.1 with NeoForge, so other packs stop here too.

## What is missing in the scripts

`just inspect` and `bin/questy` were made for reading. Four gaps matter once an agent writes quests:

| Gap | Effect | Source |
|---|---|---|
| Every `just inspect` start extracts the server pack over the old folder and removes only `mods/` | Edited quests go back to the pack's version, new ones stay, and quests deleted from the pack come back | `instance.py`, `prepare` and `install_server` |
| Nothing compares the session with the pack | Edits have to be copied by hand | `perf.py`, `inspect` |
| Questy's config is rewritten with only `[mcp]` | Boundless tools have no `packId` to work on | `questy.py`, `configure` |
| `bin/questy` cuts errors at 2000 characters, shows no schemas and cannot read Questy's guides | Refusals of a large batch are lost, and the agent has to guess arguments | `questy.py`, `Client.end`; `perf.py`, `call_tool` |

## Changes

### 1. Scripts

New module `scripts/packtools/quests.py`, with small hooks in `perf.py`, `questy.py`, `cli.py` and the `justfile`. `perf.py` and `cli.py` have uncommitted changes from other work, so keep the edits there small.

**`just inspect <slug> [--questpack ID] [--fresh-quests]`**

- Keeps a copy of the pack's quests in `.run/<slug>/quests/baseline/`.
- No edits since the last start: the session gets the pack's current quests, and stale files go.
- Edits present: they are kept, and the output says so. `--fresh-quests` saves them as a patch and then starts clean.
- Boundless: writes `packId`. It takes the only questpack in the pack. With none or several, `--questpack` is required.
- Turns the server watchdog off, because Questy's scans can hold the server thread for long.

**`just quests-pull <slug>`**

- Works while the server runs or after it stopped.
- Writes `.run/<slug>/quests/pulls/<time>/changes.patch` and `pull.json` with the added, changed and deleted files.
- Warns when the pack's quests changed since the session started.
- Prints the `git apply --check` and `git apply` commands. It never writes to `packs/`.
- Leaves out what Ember's Questing makes itself: `pack/`, `previews/` and `problems.txt`.

**`bin/questy <slug>`**

- `<tool> @file.json` reads the arguments from a file.
- `--schema <tool>` prints a tool's schema, and `--skill <name>` prints a guide from the running Questy.
- Errors are printed in full.

### 2. Skill

```
.agnostic-ai/skills/questline-authoring/
  SKILL.md
  references/embers-questing.md
  references/boundless.md
```

`SKILL.md` holds what both mods share:

1. **Find the quest mod**, as above.
2. **Connect.** Run `just inspect <slug>` as a background task of the agent's own tool, never with `nohup` or `&`. Check `server_type: dedicated` and the paths in `questy_status`.
3. **Look.** Read existing quests for tone, IDs and reward sizes. Trace progression from this pack's recipes and advancements.
4. **Brief and design.** Gate A: the user approves before any quest is written. Saved in `docs/questlines/<slug>-<questline>.md`.
5. **Write.** Dry run, read refusals and problems, then write in batches.
6. **Validate** with the mod's own checks, and report old problems separately.
7. **Deliver.** `just quests-pull`, show the changes, and gate B: the user approves before `git apply`. Then `just check <slug>` and stop the server. No commit unless asked.

The references hold only what differs per mod:

- **Ember's Questing:** paths, `eq_*` tools, which tools write by default, and lost player progress. It points to Questy's `questy-embers` guide for the file format.
- **Boundless:** paths, tools, dry-run defaults, `packId`, reloads that wait for a player, and the quest format with the shapes Boundless silently ignores. Questy's `questy-workflow` guide covers the format only briefly.

Left out from the Polymerium skill:

- **`questy.py`:** `bin/questy` replaces its calls, and Questy's own validators replace its `lint`.
- **Editing in the user's client:** Questy may not be in a pack here. Layout, claiming and rewards are reported as untested until the user has looked, for example after `just prism <slug>`.

### 3. Agent configuration and docs

- Allow `just quests-pull:*` in `.agnostic-ai/settings/minecraft-testing.yaml`.
- Add the new commands and the skill to `.agnostic-ai/AGNOSTIC_AI.md` and `README.md`.
- Run `agnostic-ai sync --plan`, `agnostic-ai sync` and `agnostic-ai sync --check`.

## Order and proof

| Step | Done when |
|---|---|
| 1. Try the existing `just inspect` on LunarShore, which has never been run there | `questy_status` and `eq_validate` answer, and the existing problems are noted |
| 2. Scripts with tests | `just lint` passes. Tests cover kept edits, a fresh start, deletions, a changed pack, and choosing the questpack |
| 3. Ember's Questing on LunarShore | A test quest survives a restart, shows up alone in the patch, and `git apply --check` accepts it. The test quest is then discarded |
| 4. Boundless on a throwaway pack | The same, starting from an empty questpack. The pack is then deleted |
| 5. Skill and configuration | `agnostic-ai sync --check` passes, and every command and tool named in the skill has been run or found in `tools/list` |
| 6. First real use | A small questline request from the owner goes through both gates |

## Risks

- **Memory:** a LunarShore server took about 12 GB in a profile run. It cannot run next to another test or profile, so check for one first.
- **Questy build:** some Questy source files are newer than its jar, so `just inspect` will warn. Rebuilding happens in the Questy project and needs the owner's yes.
- **Long sessions:** an agent's background task can hit a time limit and stop the server. Written quests survive because step 2 keeps edits.
- **Parallel exports:** `just inspect` and `just check` on the same pack at the same moment can break each other, because both write the same archives.
