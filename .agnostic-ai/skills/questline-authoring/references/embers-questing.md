# Ember's Questing

Tried with Ember's Questing 1.12.0 and Packops 0.1.0 on this repo's inspect server.

Packops documents the file format, write modes, refusals, renaming, player progress and undo itself. Read
that first; it matches the running version:

```sh
bin/packops <slug> --skill packops-embers
```

## Files

The quests are in `packs/<slug>/config/embersquesting/books/<book>/chapters/<chapter>/<quest>.json`, next
to a `chapter.json`. The default book is `main`, and a quest's ID is `<chapter>/<quest>`. On the server
the same folder is under `.run/<slug>/inspect/`.

The mod writes `pack/`, `previews/` and `problems.txt` there. `just quests-pull` leaves them out. If the
user has made own textures in `pack/`, copy those by hand.

In `packops_status`, check `embers.installed: true` and the path in `embers.config_dir`.

## Tools

| Job | Tool | Without `dry_run` |
|---|---|---|
| See what is there | `eq_get_pack`, `eq_list_quests`, `eq_get` | reads |
| New chapter with its quests, or any edit | `eq_write`, one batch of `entries` | **writes** |
| Change a quest's ID or chapter | `eq_rename_quest`, never create plus delete | **writes** |
| Reload files edited outside Packops | `eq_reload` | **writes** |
| Delete | `eq_delete` | previews; needs `confirm: true` |
| Positions | `eq_auto_layout` with `chapter_id` | previews; replaces positions placed by hand unless `keep_existing: true` |
| Problems | `eq_validate`; with `entries` it checks JSON that is not written yet | reads |
| Generated draft | `apply_generation` | previews; needs `confirm: true` |

- A new chapter needs an entry with `"type": "chapter"` in the same batch as its quests.
- In a dry run, read `would_apply`, `refusals`, `problems.added` and `progress_impact`.
- After a real write, check `applied: true`, `reload_status: "reloaded"` and an empty `new_live_problems`.
- Dependencies can be all-of, any-of, a minimum number or exclusive. Use any-of and exclusive for real
  choices only.

## Validate

`eq_validate` must report no problem that was not there before. It covers items, advancements,
dependencies and unknown fields.

## Player progress

The server has no players, so `progress_impact` always looks harmless. Players of a published pack do
lose progress when a quest's tasks change, when it is deleted, or when its ID changes without
`eq_rename_quest`. It cannot be restored. Name such changes at gate B. Never pass `allow_progress_reset`,
`allow_unvalidated` or `override_datapack` without the user agreeing to that exact effect.
