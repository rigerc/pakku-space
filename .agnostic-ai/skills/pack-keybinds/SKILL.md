---
name: pack-keybinds
description: Find and fix key conflicts in the Minecraft modpacks in packs/, and ship the result as the pack's default keys, with the Packops keybind tools on a disposable client. Use whenever the user mentions keybinds, hotkeys, controls, a keymap, clashing or red keys, or default keys of a pack, even if they only say "R does two things", and after adding mods whose keys may clash. Not for quests, for changing options other than keys, or for the user's own keys in their own launcher.
---

# Pack keybinds

Give a pack default keys that do not clash. Packops is a mod: its tools read and set the keys of a running
client. That client is a disposable copy in `.run/`. The result is one file in the pack,
`config/defaultoptions/keybindings.txt`, which the Default Options mod gives to new players.

**Done when** the user approved the design and the final changes, the file is in the pack,
`just check <slug>` passes and `just test <slug> --only client` says that every shipped key arrived. Never
commit unless asked.

## Can this pack do it?

```sh
grep -oE '"(defaultoptions|axonos_keybinds)-[^"]*\.jar"' packs/<slug>/pakku-lock.json | sort -u
```

- **No `defaultoptions`:** nothing would give players the keys. Say so and stop. Never add the mod without
  permission. If the pack ships `.pakku/overrides/options.txt`, its keys have to move from there first.
- **`axonos_keybinds`:** it can apply a `defaults.json` of its own. Do not ship one: two mods would then set
  default keys.
- Packops only runs on Minecraft 1.21.1 with NeoForge.

## Approval gates

Ask, and wait for a clear yes. One yes does not cover the other.

- **A. Design.** The shares, what to unbind, and which actions matter most.
- **B. Ship.** The keymap page and the list of changes, before the pack's file changes.

Launching the client opens a window on the user's desktop, so ask for that too unless they already did.
`packops_keybinds_apply` and `packops_keybinds_export` change only the disposable copy. They need no approval
of their own, whatever Packops's guide says about a user's own game.

## 1. Start

```sh
just prepare <slug> --packops --fresh-keys
```

- `--fresh-keys` starts from the pack's keys, as a new player does. Leave it out only to go on with unfinished
  work: without it the client keeps the keys of the last session.
- **Never prepare again between an export and copying it to the pack.** Preparing puts the pack's old file back.
- Only one game with Packops can run. If it refuses, tell the user; never stop a game you did not start.

Launch with the `headlessmc` tool
`launch_client {"profile": "<slug>", "headless": false, "offline": true}`. The title screen is enough. Then:

```sh
bin/packops <slug> packops_status                 # its paths must be in this checkout's .run/<slug>/mcp-client
bin/packops <slug> --skill packops-keybinds       # Packops's own guide to these tools: read it
bin/packops <slug> --schema <tool>                # arguments; they win over anything written here
bin/packops <slug> <tool> @file.json              # for long arguments; keep the file in your scratch folder
```

The `packops` MCP tools do the same, but reach whichever game has port 8766.

## 2. Look

1. `packops_keybinds_conflicts`: note the counts for the report. `packops_keybinds_list` with
   `state: "unshipped"` shows what recent mods added. Lists come in pages: check `truncated`.
2. **Find the keys Packops cannot see:** those that a mod reads itself or keeps in its own config. Search
   `packs/<slug>/config/` for `hotkey`, `keybind` and `keys`. Known ones:

   | Mod | Takes |
   |---|---|
   | Forgematica | `M`, alone and as a prefix, and more in `litematica.json` |
   | Construction Wands | `OptKey` in `constructionwand-client.toml`; 341 is Left Control |
   | Fzzy Config | Keys in its own screens only: harmless |

## 3. Decide

Go through the shared keys, busiest first. Each pair is one of:

| Verdict | When | Do |
|---|---|---|
| Harmless | Never active together (a screen and the world, two held items), or an addon on its base mod's key | Record a share with the reason |
| Rare | Debug, config screens, cosmetic toggles | Unbind |
| Real | Both can act at once | Move one |
| Unsure | Neither the names nor the mod's code settle it | Treat it as a clash, or ask |

Never call a clash harmless to get a clean report.

**Gate A.** Show a table each for shares, unbinds and priorities, and say what you could not confirm. Ask which
mods and actions the user plays with most. After the yes, write `packs/<slug>/keybind-shares.json`:

```json
{
  "shares": [
    {"actions": ["key.jei.showRecipe"], "with": ["key.buildinggadgets2.range"],
     "reason": "JEI works only in screens, the gadgets only in the world"}
  ],
  "hidden": {"key.keyboard.m": "Forgematica"}
}
```

- Packops reads `shares` from this file directly, through a link. Without `shares` it is an error, so write an
  empty list if there are none. Keep the entries that are there.
- Use exact names. A broad pattern also hides future clashes.
- `hidden` is for the keys of step 2. Packops ignores it; the keymap page shows it, and later sessions need it.

## 4. Plan and apply

1. **Unbind** with `packops_keybinds_apply` and `"key": "unbound"`: `dry_run` first, then for real with
   `expected_revision`.
2. **Plan** with `packops_keybinds_plan`, `scope: "clashing"`, the user's `priority` list, and as `avoid_keys`
   every key under `hidden`. Use `scope: "unshipped"` for keys of new mods. Use `scope: "all"` only when the user
   asks for a new layout: it once moved 162 of 330 actions.
3. **Read** `summary`, `unplaced` and `modifier_warnings`. If much more moves than the clashes explain, go back
   to step 3.
4. **Apply** the plan and keep the `previous` list of every apply: `undo` takes back only the last one. Leave
   vanilla keys alone unless asked.
5. **Draw it:** `just keymap <slug>` writes `.run/<slug>/keys/keymap.html` from the running client. Give the user
   the file. Run it again after every change.

## 5. Try

Ask the user to try the moved keys and the busiest shares in a world, with the page open. Only this proves a
share, and only this finds hidden keys. What nobody tried stays **untested**: say so.

A key that the user changes in the controls menu is not exported by itself. Name it in `include`.

## 6. Ship

1. `packops_keybinds_export` as a dry run. Look at `changed`, `added`, `removed`, `clashes_in_file`,
   `not_exported` and `warnings`.
   - `include_unshipped: true` also adds actions without a line. Check each one's mod first: actions of test
     mods, such as HeadlessMC's, must not get into a pack.
   - `drop_stale: true` removes lines without an action. Only for mods that are really gone.
2. **Gate B.** Show the changes and a fresh keymap page. The page has every key in the game, the export only
   those that ship: name the differences.
3. Export with `dry_run: false`, and copy the file:

   ```sh
   cp .run/<slug>/mcp-client/config/defaultoptions/keybindings.txt packs/<slug>/config/defaultoptions/
   git diff packs/<slug>/config/defaultoptions/keybindings.txt
   ```

   The diff must hold exactly the lines that the export listed. Anything else means that the pack changed after
   you prepared: restore those lines before you go on.
4. `stop_instance`, then `wait_for` with `exit`.
5. `just check <slug>`, then `just test <slug> --only client`. Read its `keys:` lines. A key that did not arrive
   lost its modifier, or another mod changed it.

## After adding or updating mods

The short way: steps 1 and 2, plan with `scope: "unshipped"`, then steps 5 and 6. `shares_file.unmatched` in
`packops_keybinds_conflicts` lists shares whose action is gone.

## Report

Clashes before and after, actions moved and unbound, shares recorded, and what is unconfirmed or untested. Add a
line for the changelog: existing players keep their keys. "Reset Keys" in the controls menu gives them the new
ones, and also resets their own changes.
