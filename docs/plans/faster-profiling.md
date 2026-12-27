# Plan: faster profiling

Status: proposed on 2026-12-27. Steps 1 to 6 were built and timed on LunarShore on the same day. Step 7 is open. Changes [`spark-profiling.md`](spark-profiling.md) in two points, see steps 5 and 6.

## Goal

Less waiting for `just profile`, without less reliable numbers, and world generation measured apart from ticks on the server. Most of a run is not measuring: 60 of about 200 seconds on the server, and 60 of 526 on the client.

## Where the time goes

LunarShore (379 projects) on 2026-12-27, from the reports, logs and file times of the runs in the `feat/lunarshore-pack-profiling` worktree. Rounded.

| Phase | Server | Client | Needed each time? |
|---|---|---|---|
| Export the pack | 26 s | 26 s | No, if nothing changed |
| Build the world on a server | - | 131 s | No |
| Install | 5 s | 6 s | Yes |
| Start the game, open the world | 69 s | 232 s | About 40 s of the client's are avoidable |
| First ticks and load | 14 s | - | Yes |
| Warm-up | 20 s | 60 s | Yes, see "Not included" |
| Measure | 60 s | 60 s | 30 s may do |
| Stop | 5 s | 11 s | Yes |
| **Total** | **199 s** | **526 s** | |

A run with `--spark` repeats all of this: 218 s on the server, 525 s on the client.

Also found:

- **The scene changes between runs.** The same seed gave Woody Highlands once and Taiga twice, so some client comparisons compared different forests. Keeping the world fixes this too.
- **A fresh client loads all resources twice.** The second load takes 42 s. A client folder that was used before loads them once, and started in 117 s instead of 165 to 182 s.
- **The numbers still drift while measuring.** The FPS rose from about 34 to 46, and the tick time fell from 10.8 to 8.8 ms, between the first and second half of one run.

- **The server's numbers mix two things.** Each run ticks 100 mobs and also forces five new chunks a second. The server thread stands still until a forced chunk is ready, so slow world generation looks like slow ticks. And spark only samples the server thread, while C2ME generates on threads of its own, so the time per mod misses most of that work.

## Measured result

LunarShore, one run each unless noted, with an export that was still good:

| Command | Before | Now |
|---|---|---|
| `just profile <slug>` | 199 s | 172 and 175 s |
| `just profile <slug> --client`, world already built | 526 s | 309 s |
| Numbers and time per mod, server | 417 s, two runs | 233 and 250 s, one run |
| Numbers and time per mod, client | 1051 s, two runs | 371 s, one run |
| `just profile <slug> --worldgen` (new) | - | 197 and 196 s |

The FPS stayed the same with one load of the resources instead of two: 43.2 with two, 42.3 with one. A run in between had 32.4, while an agent used the computer. So leave the computer alone, also in the background.

## Expected result

The estimates from before building, from the table above.

| Command | Now | After | With `--seconds 30` |
|---|---|---|---|
| `just profile <slug>` | 199 s | 174 s | 144 s |
| `just profile <slug> --worldgen` (new) | - | 130 to 150 s | - |
| `just profile <slug> --client` | 526 s | 330 s | 300 s |
| Numbers and time per mod, server | 417 s, two runs | 240 s, one run | - |
| Numbers and time per mod, client | 1051 s, two runs | 400 s, one run | - |

The first client run of a pack still builds the world, so it saves about 65 s and not 200.

## Steps

Each step works without the later ones.

### 1. Time the phases

Record the seconds of each phase in the report as `phases`, and print them in one line. `perf.py`, `client_perf.py`, `spark_perf.py`. This proves or disproves the estimates above.

### 2. Skip an export that would be the same (saves 25 s)

- In `build.export`: after a verified export, save a fingerprint in `state_dir(slug)`. The next call returns at once if it still matches.
- It covers the contents of everything in the pack folder except `build/`, `README.md` and `NOTES.md`, the Pakku version, and the size and time of each archive. For downloaded mods, size and time are enough: `fetch` checks their hashes.
- `just check` and `just export` always export. After a `just check`, which the rules ask for anyway, `just profile` starts right away.
- `test`, `prepare`, `prism` and `pregen` get faster too.

