---
name: pack-profiling
description: Measure the speed and memory of a Minecraft modpack in packs/ with just profile, compare with a baseline, and find slow mods with spark. Use for lag, FPS, TPS, tick times, memory or Java options of a pack.
---

# Pack profiling

**Done when** the user has the numbers, what they were compared with, and what was not measured.

| Command | Measures |
|---|---|
| `just profile <slug>` | The server's tick times and memory, in a fixed scene without new terrain |
| `just profile <slug> --worldgen` | How fast the server makes new terrain: chunks per second and CPU time per chunk, at fixed places. Has a baseline of its own |
| `just profile <slug> --client` | The FPS and memory of the client. Opens a window for several minutes, so run it only when asked. Look at the screenshot next to its report |
| `... --save-baseline` | The same, and keeps it to compare with |
| `... --client --new-scene` | The client in a newly built world. Otherwise every run uses the world of the first one, also after the pack changed |
| `just profile-compare <slug> [--client \| --worldgen]` | What changed since the baseline |
| `... --spark` | The same measurement, and then the time per mod. Never becomes a baseline. Also with `--client`. With `--worldgen`, only the time per mod |
| `... --world <folder>` | A copy of a played world instead of the fixed scene |
| `just spark-report <slug> [file] [--client]` | The time per mod from a `.sparkprofile` |

- Measure before and after a change, with nothing else running. One run of each is a hint, not proof.
- Use `--worldgen` for mods that change terrain, structures or biomes, and for C2ME and Noisium. The plain server run
  does not show them. Trust the CPU time per chunk more than the chunks per second: C2ME spreads work over many threads.
- For the client: after adding or removing mods that change the terrain, use `--new-scene` and save a new baseline. Worlds from the
  same seed can differ, so results from two of them do not compare.
- spark costs time itself while it records. Confirm a suspect by running `just profile` without the mod and without `--spark`.
- For a situation that only a player can cause, record a profile as in the `game-client` skill. When you save one
  yourself, always use `profiler stop --save-to-file`: without it, spark publishes the profile.
- Add Java options only when `just profile` shows that they help. Record the result in the pack's `NOTES.md`.
- If too little memory is free, tell the user. `PACK_SERVER_MEMORY=4G` or `PACK_CLIENT_MEMORY=6G` allows less for
  one run.
