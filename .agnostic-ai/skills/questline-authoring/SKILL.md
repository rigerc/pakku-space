---
name: questline-authoring
description: Create, extend, redesign, audit, balance or validate questlines for the Minecraft modpacks in packs/, for Boundless and Ember's Questing, with the Packops tools on a disposable server. Use whenever the user mentions quests, a questline, chapter, quest book, quest rewards, Boundless, Ember's Questing or Packops for a pack, even if they only say "add quests for <mod>". Not for adding mods, exporting packs or profiling.
---

# Questline authoring

Take a questline from idea to reviewed files in `packs/<slug>/config/`. Packops is a mod: its tools run
inside a Minecraft server and edit quests with the pack's real items, recipes and advancements. The
server is a disposable copy in `.run/`. You supply the design; Packops supplies the facts and the safe
writes.

**Done when** the quests are written on the server, the validators pass, the user has seen the change
set and, if they approved it, the patch is in the pack and `just check <slug>` passes. Never commit
unless asked.

## Which quest mod?

Find out yourself before asking anything:

```sh
grep -oE '"(boundless|embersquesting|ftb-quests)-[^"]*\.jar"' packs/<slug>/pakku-lock.json | sort -u
```

| Found | Do |
|---|---|
| Only `embersquesting-*` | Read [references/embers-questing.md](references/embers-questing.md) before step 1 |
| Only `boundless-*` | Read [references/boundless.md](references/boundless.md) before step 1 |
| Both | Ask which one, unless the user named it, and say how many quests each has. Pass it as `target` (`embers` or `boundless`) to the generation tools and leave the other mod's quests alone |
| `ftb-quests-*` | Packops cannot edit FTB Quests yet. Say so and stop. Do not write its files by hand |
| None | Say so and stop. Never add a quest mod without permission |

Packops only runs on Minecraft 1.21.1 with NeoForge; `just prepare --server` refuses other packs. If the user
asked for a mod the pack does not have, say so instead of switching.

## Approval gates

Ask, and wait for a clear yes, before each of these. One yes does not cover the other.

- **A. Brief.** The design, before writing quests.
- **B. Apply.** The final change set, before `git apply` changes the pack. Name deleted quests, changed
  quest IDs, changed tasks of existing quests (players can lose progress) and changed rewards.

Writes on the server need no approval, because nothing leaves it without gate B. If the user already
authorised a step in this conversation, do not ask again.

## 1. Connect

```sh
just prepare <slug> --server
```

Then start it with the `headlessmc` MCP tool `start_server {"name": "<slug>-server"}`, which answers when
the world is loaded. Packops follows a few seconds later, so retry this for up to half a minute:

```sh
bin/packops <slug> packops_status
```

Check `server_type: dedicated`, and that the quest mod is installed with a path under
`.run/<slug>/inspect/`. If not, stop.

- **Memory:** a large pack needs about 12 GB. First check `free -g` and look for another server with
  `pgrep -af packtools`. Wait for it or tell the user; never stop a run you did not start.
  `PACK_SERVER_MEMORY=6G just prepare <slug> --server` uses less.
- **Edits of an earlier session** are kept, and `just prepare` says so. Look at them with
  `just quests-pull <slug>` before you add more. `--fresh-quests` starts from the pack's quests and saves
  the old edits as a patch first. Ask the user before using it on work you do not recognise.
- **Stop** with `server_command stop`, then `wait_for exit`, so that the server saves.
- "Packops's source is newer" is a warning. Mention it, and do not build Packops unasked.

**Calling tools:** use the `packops` MCP tools if you have them, otherwise `bin/packops`. MCP calls do not
name a pack: they reach whichever server has port 8766, which may be another pack's or another
worktree's. So before your first write through MCP, and again after a restart, call `packops_status` and
check that the quest path is in this checkout's `.run/<slug>/inspect/`. If it is not, or if
`just prepare` warned that the port is in use, use `bin/packops`, which always finds the right server.

```sh
bin/packops <slug>                          # list the tools
bin/packops <slug> --schema <tool>          # its arguments
bin/packops <slug> <tool> '{"key": 1}'      # call it
bin/packops <slug> <tool> @file.json        # the same, for large arguments
```

Schemas win over anything written here. Keep JSON files in your scratch folder, not in the repo.

## 2. Look before designing

