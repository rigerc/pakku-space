# Plan: time per mod, with spark through headlessmc-mcp

Status: proposed on 2026-12-24, built by 2026-12-25. All steps are done. Step 4 was only tried on `trial-a`, not yet on a big pack. Extends [`headlessmc-mcp.md`](headlessmc-mcp.md) and reverses its "No spark" decision of the same day.

## Goal

`just profile` says that a pack became slower, but not which mod did it. spark can. An agent runs it with two tools of headlessmc-mcp, and gets a table of the time each mod takes:

| | Tool | spark's command | Thread | Table |
|---|---|---|---|---|
| Server | `server_command` | `spark` | Server thread | Milliseconds per tick |
| Client | `game_command` | `/sparkc` | Render thread | Milliseconds per frame |

The plain `just profile`, with and without `--client`, does not change: no spark added, same numbers, same baselines.

## What you get

| Goal | How |
|---|---|
| Which mods cost the most, under the fixed load | `just profile <slug> --spark` |
| Which mods cost the most FPS, in the fixed scene | `just profile <slug> --client --spark` |
| Why the server lags in a situation you made yourself, for example with a client joined | `just prepare <slug> --server --spark`, `start_server`, spark through `server_command`, then `just spark-report <slug>` |
| Why the game stutters in a place you went to | `just prepare <slug> --spark`, `launch_client`, spark through `game_command`, then `just spark-report <slug> --client` |

All end in the same kind of table, here for a server:

```
Most expensive mods, in ms per server tick
   total     own
    4.78    0.01  chromeware
    1.24    0.10  sable
    0.50    0.03  naturalist
```

`total` includes the game's own work that runs inside a mod's code, and totals overlap. A high total with little of its own is a lead, not proof.

## Who does what

| headlessmc-mcp | packtools, because headlessmc-mcp ... |
|---|---|
| Starts and stops the server and the client | **Installs spark**: it does not know the packs |
| Sends every spark command, and every command of the load | **Builds the fixed load and scene**: it has none |
| Returns spark's replies | **Reads the `.sparkprofile` file**: spark's console only gives a file name or a link, never the times per mod |

## What was checked

On 2026-12-24, with spark 1.10.124.

### The server, tried on `trial-a` through `start_server` and `server_command`

| Question | Result |
|---|---|
| Does spark work through `server_command`? | Yes: start, info, stop and save. No player or operator is needed |
| Is it fast enough for the load, at 5 commands per second? | Yes. 20 calls with `waitSeconds: 0` took less than 0.01 s. With a higher value, a call always takes that long |
| Can the results stay on this computer? | Yes, with `spark profiler stop --save-to-file`. **Without that option, spark uploads the profile to a public site** |
| How is another thread named? | `--thread Server thread`, **without quotes**. With quotes, spark accepted the command, but the profile did not contain the server thread |
| Are the times right? | With one thread, yes: 16.9 s of samples for 338 ticks, which last 16.9 s. An older profile of all threads (`--thread *`) counted 784 s for the server thread in one minute |
| Can we read the file without Packops? | Yes. A prototype of about 70 lines, with nothing but Python's standard library, reads LunarShore's profile (5 MB) in 0.2 s. Its times per mod match the ones Packops saved with it. Only NeoForge's own row differs, and the table leaves that out |
| Can spark's background profiler be turned off? | Yes, with `-Dspark.backgroundProfiler=false`. It is on by default and adds its own cost |
| Does `wait_for log:...` see a reply that already came? | **No**, only new lines. Send with `waitSeconds: 0` and wait at once, or read the log |

### The client, tried on `trial-a` through `launch_client` and `game_command`

| Question | Result |
|---|---|
| Does `game_command` reach spark? | Yes, with `/sparkc profiler ...`, without cheats. The player has to be in a world |
| Where does the reply go? | To the chat. `game_command` itself answers `(no output)`. `instance_log` and `logs/latest.log` have it, **with colour codes in it**, also right after the file name |
| Which thread does spark take? | Without `--thread`, only the render thread |
| Are the times right? | Yes: 25.5 s of samples for 511 ticks, which last 25.6 s |
| Is a forgotten `--save-to-file` harmless? | Yes, with the blocked address: spark reported a failed upload and saved the file. The server uses the same code and option |

## Decisions