### 3. Keep the world of the client profile (saves 131 s)

- Save the built world in `.run/<slug>/scene-<load>/`, and give every run a copy. It takes 113 MB for LunarShore.
- Keep it **when the pack changes**, so that before and after show the same place. Build it again if it is missing, if the Minecraft version or the scene's settings changed, or with a new option `--new-scene`.
- Put the scene's id in the report. Warn in a comparison if the ids differ, or if a baseline has none.
- Say which server mods changed since the scene was made. A new worldgen mod does not show in an old scene, so that case needs `--new-scene`.
- Let `just clean` list the folder.
- **Check first:** what NeoForge does with a world whose mods were removed. If it asks a question, build the scene again in that case.

### 4. Load the client's resources once (saves about 40 s)

**Cause found:** Default Options selects the pack's resource packs on a first start, while the game is loading. The game then loads everything again, although the list of packs is the same. Its file `defaultoptions.journal.json` says that this was done. `resource_packs.py` gives each new client folder that file and the choice of the first run. It does not copy the list from the pack's config: the game leaves out packs for another version unless it has them on a second list, which only a finished run knows.

Shipping that file in a pack could save players the second load on their first start too. That is not done, because it needs its own test per pack.

The original step:

- Find the file that a first start writes and a second start finds. Suspects from the log: Controlify, which writes `controlify.json` just before the second load, and Entity Model Features. Not proven.
- Best fix: ship that file in the pack, if it holds nothing personal. Then the first start of **every player** gets faster too.
- Otherwise, carry over only that file between profile runs.

### 5. One run for the numbers and the time per mod (saves about 130 s on the server, 260 s on the client, on top of steps 2 to 4)

- `--spark` first measures as usual with spark installed but idle, then records with spark in the same game.
- This changes a decision in `spark-profiling.md`: spark runs apart, because it costs time itself. Recording still happens after measuring, and its background profiler stays off.
- Mark these reports, do not let them become a baseline, and warn when they are compared.
- **Result:** kept for ticks and the client, dropped for worldgen. One client run with idle spark had 42.3 FPS against 43.2. Average tick with idle spark and without, two runs each: 2.64 and 2.48 against 2.96 and 2.32 ms on `test-pack`, and 6.69 and 7.18 against 7.05 and 6.56 ms on LunarShore. Worldgen took 5 and 9 % more CPU time per chunk with idle spark, where two runs without it differed by less than 1 %. So `--worldgen --spark` only records.
- **Condition:** two runs with idle spark lie within the normal difference of two runs without it. If not, drop this step.

### 6. Measure world generation apart from ticks (server)

Two commands, each with one question, a start of its own and a baseline of its own:

| | `just profile <slug>` | `just profile <slug> --worldgen` |
|---|---|---|
| Question | Do ticks get slower? | Does making terrain get slower? |
| Load | The 100 mobs, **no new chunks** | New chunks as fast as the server can, no added mobs |
| Length | `--seconds` | A fixed number of chunks |
| Main result | Milliseconds per tick | Chunks per second |
| Also | Memory | CPU time per chunk, slowest batch, memory |
| Results in | `.perf/<slug>/` | `.perf/<slug>/worldgen/` |

**Result:** two runs of `test-pack` differed by 1 % in chunks per second and by less than 1 % in CPU time, with the same biomes everywhere. Two of LunarShore differed by 2 and 3 %. One of its eight squares had slightly other biomes, so the comparison warns about that. Without Noisium, `test-pack` took 5 % more CPU time per chunk and made 4 % fewer chunks per second, in one run. The threads' times add up: spark counted 60.1 s for 1203 ticks, and the mods' time on the workers stayed below the CPU time.

**The worldgen run**

- Generate squares of 15 by 15 chunks, one after the other: two to warm up, then eight that count (1800 chunks). `build_world` already does this for the client's world: 841 chunks took 22 s on a server that had just started.
- Put the squares at fixed places far apart, so that they cover several biomes. Let each go before the next, so that its animals do not tick along.
- Time each batch from the command to the server's answer. Look at the log more often than every 0.25 s, because a batch takes only 3 to 8 s.
- Measure the CPU time of the Java process too. C2ME uses many threads, so a mod can cost twice the CPU and hardly change the chunks per second on an idle 12-thread computer.
- Report each batch, and compare batch by batch: the same place before and after.
- Refuse `--worldgen` with `--client`, `--world`, `--load` or `--seconds`.

