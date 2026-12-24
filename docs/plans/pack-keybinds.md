# Plan: fix a pack's keybinds with Packops

Status: approved on 2026-12-25. Steps 1 and 3, the scripts and the skill, are built. Step 2, the dry pass, was skipped, so nothing was tried with a running game yet: the keymap page was only tried with simulated answers from Packops. Step 4 is the first real use. Extends [`headlessmc-mcp.md`](headlessmc-mcp.md) and follows the shape of [`questline-authoring-skill.md`](questline-authoring-skill.md).

## Goal

A new player of a pack starts with keys that do not clash, and existing keys only move for a reason. An agent does the work with the `packops_keybinds_*` tools in a disposable client; the user approves the design and the final change to the pack.

The result is one reviewed file, `packs/<slug>/config/defaultoptions/keybindings.txt`, which the Default Options mod applies. Before it changes, the user sees the planned keys on a drawn keyboard, in an HTML file.

## What is there already

Packops has the hard part, and its guide `packops-keybinds` describes the order of work:

| Tool | Does |
|---|---|
| `packops_keybinds_conflicts`, `_list` | Find clashes and mappings |
| `packops_keybinds_plan` | Proposes keys, changes nothing |
| `packops_keybinds_apply` | Sets keys in the running game, with undo |
| `packops_keybinds_export` | Writes them to the defaults file in the game's folder |

They exist only on a client, so `just prepare <slug> --server` is no use here. `just prepare <slug> --packops` is.

## State of the packs

Counted in the shipped files. A shared key is not always a clash: only the running game can tell.

| Pack | Shipped keys in | Mappings | Unbound | Keys with several mappings | Ready |
|---|---|---|---|---|---|
| LunarShore | Default Options | 262 | 54 | 36 keys, 137 mappings | Yes |
| Neomized Horizons | Default Options | 139 | 40 | 20 keys, 46 mappings | Yes |
| NeoFrontier | `.pakku/overrides/options.txt` | 223 | 111 | 22 keys, 73 mappings | No, see change 4 |
| Trial A | Nothing | 0 | | | Not needed |

LunarShore's last client test, from before its latest mod update, had 324 mappings. All 262 shipped keys arrived unchanged, and 62 mappings had no shipped key.

## What is missing

| Gap | Effect | Fix |
|---|---|---|
| Default Options skips every mapping that `options.txt` already has, and the prepared client keeps its `options.txt` | A second session starts from old keys, not from the pack's | `--fresh-keys` |
| The accepted shares are in `.run/`, which is not in git | The next session, or another worktree, asks the user everything again | Keep them in the pack |
| `just prepare` puts the pack's file back over an exported one | An export that was not copied is lost | A rule in the skill: copy before preparing again |
| The planned keys exist only as JSON and tables | Hard to judge a layout of 300 actions, or to try it in the game | `just keymap` |
| Nothing checks what a new player gets | A dropped modifier, or another mod that sets keys, goes unnoticed | A note in `just test` |
| `bin/packops` without a game suggests only `--server` | Agents start the wrong side | Mention `--packops` too |

## Changes

### 1. Scripts

New module `scripts/packtools/keybinds.py`, with small hooks in `prepare.py`, `levels.py`, `perf.py`, `cli.py` and the `justfile`.

**`just prepare <slug> --packops [--fresh-keys]`**

- Links the game's `config/packops/keybinds.json` to `packs/<slug>/keybind-shares.json`. Packops only reads that file, so one copy is enough and `git diff` shows every new share. The pack root is not exported, as with `site-names.json`.
- `--fresh-keys` removes the `key_` lines from the prepared client's `options.txt`, so that Default Options applies the pack's keys as for a new player. It saves the old file in `.run/<slug>/keys/` first. Worlds and other options stay.
- `--fresh-keys` refuses a pack without Default Options, because it would show the mods' keys instead of the pack's.

**`just test <slug>`**

- After the client test, compares the game's `options.txt` with the shipped keys. It lists those that did not arrive, and counts mappings without a shipped key. These are notes, not failures.

**`just keymap <slug>`**

Writes `.run/<slug>/keys/keymap.html`: the planned keys, next to the ones the pack has now.