| Topic | Choice | Why |
|---|---|---|
| Where spark runs | Only with `--spark`. Since [`faster-profiling.md`](faster-profiling.md), that run first measures the ticks or the FPS with spark idle | spark costs time itself. The tick times of `just profile` stay comparable with the baselines you have |
| Tools | `server_command` and `game_command` | In a client's own world, `spark` without the `c` would profile the server inside the game |
| Route of `just profile --spark` | headlessmc-mcp for both sides, as the client profile already does | It is what an agent does by hand, so one route to maintain |
| Reading the file | A small decoder in packtools | Packops no longer does it. A protobuf library would be the first dependency of packtools |
| Threads | spark's default, so no `--thread` | It is the thread that decides the tick time or the FPS. This also avoids the quotes. All threads together gave wrong totals |
| Time per frame | A mod's time divided by the frames in the same window, from the FPS in `get_state` | On a client, spark counts 20 ticks per second, not frames |
| Length | packtools waits and then sends `stop --save-to-file`. Never `--timeout` | `--timeout` uploads the result unless `--save-to-file` was given at the start |
| Uploads | Blocked with `-Dspark.bytebinUrl=http://127.0.0.1:9/` | A forgotten option then cannot publish a profile. A failed upload saves the file instead |
| Version | The pinned 1.10.124 that was removed in `d7ca1e2` | It is the version all of this was tried with. No pack ships spark any more. If one does again, its own is kept, never doubled |
| Baseline | None for spark | Compare two reports by eye first. Add it if that is not enough |

## Steps

Each step works on its own and can be its own commit.

### 1. Read a profile: `just spark-report <slug> [file]` (done)

New module `scripts/packtools/spark.py`.

- Decode the parts we need: number of ticks, threads, their nodes, and spark's three lists that say which mod a class, method or line belongs to. Method goes before line, and line before class.
- Per mod: total and own time per tick. A mod that calls itself counts once in its total.
- Leave out the game, NeoForge, Java, spark and frames that belong to no mod.
- Fail with a clear message if the wanted thread is missing, no ticks were counted, or the file is not a profile.
- Without a file, take the newest one in `.run/<slug>/inspect/config/spark/`, and name it.
- `--client` takes the render thread and the folder `mcp-client`. The FPS is not in the file, so this report shows the share of the render thread instead of milliseconds per frame.

**Passed:** the report on an existing LunarShore profile in `.perf/` gives the times per mod saved in the JSON next to it.

### 2. spark for the agent: `just prepare <slug> [--server] --spark` (done)

- `testing/mods.json`: put spark back.
- `spark.mods(pack)`: the pinned jar, or nothing if the pack exports spark itself. This check was `_without_included` in `perf.py`.
- Write the two `-Dspark...` options to `user_jvm_args.txt` of the server, or `client_jvm_args.txt` of the client, which the guard already passes on. The next `just prepare` without `--spark` drops the mod and both options.
- Print the exact calls to make, as `just prepare` already does for launching.

The calls, also for the `game-client` skill:

```
start_server    {"name": "<slug>-server"}
server_command  spark profiler start --interval 4
                (let it run for at least 30 seconds while the lag happens)
server_command  spark profiler stop --save-to-file        with waitSeconds 10
                ("Data has been written to: ..." must be in the answer)
just spark-report <slug>

launch_client   {"profile": "<slug>", "headless": false, "offline": true}
                (go to the place, and close every menu: a paused game measures nothing)
game_command    /sparkc profiler start --interval 4
game_command    /sparkc profiler stop --save-to-file
instance_log    with filter "Data has been written"
just spark-report <slug> --client
```

**Passed:** these calls gave a report of the server and of the client of `trial-a`. A `profiler stop` without `--save-to-file` had left a local file and no link in the first client test, with the same two options.

### 3. The fixed load: `just profile <slug> --spark` (done)

