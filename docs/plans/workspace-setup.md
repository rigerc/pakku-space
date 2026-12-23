# Plan: Pakku monorepo with headless testing and profiling

Status: in progress. Last updated 2026-12-23.

| Step | State |
|---|---|
| 1. Permissions | Rules in place. Games start, but so far only in a session without permission prompts, which does not prove the rules |
| 2. Toolchain | Done |
| 3. CurseForge key | Done |
| 4. Template and build commands | Done, tried on a throwaway multiplatform pack |
| 5. Server | Test level 2 passed on a small pack (three mods). `just server` has not been run yet |
| 6. Client | Levels 3 and 4 passed on the same pack, without rendering because no account is logged in. `just client` has not been run yet |
| 7. Performance | Done on the same pack: unchanged runs differ by 10 % or less, triple load is reported as slower. `just inspect` has not been run yet |
| 8. Agent instructions | Done |
| 9. Acceptance | Not started |

The owner allows game starts one step at a time. The first tests ran on 2026-12-23.

## Goal

One repo holding several independent modpacks, with one command each to build, launch, test and profile any of them.

Defaults for new packs, which each pack can override:

| Setting | Default |
|---|---|
| Minecraft | 1.21.1 |
| Loader | NeoForge 21.1.268 |
| Java | 21 |
| Platforms | CurseForge and Modrinth (`multiplatform`) |
| Sides | Client and server |
| Memory | 10 GB each for server and client, set per pack |
| Minecraft EULA | Always accepted by the scripts (decided by the repo owner) |

## Evidence before building

These trials ran in a scratch folder, before the scripts existed.

| Trial | Result |
|---|---|
| Pakku 1.6.0 on Java 21: `init`, `add`, `fetch`, `export` | Worked, Modrinth target only |
| Two packs side by side, exported in parallel | Worked, Modrinth target only |
| HeadlessMC 3.0.0-RC9 installing a NeoForge 21.1.268 server | Worked, about 54 seconds |
| Permission override from step 1, in a copy of this repo | Synced; `sync --check` passed |
| Starting a server, launching a client, client joining | Not tested |
| spark and Questy | Code and docs read, neither run |
| Anything on CurseForge | Not tested, needs the API key |

Findings the scripts must handle:

- mise installs Pakku as a bare `pakku.jar` with no executable, so plain `pakku` falls through to any global copy. Always use `bin/pakku`.
- `pakku fetch` and `pakku export` returned exit code 0 with no lock file present. Check the output files, not just the exit code.
- Pakku reads `CURSEFORGE_API_KEY` from the environment. This is in the v1.6.0 source (`Main.kt`), not in its docs.
- `pakku init` checks only `~/.pakku/credentials` for a key, so it can still prompt when the variable is set.
- The exported server pack contained only mods. The test scripts must install the loader.
- HeadlessMC takes the NeoForge build as `268`, not `21.1.268`.

## Layout

```
packs/<slug>/      pakku.json, pakku-lock.json, config/, .pakku/*overrides/
templates/pack/    starting files for new packs
bin/pakku          pinned Pakku: bin/pakku <slug> add jei
bin/hmc            pinned HeadlessMC, with its data kept in .cache/
bin/questy         calls a Questy tool on a running test server
scripts/           check, install and test scripts
.run/<slug>/       ignored: test server and client
.cache/            ignored: shared Minecraft downloads
.perf/<slug>/      ignored: profiles, reports and this machine's baseline
.env               ignored: CurseForge key
```

- Each pack has its own version, mods and release tags, such as `<slug>-v1.2.0`.
- Scripts read the Minecraft and loader versions from `pakku-lock.json`, so they are not duplicated.
- Ignored inside each pack: `mods/`, `build/`, other downloaded project files, and `.pakku/{parent,remote,shelf}`.
- Trade-off: `pakku remote` and `pakku fork` expect the lock file at a repo's root, so neither can use a pack inside this monorepo as its source.

## Commands