**With `--spark`**

- Sample the server thread and the worker threads: `--thread` with `--regex`, which [spark documents](https://spark.lucko.me/docs/Command-Usage). LunarShore's log names `c2me-worker-<n>` and `Worker-Main-<n>`.
- Show milliseconds **per chunk**, with one table for the server thread and one for the workers. Leave out the time in which workers wait.
- **Check first:** whether the times are right. All threads together (`--thread *`) once gave wrong totals, see `spark-profiling.md`. If a few threads do too, show shares and no milliseconds.

**Check first: is the terrain the same each time?** The client's world had other biomes in two runs with the same seed. If that also happens here, two runs measure different work. Generate the squares twice, and compare the biomes in the region files, which `worlds.py` can already open. If they differ, find the cause before building the rest. If there is none to fix, report the biomes and warn when they differ.

**What changes for you**

- Old server baselines no longer fit, because they include new chunks. Give the server reports a new format number of their own, so that the existing message asks for `--save-baseline` and client baselines stay valid.
- No run shows ticks **while** somebody explores any more. Use `--world` or a recorded profile for that.
- Update the `pack-profiling` skill, `AGNOSTIC_AI.md` and the help texts: `--worldgen` for terrain, structure and biome mods, C2ME and Noisium.

### 7. Allow short runs, then check it all

- Save every tick sample in the report. The client already saves its FPS per second.
- If two runs have different lengths, compare the part that both have. `--seconds 30` then works with a baseline of 60 seconds.
- Why 30 s may do: two unchanged server runs differed by 11 % over 60 s, and also over their first 30 s. That is one pair of runs, so keep 60 as the default.
- Run LunarShore twice each for server, worldgen and client, and once each with `--spark`. Compare the times with the table above, and the client's results with the older runs. Write them in its `NOTES.md`.
- Expect less drift in the server's ticks without new chunks. If so, look again at the warm-up.
- Run `test-pack` with and without Noisium with `--worldgen`. If a mod made for faster world generation does not show, the measurement is not good enough.

## Tests

Without starting a game:

- An unchanged pack is not exported again. A changed config, lock file, override, mod or archive is. `just check` always exports.
- The scene is used again after a pack change, and built again for another load, Minecraft version or `--new-scene`. A failed build leaves no scene behind.
- Comparisons warn about different scenes, and use the shared part of runs with different lengths.
- A report with idle spark never becomes the baseline.
- The tick load sends no command for new chunks, and the worldgen load summons no mobs.
- Worldgen, tick and client baselines never mix, and old server baselines are refused with a clear message.
- Batches never overlap, stay within the 256 chunks of one `forceload add`, and are let go.

`just lint` after every step.

## Before building

- **Disk space:** `/home` has 4.7 GB free. LunarShore needs about 4 GB in a new worktree, for its mods, exports and test folders.
- **Other work:** `feat/lunarshore-pack-profiling` has uncommitted changes in `client_perf.py` and its tests. Merge that first.

## Not included

- **A shorter warm-up.** The numbers still drift after the current one, so this would make them worse.
- **Keeping the whole client folder.** Old configs of mods would end up in the comparison.
- **Stopping as soon as the numbers are steady.** They drift for the whole minute, so it would stop at a random point.
- **Server and client at once.** They would slow each other down, and need more memory than there is.
- **Worldgen and ticks in one start.** It saves about 85 s when you want both, but the first part would change the memory and compiled code of the second.
- **Worldgen in the Nether and the End.** First see whether the Overworld gives steady numbers.
- **Faster Java starts** through options such as a class archive. They change what is measured, for a gain nobody has measured.

For LunarShore itself: Beltborne Lanterns writes a datapack when a server starts and reloads everything, which takes about 10 s. That is a matter for the pack, not for the profiler.