- **Existing quests:** read several in full. Learn the IDs, tone, reward sizes and layout. Also read
  `docs/questlines/<slug>-*.md` if there are any.
- **The mod:** `list_mods`, `search_items` with `mod_id`, `search_recipes`, `get_recipe` for one
  recipe with its counts and chances, `get_item_usages`, `list_advancements` with `namespace`, `scan_guidebooks`. `scan_world_content` lists tags, biomes,
  structures and dimensions.
- **Progression:** trace from recipes what comes first and what gates what. Recipes on this server beat
  your memory of the mod, because packs change them.
- Lists come in pages. Check `truncated` and use `offset`.
- Client-only mods are missing here, so tooltips and recipe viewers cannot be checked.

## 3. Brief (gate A)

Ask one short round, skip what the user already said, and offer the defaults:

| Question | Default |
|---|---|
| Goal: which mod or theme, for which player and stage? | (ask) |
| Shape: chain, one chapter with side quests, or several chapters? | One chapter: main path plus optional side quests |
| Size: about 15, 30 or 60? | About 30 |
| Tasks: get items, hand in, advancements, kill, visit, checkbox? | Get items, plus advancements where they fit |
| Rewards: minimal items, generous, XP only, none? | Match the pack's existing quests |

"Just go" means use the defaults and say which ones. For a small fix, only confirm the quest, the change
and the effect on player progress; it needs no brief file.

Otherwise write the brief to `docs/questlines/<slug>-<questline>.md` as confirmed, assumed and
unresolved. Add the design: one table row per quest with its task, rewards and dependencies, and where
the questline starts and ends. Show it and get gate A.

## 4. Design rules

- One quest, one new idea. Quest the milestones, not every recipe or colour variant.
- The description says why the player wants this and how to start, in one to three sentences. Do not
  repeat the task: the quest book already shows it.
- Keep the main path short and mark side branches optional. Never gate one mod's chapter behind another
  by accident.
- A reward helps with the next step: consumables, bulk materials, some XP. Never give an item that a
  later quest asks for, or anything that skips a stage. A repeatable quest with item rewards is an
  infinite source.
- Command rewards run on the server. Get explicit approval for each one.
- Prefer tasks the game can check. Use a checkbox only for what it cannot detect.
- Every ID comes from a tool result. If a lookup finds nothing, drop or rethink the quest.

## 5. Write

Author the quests yourself. `plan_generation` with `detail: "summary"` is useful as a survey, but it
produces "get item X" quests with templated text.

1. Write a chapter as one JSON file and send it as one batch. It is easier to review and to repeat.
2. Pass `dry_run: true` yourself. **The default differs per tool**, and several write at once; the
   reference lists them.
3. Read the whole answer, not only `success`: changes, warnings, refusals and problems.
4. Send the same file with `dry_run: false`, and `confirm: true` where required. Check `applied: true`.

Edits need `expected_revision` from a fresh read. On `CONCURRENT_MODIFICATION`, read again and redo the
edit; never resend it with only the new revision. A patch replaces whole top-level keys, so send the
complete tasks or rewards.

## 6. Validate

Run the validators in the reference. Separate problems that were there before from ones you added, and
report the old ones without fixing them.

Then compare with the brief: is every quest reachable, does a reward skip a stage, does the text match
the task, do two quests sit on one spot?

Nothing here shows the quest book. Offer to open the changed chapter in the game: join this server with a
client, as in the `game-client` skill, and take a screenshot. That opens a window, so wait for a yes. What
nobody looked at in game, such as layout, claiming and rewards, stays **untested**. Say so.

## 7. Deliver (gate B)

```sh
just quests-pull <slug>
```

It lists the added, changed and deleted files, saves `changes.patch` in `.run/<slug>/quests/pulls/`, and
never writes to the pack.

1. The list must hold exactly the intended files. Read the patch for changed tasks and IDs.
2. If it warns that the pack changed the same files, show the user both versions. Do not force the patch.
3. Show the change set and get gate B.
4. Run the `git apply --check ... && git apply ...` line that it printed, from the repository root.
5. Run `just check <slug>`, then stop the server.

To look at the quests in game, the user can run `just client <slug>`, or `just prism <slug>` and then
`just prism-launch <slug>` for their own launcher. Run them only when asked. Never put Packops in a pack.

Report the questline, the quests added, changed and deleted, the validators' results, what was not tested
in game, and whether the pack was updated. Put the same in the brief file.