| Command | What it does |
|---|---|
| `just new <slug>` | Create a pack from the defaults |
| `just import <slug> <file>` | Create a pack from a `.mrpack` or CurseForge `.zip`, with its configs. Added after the first plan |
| `just fetch <slug>` | Download mods |
| `just check <slug>` | Run the static checks |
| `just export <slug>` | Build and inspect the archives |
| `just server <slug>` | Run the server in the terminal |
| `just client <slug>` | Play in a normal window, using a Microsoft login |
| `just test <slug>` | Run test levels 1 to 4 |
| `just test-all` | Static checks in parallel, then game tests one pack at a time to limit memory use |
| `just profile <slug>` | Run level 5 and save a report. `--save-baseline` makes it the new baseline |
| `just profile-compare <slug>` | Show what changed since the baseline, by mod |
| `just inspect <slug>` | Keep a server running with Questy and spark, so an agent can investigate |

## Test levels

Game tests install from the exported files, not the working folder.

1. **Static:** every file is present and matches its hash, and the archive manifests match the lock file.
2. **Server:** start headless, wait for `Done`, run a command, stop cleanly, and fail on any crash report.
3. **Client:** start on a virtual display, enter a new single-player world, load chunks and quit.
4. **Join:** the client connects to the test server, and the server log must confirm it.
5. **Performance:** measure tick times and memory under a fixed load, record a spark profile, and compare both with the baseline. Runs through `just profile`, not `just test`.

Each level has a timeout and saves its logs. Test servers listen only on `127.0.0.1`, because they turn off account checks for the offline test player. The offline player is for automated tests only.

## Tools