- **Source:** the running client, through `packops_keybinds_list` and `packops_keybinds_conflicts` with `include_explained: true`. The plan is applied there first, so the page shows what the game really has. `default_key` in the list is the key from before, because Default Options makes the pack's keys the defaults at launch. The page needs no agent to write it, so it cannot differ from the game.
- **Hidden keys:** `keybind-shares.json` gets a second field, `"hidden": {"key.keyboard.m": "Forgematica"}`. Packops reads only `shares` and ignores it. The page marks these keys, and the next session uses them as `avoid_keys` again.
- **One file:** styles, script and data are inside it, with nothing loaded from the internet, so it opens with a double click. The template is `templates/keymap.html`. Names from mods are escaped.
- **Not public:** it is a review page in `.run/`, not part of the pack's site.

What the page shows:

| Part | Content |
|---|---|
| Summary | Pack, date, clashes before and after, how many actions moved, were unbound or are new |
| Keyboard and mouse | Every key with its number of actions. Colour and a sign mark each key as changed, clash, accepted share, hidden or free |
| Layer switch | Plain, Ctrl, Shift and Alt, because a combination is not on the same layer as its key |
| Selected key | Its actions with mod, old key, and the reason of an accepted share |
| Changes | A table with action, mod, old key and new key. This is what gate B approves |
| Everything else | All actions, with search, and filters for the mod, changes, clashes, unbound actions and actions without a shipped key |

Before and after can be switched on the same keyboard. The keys stand in their US positions, because Minecraft names them that way, with the label that the game gives them on the user's own layout.

There is no `keys-pull` command. Quests need one because they are many files that can be edited on both sides; this is one file, and copying it and reading `git diff` does the same.

### 2. Skill

`.agnostic-ai/skills/pack-keybinds/SKILL.md`, with the workflow below. It points to Packops's own guide (`bin/packops <slug> --skill packops-keybinds`) for the arguments, and holds only what is specific to this repo.

### 3. Agent configuration and docs

- `AGNOSTIC_AI.md` and `README.md`: the new option, `just keymap` and the skill.
- `settings/minecraft-testing.yaml`: allow `just keymap:*`. It only reads the game and writes in `.run/`.
- `mcps/packops.yaml`: say that the keybind tools need `--packops`, not the server.
- `game-client` skill: point to `pack-keybinds` for keys.
- Then `agnostic-ai sync`.

### 4. NeoFrontier: move to Default Options

It ships a complete `options.txt`, so `packops_keybinds_export` would write a file that nothing applies, and `just prepare` would reset the client's keys every time. A pack update can also overwrite the options of existing players.

1. Add the mod: `bin/pakku neofrontier add default-options`.
2. Move the 223 `key_` lines to `config/defaultoptions/keybindings.txt` and the rest to `config/defaultoptions/options.txt`. The line format is the same.
3. Remove `.pakku/overrides/options.txt`, run `just check` and `just test`, and see that all keys arrive.

This is a commit of its own, before any key changes.

## The workflow

Two approvals. Changes in the prepared client need none, because it is a disposable copy. Opening its window does.

- **Gate A, design:** the shares, what to unbind, which actions matter most.
- **Gate B, ship:** the keymap page and the final list of changes, before the pack's file changes.

### 1. Start

1. Check that the pack has Default Options and that no other game or Packops server runs.
2. `just prepare <slug> --packops --fresh-keys`. Leave out `--fresh-keys` only to continue unfinished work.
3. `launch_client` with `headless: false` and `offline: true`. The title screen is enough.
4. `packops_status`: the game's path must be this checkout's `.run/<slug>/mcp-client`.

### 2. Look

1. `packops_keybinds_conflicts`, and `packops_keybinds_list` with `state: "unshipped"` for what recent mods added. Save the counts for the report.
2. Find the keys that Packops cannot see, and collect them as `avoid_keys`, saved under `hidden` in `keybind-shares.json`. Search the pack's `config/` for `hotkey`, `keybind` and `keys`. Known cases:

| Mod | Packs | Takes |
|---|---|---|
| Forgematica | LunarShore, Neomized Horizons | `M` alone and as a prefix, and more in `litematica.json`. Neomized Horizons also has Xaero's map on `M` |
| Construction Wands | LunarShore | Left Control (`OptKey = 341`) |
| Fzzy Config | LunarShore, NeoFrontier | Keys in its own screens only, so harmless |

3. LunarShore also has AxonOS Keybinds, which can apply its own `defaults.json`. The pack ships none. Keep it that way: two mods setting default keys would fight.

