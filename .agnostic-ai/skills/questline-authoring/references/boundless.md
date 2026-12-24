# Boundless

Tried with Boundless 12.2 and Packops 0.1.0 on this repo's inspect server. Packops's own guide covers
generation and its prompts: `bin/packops <slug> --skill packops-workflow`. Its brief and approval steps are
the ones in SKILL.md.

## Contents

- [Connect](#connect)
- [Tools](#tools)
- [Validate](#validate)
- [Player progress](#player-progress)
- [Quest](#quest)
- [Tasks](#tasks)
- [Rewards](#rewards)
- [Categories and subcategories](#categories-and-subcategories)
- [Text](#text)
- [Shapes that fail silently](#shapes-that-fail-silently)

## Connect

Quests are in questpacks: `packs/<slug>/config/boundless/questpacks/<id>/`. Packops edits one at a time.

- **One questpack in the pack:** `just inspect <slug>` picks it.
- **None or several:** add `--questpack <id>`. A new ID starts an empty questpack. Ask the user which one,
  or what to call the new one. The choice is remembered for later starts.

In `packops_status`, check `boundless.pack_id` and that `configured_pack_path` is under
`.run/<slug>/inspect/`.

## Tools

| Job | Tool | Without `dry_run` |
|---|---|---|
| See what is there | `boundless_get_pack`, `boundless_list_categories`, `boundless_list_quests`, `boundless_get_quest` | reads |
| New chapter or batch | `import_pack_json` with `mode: "merge"` and `pack_json: {"categories": [...], "quests": [...]}` | previews |
| One new entry | `create_category`, `create_subcategory`, `create_quest` | **writes** |
| Change several quests | `bulk_patch_quests` | **writes** |
| Change one quest | `update_quest`, `set_quest_dependencies`, `set_quest_layout` | **writes** |
| Tasks and rewards | `add_task`, `set_tasks`, `remove_task`, `add_reward`, `set_rewards`, `remove_reward` | **writes** |
| Arrange a whole tree category | `auto_layout`; `keep_existing: true` spares positions placed by hand | previews |
| Delete | `delete_quest`, `delete_category`, `delete_subcategory` | previews; needs `confirm: true` |
| Generated draft | `apply_generation` with `mode: "merge"` | previews; needs `confirm: true` |

- Merge mode skips existing IDs that Packops does not manage and counts them in
  `skipped_unmanaged_conflicts`. To change existing quests, patch them.
- Never use `wipe_pack` or `replace_managed` unless the user asked for that outcome. Both delete quests
  that are missing from your payload.
- `reload_status: reload_deferred_no_players` is normal: Boundless does not reload without a player.
  `boundless_get_loaded` then lists every quest as not loaded.

## Validate

Run all of these: `validate_pack`, `lint_pack`, `check_dependencies`, `check_item_refs`,
`check_advancement_refs` and `check_registry_refs`.

- **`validate_pack` and `import_pack_json` accept items that do not exist.** Only `check_item_refs`
  reports them, as `missing`.
- No tool reports two quests on the same position. Compare `tree_x` and `tree_y` yourself, or run
  `auto_layout`.
- To see what the game loads, run `just inspect-stop <slug>` and `just inspect <slug>` again. Edits are
  kept, and `boundless_get_loaded` must then answer `ok: true`.

## Player progress

Progress is stored per quest ID, and there is no rename that keeps it. Do not change the ID of a
published quest. Name deleted quests and changed tasks at gate B.

## Quest

```json
{
  "id": "tech_assembler",
  "name": "The Assembler",
  "icon": "oritech:assembler_block",
  "description": "The /wAssembler/x builds Oritech's complex components from several ingredients at once.",
  "category": "tech",
  "dependencies": ["tech_steel"],
  "optional": false,
  "completion": { "complete": [ { "collect": "oritech:assembler_block", "count": 1 } ] },
  "reward": {
    "items": [ { "item": "oritech:steel_ingot", "count": 8 } ],
    "exp": "points",
    "count": 600
  },
  "tree_x": 256,
  "tree_y": 192
}
```

- `id`: letters, digits, `. _ : -`; must start with a letter or digit. Player progress is stored per
  ID, so do not rename a published quest.
- `dependencies`: all of them must have been claimed. An ID that does not exist locks the quest
  forever.
- `incompatible_dependencies`: quests that shut this one out, for either-or branches.
- `optional`, `repeatable`, `auto_complete` (claims itself), `hidden_under_dependency` (invisible
  until unlocked): booleans, default false.
- `sub-category`: ID of a subcategory in the same category.
- `tree_x`, `tree_y`: integers, used when the category has `"layout": "tree"`. Steps of
  64 across and 48 down work well. `-1` means "not set". `tree_origin: true` on one quest per category
  sets where the view opens. Plain `x` and `y` are ignored.

## Tasks

`completion.complete` is a list and all entries must be met. One key decides the type:

| Task | Entry |
|---|---|
| Have items | `{"collect": "minecraft:iron_ingot", "count": 16}` |
| Hand in items (consumed) | `{"submit": "minecraft:iron_ingot", "count": 16}` |
| Any of several items | `{"collect": "a:x", "acceptedItems": ["a:x", "b:y"], "count": 1}` |
| Item tag | `{"collect": "#c:ingots/steel", "count": 8}` |
| Kill | `{"kill": "minecraft:blaze", "count": 5}`; `acceptedMobs` for any of several |
| Advancement | `{"advancement": "minecraft:nether/root"}`; `achieve` means the same |
| Visit | `{"biome": "minecraft:desert"}` or `{"dimension": "minecraft:the_nether"}` |
| Look at | `{"observe": "<id>"}` |
| Status effect | `{"effect": "minecraft:strength"}` |
| Have XP | `{"xp": "levels", "count": 30}` or `"points"` |
| Checkbox | `{"check": "I have read the guide"}` |
| Typed answer | `{"field": "answer", "field_text": "Hint"}` |

`collect` remembers progress, so items may be spent afterwards.

## Rewards

`reward` is one object. Combine any of these keys:

- `items`: `[{"item": "minecraft:coal", "count": 16}]`. With `acceptedItems`, the game picks at
  random for each item; the player does not choose.
- `exp` (`"points"` or `"levels"`) together with `count`, the amount.
- `lootTables`: `["namespace:path"]`.
- `commands`: `[{"command": "...", "icon": "...", "title": "..."}]`; `functions` works the same with
  `function`. These run on the server, so get explicit approval for each one.
- `advancements`: `["namespace:path"]`.
- `toast`: `{"title": "...", "description": "...", "icon": "..."}`.

## Categories and subcategories

```json
{ "id": "tech", "name": "Tech", "icon": "oritech:machine_frame_block", "order": 4, "layout": "tree" }
```

- `order` sorts the chapters. Without `"layout": "tree"` the chapter is a plain list.
- `dependency`: one quest ID that must be claimed before the chapter unlocks.
- `exclude_from_all`, `auto_complete`: booleans.
- `background`, `stickers`: decoration. Copy the form from an existing category.

A quest that names an unknown `sub-category` gets one created automatically, titled from its ID. For a
proper name and icon, make it with `create_subcategory`. The stored JSON looks like this:

```json
{ "id": "tech_power", "category": "tech", "name": "Power", "icon": "oritech:basic_generator_block", "order": 0, "default_open": true }
```

## Text

Formatting tokens in `description`: `/l` bold, `/i` italic, `/h` highlight, `/e` scrambled, colours
`/a /b /g /o /p /r /w /y`, and `/x` to reset. A slash directly before any of those letters is read as
a token, so write a literal slash as `//` (`and//or`).

## Shapes that fail silently

Packops refuses to write the first three, and its validators report them in older quests.

| Written | Result in game |
|---|---|
| `{"type": "item", "id": "...", "count": 1}` as a task | Ignored. With no other task, the quest is free to claim |
| `{"item": "..."}` inside `completion.complete` | Ignored. Use `collect` there; `item` only works in the old `targets` list |
| `reward: [{"type": "xp", "count": 7}]` | Ignored. A reward array only supports `{"item", "count"}` entries |
| `x`, `y` for layout | Ignored. Use `tree_x`, `tree_y` |
