---
description: Make a world for a pack, generate it in advance with Distant Horizons, and zip it
argument-hint: <pack> [radius] [--name N] [--dimension ID] [--seed S] [--world-type ID] [--biome ID] [--no-structures] [--no-zip]
---

# Generate a world in advance

::targets claude opencode pi
Arguments: `$ARGUMENTS`
::end
::target codex
The arguments are what the user wrote after the name of this command.
::end

## Arguments

- **pack**: a folder in `packs/`. If it is missing, take the pack this conversation is about, or else ask.
- **radius**: a number on its own, or `--radius N`. In chunks around the spawn point; the area is a square.
  Default 128, at least 32.
- **Kind of world**: `--world-type` takes `normal`, `large_biomes`, `amplified`, `flat` or the ID of a type that a mod
  adds. `--biome` makes the whole overworld one biome, and `--no-structures` leaves out villages and the like. If the
  user describes a world in words, choose the options, and look up the ID of a modded biome in the mod's jar.
- `--no-zip` leaves out the zip file.
- Everything else goes to the command as it is. Without `--name`, the world is called `pregen`.

Stop if an argument is none of these. Quote a seed that is text.

## Steps

1. **Is there something to continue?** Look at `.run/<pack>/pregen/` and `worlds/<pack>/`. An unfinished world
   of this name is continued with its own settings, so leave out `--seed` and the kind of world. For a finished one, choose another `--name`. Never
   delete or move a world to make room for the new one.
2. **Tell the user what it takes**, for each dimension, and the free disk space:

   | Radius | Chunks | Size | Time |
   |---|---|---|---|
   | 64 | 16,384 | 0.3 GB | 8 min |
   | 128 | 65,536 | 1 GB | 25 min |
   | 256 | 262,144 | 4 GB | 1.5 hours |
   | 512 | 1,048,576 | 16 GB | 5 hours |

   The zip file takes nearly as much again, and the command wants room for both, with some to spare. If that does
   not fit, `--no-zip` halves it. Only radius 128 was measured, with `lunarshore`. The rest is calculated from it. Then go on without waiting for
   an answer. Ask first only when the user gave no radius and it would leave less than 5 GB free.
3. **Uncommitted changes to the pack's mods?** Mention them. The world is made with the pack as it is now, and
   adding or removing terrain mods later leaves visible borders.
4. **Run it in the background**, as it takes longer than a normal command may:

   ```bash
   just pregen <pack> --radius <radius> [the other arguments]
   ```

   Look at the output once after a few minutes, to see that it generates. Do not start a game meanwhile. If your
   own time limit ends it, run the same command again: it continues.
5. **Report** the folder of the world and its zip file, its settings and centre from `pregen.json`, its size, and that it is played by
   copying the folder, or unzipping the file, into `saves/`.

## When it fails

- `Run the same command again`, Ctrl-C, or a full disk: the unfinished world is kept, and the same command
  continues it. Free disk space first if that was the reason; `just clean` lists what can go.
- Too little memory: tell the user. `PACK_SERVER_MEMORY=6G just pregen ...` allows less for one run.
- `has no Distant Horizons`: the command needs that mod. Do not add it without asking.
- `has no world type`, `has no biome` or `did not get`: the world would have been another one, so it was deleted.
  Correct the ID.
- The world is complete, but the zip file failed: `just zip-world <pack> <name>` makes only that.
- Never call a world complete that the command did not call complete.