### 3. Decide what is a clash

Go through the shared keys, busiest first. Each pair becomes one of:

| Verdict | When | Action |
|---|---|---|
| Harmless | Never active together, for example JEI in a screen and a gadget in the world, or an addon on its base mod's key | A share, with the reason |
| Rare | Debug, config screens, cosmetic toggles | Unbind |
| Real | Both can act at once | Move one |
| Unsure | The names and the mod's code do not settle it | Treat as a clash, or ask |

### 4. Gate A

Show the user one table each for shares, unbinds and priorities, with what could not be confirmed. Then write the shares to `packs/<slug>/keybind-shares.json`. Prefer exact names: a broad pattern also hides future clashes.

### 5. Plan and apply

1. Unbind with `packops_keybinds_apply`: a dry run, then for real with the last `revision`.
2. `packops_keybinds_plan` with `scope: "clashing"`, the priorities and `avoid_keys`. Then `scope: "unshipped"` for the new mods. Use `scope: "all"` only when the user asks for a redesign: on a pack with 330 mappings it moved 162 of them.
3. Read `summary`, `unplaced` and `modifier_warnings`. If too much moves, go back to step 3 instead of accepting it.
4. Apply the plan, and keep the `previous` list of each apply. Leave vanilla keys alone unless asked.
5. `just keymap <slug>`, and give the user the file. Run it again after every adjustment.

### 6. Try it

With the keymap page open, the user tries the moved keys and the busiest shares in a world. Only this proves a share, and only this finds hidden hotkeys. If they do not want to, the report calls the shares untested.

### 7. Gate B and ship

1. `packops_keybinds_export` as a dry run. Show `changed`, `added`, `removed`, `clashes_in_file` and `not_exported`, with a fresh keymap page. Name every difference between the two: the page shows all keys in the game, the export only those that ship.
2. `include_unshipped: true` only after checking the list: a mapping from a test mod must not get into the pack. `drop_stale: true` only for mods that are really gone.
3. After the yes, export for real and copy the file from `.run/<slug>/mcp-client/config/defaultoptions/` to the pack.
4. `git diff` must show exactly the lines that the export listed. Anything else means the pack changed meanwhile: do not overwrite it.
5. Stop the client.

### 8. Check

1. `just check <slug>`.
2. `just test <slug> --only client`, which starts as a new player: every shipped key has to arrive.
3. Changelog: existing players keep their keys. "Reset Keys" in the controls menu gives them the new ones, and also resets their own changes.

**Report:** clashes before and after, moved, unbound, shares recorded, what stays unconfirmed or untested. Do not commit unless asked.

### After adding or updating mods

The short version: steps 1 and 2, then `scope: "unshipped"`, gate B and the check. The saved shares still apply, and `shares_file.unmatched` shows the ones that no longer match a mapping.

## Order and proof

| Step | Done when |
|---|---|
| 1. Scripts with tests | `just lint` passes. Tests cover the link, `--fresh-keys` with and without Default Options, the notes of `just test`, and the keymap page: a moved, unbound, shared, hidden and clashing key, a combination, and a mod name with HTML in it |
| 2. Dry pass on LunarShore, by hand | The client answers `packops_keybinds_conflicts`, a second `prepare --fresh-keys` shows the pack's keys again, and the shares survive it. `just keymap` opens without a network, and its counts match `packops_keybinds_conflicts` |
| 3. Skill and configuration | `agnostic-ai sync --check` passes, and every command and tool named in the skill was run |
| 4. LunarShore for real | Both gates passed, no unexplained clash is left in `clashes_in_file`, and all keys arrive in `just test` |
| 5. Neomized Horizons | The same. Start with `M` |
| 6. NeoFrontier | Moved to Default Options, then the same |

Each pack gets its own commit or pull request. The scripts and the skill come first.

## Decided

- NeoFrontier gets Default Options. Without it the tools cannot ship keys there.
- The shares are kept in `packs/<slug>/keybind-shares.json`. They are decisions about the pack, and Packops's own folder must stay out of it.
- Which actions matter most is asked per pack, at gate A.

## Not checked yet

- No client was started for this plan, so the real number of clashes is unknown.
- Whether HeadlessMC's control mod adds mappings of its own. Step 2 shows it.
- `just prepare` will warn that Packops's source is newer than its jar. For this work the jar is current: the keybind code last changed before it was built.