| Tool | Version | Use |
|---|---|---|
| [Pakku](https://github.com/juraj-hrivnak/Pakku) | 1.6.0 | Pack management |
| [HeadlessMC](https://github.com/headlesshq/headlessmc) | 3.0.0-RC9 | Launch client and server. Release candidate, so pin version and checksum |
| [mc-runtime-test-mod](https://github.com/headlesshq/mc-runtime-test-mod) | 5.1.0 | Single-player test |
| [hmc-specifics](https://github.com/headlesshq/hmc-specifics) | 3.0.1 | Client control for the join test |
| [spark](https://modrinth.com/mod/spark) | 1.10.124 | Records profiles in level 5 |
| Questy (`~/.t3/projects/questy`) | latest local build | Controls spark, ranks mods by cost, compares runs |
| Xvfb | installed | Virtual display. Preferred over HeadlessMC's no-render mode because it exercises rendering mods |

These mods go only into `.run/`, never into a pack. Levels 1 to 4 run without spark and Questy, so they test exactly what players get.

## Build order

### 1. Allow client and server runs

**Cause of the denied run:** the permission rule `shell(nohup:*)` in the agent pack's `settings/permissions-claude.yaml`. The command used `nohup` to put the server in the background. No hook blocked it: `bash-guard.sh` passed every launch command below when tested, so the hooks need no edits.

**Edit:** add `.agnostic-ai/settings/minecraft-testing.yaml`. Settings specs merge, so this adds to the pack's rules and pack updates keep working.

```yaml
permissions:
  allow:
    - shell(bin/pakku:*)
    - shell(bin/hmc:*)
    - shell(bin/questy:*)
    - shell(just new:*)
    - shell(just fetch:*)
    - shell(just check:*)
    - shell(just export:*)
    - shell(just server:*)
    - shell(just client:*)
    - shell(just test:*)
    - shell(just test-all:*)
    - shell(just profile:*)
    - shell(just profile-compare:*)
    - shell(just inspect:*)
```

Then run `agnostic-ai sync --plan`, `agnostic-ai sync` and `agnostic-ai sync --check`. Restart the agent session if it does not pick up the new rules.

**Keep the `nohup` rule.** The test scripts start the server as a child process, wait for it and always stop it, so they need no detached processes and leave no stray servers. Lifting the rule would mean replacing the whole `permissions-claude` spec with a project copy, which would stop receiving pack updates.

**Limits:**

- The rules reach Claude Code and OpenCode. The trial sync changed nothing for Codex or Pi, so those follow their own approval settings.
- `bash-guard.sh` blocks `find` without `-maxdepth`. That applies to commands an agent types, not to code inside scripts.

**Done when:** an agent can start and stop a test server and client through these commands without a denial. The full proof comes in steps 5 and 6.

### 2. Toolchain

- Add `mise.toml` pinning Pakku and Java 21, plus `bin/pakku` and `bin/hmc`.
- Done when both wrappers report the pinned versions.

### 3. CurseForge key

- Collect the key through a private input card, never in chat.
- Store it in `.env` with mode 600, single-quoted because keys contain `$`. Only `bin/pakku` loads it.
- `write-guard.sh` blocks agents from editing `.env` with the Write and Edit tools. Keep that rule and have a small setup script write the file from the card's output.
- Done when a real CurseForge lookup works and `git status` does not show `.env`.

### 4. Pack template and build commands

- Add `templates/pack/`, `just new`, `fetch`, `check` and `export`.
- Done when a throwaway multiplatform pack exports a CurseForge zip, an `.mrpack` and a server pack.

### 5. Server

- Add the shared server harness, `just server` and test level 2.

### 6. Client

- Add `just client` and test levels 3 and 4.

### 7. Performance (level 5)

**Questy jar:** every `just profile` and `just inspect` run copies the newest jar from Questy's `questy-mod/build/libs/`. Nothing is pinned.

- The folder defaults to `~/.t3/projects/questy` and can be changed with `QUESTY_DIR`.
- The scripts do not run Questy's Gradle build. They stop if there is no jar, and warn if Questy's source is newer than the jar.
- Each report records the jar's checksum and version, plus the spark, loader and pack versions. `just profile-compare` warns when the Questy build differs from the baseline's, because the change may then come from Questy and not the pack.

**Run:**

1. Install the exported server pack in `.run/`, then add spark and Questy.
2. Create a normal world from a fixed seed. The flat world used by the smoke tests would hide world generation and mob costs.
3. Start with spark's background profiler off (`SPARK_BACKGROUND_PROFILER=false`), then warm up.
4. Apply the same load each time through the server console: generate and force-load a fixed area.
5. Measure with `questy_perf_measure`. Record the spark profile in a separate window, so profiling does not skew the measurement.
6. Save the profile and report in `.perf/<slug>/`, and compare them with the baseline there.

**Rules:**

- Drive spark only through Questy, which never uploads. Stopping spark's profiler by hand uploads the result unless `--save-to-file` is given.
- Questy listens only on `127.0.0.1`, on a free port chosen per run. `just inspect` prints the address.
- Slowdowns are warnings at first. Set limits once repeated runs show how much results vary.
- Baselines are per machine, so they are not committed.

**Reuse:** adapt Questy's `questy-mod/scripts/server_harness.py`, which already handles ports, startup, clean shutdown and MCP calls. Build it in step 5 so all server tests share it.

**Limits:**

- Questy supports only Minecraft 1.21.1 on NeoForge. Other packs use spark alone, through the console with `--save-to-file`, and get no per-mod comparison.
- Questy's check on a real modpack (`questy-eme.5`) is still open, so expect to find problems in Questy here too.
- Questy cannot change configs or run commands yet (`questy-eme.9`), so the scripts do that.
- FPS is not measured. Profile the client by hand with `/sparkc` in a normal window.

**Done when:** two runs of an unchanged pack give similar results, and a run with a deliberately heavier load is reported as slower.

### 8. Agent instructions

- Add the defaults, commands and rules to `.agnostic-ai/AGNOSTIC_AI.md`, and the main commands to `t3.json`.
- Correct the Pakku skill's notes on the environment variable and exit codes, then commit the skill, which is currently untracked.

### 9. Acceptance

- Two throwaway packs pass `just test-all`.
- A deliberately broken pack fails it.
- `just profile` and `just profile-compare` work on one of them.
- No export contains spark, Questy or a test mod that the pack did not add itself.
- Remove the throwaway packs.

GitHub Actions can reuse the same commands later, except level 5, which needs the local Questy build. It is not part of this plan.

## Limits and risks

- **CurseForge export:** its manifest is checked, but the client test uses the Modrinth export. Import the CurseForge zip by hand before each release.
- **Coverage:** these tests catch crashes and failed joins, not balance, quests or visual glitches.
- **Questy stays out of exports:** it starts a local server with no login, and it is private and all rights reserved.
- **Licences:** a mod found on only one platform is bundled into the other export only if its licence allows it.
- **Other Minecraft versions:** hmc-specifics does not support 1.20.1–1.20.4, so packs on those versions skip the join test.
- **Disk space:** `/home` had 30 GB free (97% full) on 2026-12-23. Each pack needs its own test instances.
- **Existing key:** `~/.pakku/credentials` already holds a CurseForge key and is readable by other users on this machine. `chmod 600` would fix that. It is outside this repo, so it needs the owner's OK.