- `Load` in `perf.py` only needs `send` and `run`. Add a class with those two on top of `Session`: `send` is `server_command` with `waitSeconds: 0`. `run` remembers the end of `logs/latest.log`, sends, and reads from there, so that it cannot miss a fast reply.
- Install in a fresh `.run/<slug>/profile-spark/` and register it as `<slug>-spark`. The order matters: register first, because that runs the NeoForge installer, then install the pack, then `become_java`.
- Start the server, prepare the load, warm up for 20 s, start spark, run the load for `--seconds`, stop and save.
- Stop the server and require exit code 0, but only after the results are saved, as `just profile` does.
- Keep the profile, the log and a JSON report in the folder `spark` next to the normal reports. Show the ten most expensive mods.
- `--world` works here too: `PlayedLoad` in `perf.py` needs the same `send` and `run`.
- Refuse `--spark` together with `--save-baseline`, and `--seconds` below 30.
- Show why a start was refused, for both sides: `Session.start` in `mcp.py`.

**Passed:** two runs of unchanged LunarShore had the same three mods at the top, and shared 8 of the top 10. The server thread's time was within 0.3% of the ticks. The times themselves differed by 23% and 39% (chromeware 7.20 and 5.54 ms, sable 2.83 and 1.72 ms), so compare the order of the mods and not small differences.

### 4. The fixed scene: `just profile <slug> --client --spark` (done, not yet tried on a big pack)

This opens a window for several minutes, so it needs the owner's go-ahead.

- Reuse the world, launch and warm-up of `client_perf.profile`, plus spark and its two options.
- After the warm-up: start spark with `game_command`, read the FPS every second for `--seconds`, stop and save. Wait for spark's reply in `logs/latest.log`. The game's folder is new, so its only profile is the right one. spark's messages stay on the screen for a while, so take the screenshot before starting it.
- Divide each mod's time by the number of frames. Show the ten most expensive mods, with the FPS during the run.
- Keep the existing warning about a limited FPS. When the graphics card is the limit, times per mod say little.
- Keep the profile, screenshot, log and report in the folder `spark` next to the client's normal reports.

**Passed on `trial-a`:** the render thread's time was 30.28 s for 606 ticks, which last 30.3 s. **Still open:** whether two runs of unchanged LunarShore name mostly the same mods at the top. The owner skipped that run.

### 5. Instructions (done)

- `.agnostic-ai/AGNOSTIC_AI.md`: both routes, and one rule: always `--save-to-file`, and never `spark profiler open`, `upload` or `health upload`, which send data to a public site.
- `game-client` skill: the calls above, and the pitfalls with quotes, uploads, `wait_for`, the client's reply in the chat, and `spark` instead of `sparkc`.
- `.agnostic-ai/settings/minecraft-testing.yaml`: allow `just spark-report`.
- `justfile`, `README.md`, and a pointer in step 7 of `headlessmc-mcp.md`.

**Done when** `agnostic-ai sync --check` and `just lint` pass.

## Tests without a game

- Decoder: a tiny profile built in the test, with a recursive mod, a method that another mod injected, calls that are not a tree, and a cut-off file.
- `spark.mods` adds nothing for a pack that exports spark, and adds it when the pack has it with `export: false`.
- The two options are written once, and disappear again without `--spark`.
- Time per frame is right for a known FPS, and the client report never reads the server's profile.
- `run` finds a reply that came before it started to look, and fails when the server stops.
- The stop command of both sides always contains `--save-to-file`.

## Risks

| Risk | What limits it |
|---|---|
| A profile with the mod list and server settings becomes public | The blocked address, the rule, and a test on the command. `profiler open` uses another service, so there only the rule helps |
| A new spark version changes its file format | The version is pinned. The decoder fails instead of guessing |
| The wrong mod gets the blame | The note under the table. Confirm by running `just profile` without that mod |
| A pack with ZGC or little free memory behaves differently with spark | The report is about shares per mod. Tick times still come from the plain `just profile` |

## Not included

- **Memory per mod** (`--alloc`), and only slow ticks (`--only-ticks-over`). An agent can already pass the second one by hand.
- **Comparing two spark reports**, see the baseline above.

## Added next to it: `--world <folder>`

`just profile <slug> [--client] --world <folder>` measures a copy of a played world, because the fixed scene has no bases or machines. Done on 2026-12-24 and tried on the server and the client of `trial-a`.

## Found on the way

- LunarShore shipped spark, whose background profiler also ran during the plain `just profile`. spark was removed from the pack on 2026-12-24, so save new baselines for LunarShore.
- In the client profile, a mob can stand right in front of the player and cover much of the view, as in a `trial-a` screenshot of 2026-12-24. That may be one reason why its FPS varies so much between runs. Not looked into.
