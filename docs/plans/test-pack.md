# Plan: test-pack, LunarShore's optimization mods with three content mods

Status: steps 1 to 4 done on 2026-12-25. In step 5 the server passed and is 28 % faster per tick; the client test still needs a login (`bin/hmc account login`), and nothing was tried by hand. Step 6 is not started. Decided by the owner: no Distant Horizons and no shaders. Results are in the [pack's notes](../../packs/test-pack/NOTES.md).

## Goal

A small pack, `packs/test-pack`, with the optimization mods of LunarShore plus Create, Forgeweave and Oritech. It starts faster than LunarShore's 360 mods, so it suits trying out and measuring optimization mods.

| Setting | Value |
|---|---|
| Minecraft, loader, Java | 1.21.1, NeoForge 21.1.268, Java 21. The same as LunarShore and the default of `just new` |
| Platforms | CurseForge and Modrinth |
| Sides | Client and server |
| Size | 35 projects: 3 content mods, 23 optimization mods, JEI and 8 libraries |
| Use | Private. See "Licences" before publishing it |

## Mods

### Content

| Mod | Version found | Brings along |
|---|---|---|
| Create | 6.0.10 | Nothing: Flywheel and Ponder are inside its jar |
| Forgeweave | 1.1.4 (LunarShore has 1.1.3) | Nothing |
| Oritech | 1.2.14 | Architectury, Athena, GeckoLib |
| JEI, not asked for | 19.76.1.484 | MezzConfig. Added because the recipes of all three mods are hard to find without it |

### Optimization

| Area | Mods |
|---|---|
| Rendering, client only | Sodium, Sodium Extra, Entity Culling, ImmediatelyFast, BadOptimizations, More Culling |
| Game logic and items | Lithium, Clumps, Leaky, Recipe Essentials, Despawn Tweaks |
| Chunks and world generation | C2ME, Noisium, Structure Layout Optimizer, Structure Essentials |
| Memory and loading | ModernFix, FerriteCore, Redirected, Quick Pack, AllTheLeaks, Fix GPU Memory Leak |
| Network | Krypton, Packet Fixer |

They need four libraries: Cloth Config, Cupboard, Resourceful Config and TxniLib.

All versions equal LunarShore's, except ModernFix: 5.29.1 instead of 5.29.0.

### Left out

| Mod of LunarShore | Why |
|---|---|
| Distant Horizons | Modrinth lists it under optimization, but it draws and generates far more terrain, which would hide what the other mods do |
| Iris, Colorwheel, shaders | Not optimization mods |
| CreateBetterFps | Its gain is with shaders, and its page asks for Iris |
| Reese's Sodium Options | Only another settings screen |
| Model Gap Fix, Load My Tags (LMFT), FastQuit | They fix looks, broken tags and waiting on exit, not speed |
| Sable Cleanup, Oritech Sable Compat | They need Sable, which this pack does not have |

## What is known about the combination

LunarShore passed `just test` on 2026-12-24, server and client, with all of these mods together. That is good evidence but no proof: LunarShore also has other mods, and two versions are newer here.

Its logs show overlaps that the mods solve themselves. Expect the same lines here:

- C2ME turns off three ModernFix options.
- Redirected skips changes that Lithium already made.
- C2ME may turn off some optimizations because Architectury listens to chunk saving. Oritech needs Architectury.

## Risks

| Risk | What to do |
|---|---|
| Leaky deletes items: a cluster of 300 item entities after a delay, 1000 at once. Create or Oritech machines that spill items can reach that | Keep the default. Raise it in `config/leaky.json` if a test needs large spills |
| Despawn Tweaks lets mobs that picked up items despawn | Keep. This changes the game slightly |
| C2ME has only alpha versions for 1.21.1 | Suspect it first when chunks fail to load or save |
| Noisium, Despawn Tweaks and Structure Layout Optimizer count as server-only, so singleplayer would miss them | Set `export_server_side_projects_to_client`, as LunarShore does |

## Licences

- Leaky, Recipe Essentials, Structure Essentials, Fix GPU Memory Leak and their library Cupboard are All Rights Reserved and exist only on CurseForge. The Modrinth export and the server pack contain their jars. **Do not publish those two archives** without checking the authors' terms.
- AllTheLeaks (MIT) is also only on CurseForge. C2ME and Noisium (LGPL) come from Modrinth only. Their licences allow bundling.

## Steps

### 1. Create the pack

```bash
just new test-pack
```

Then set in `packs/test-pack/pakku.json`: `"name": "Test Pack"` and `"export_server_side_projects_to_client": true`. Add a `site.json` with `{"listed": false}`, so that it stays off the public front page.

### 2. Add the content mods, then check

```bash
bin/pakku test-pack -y add create forgeweave oritech jei
bin/pakku test-pack -y rm -D athena-ctm
bin/pakku test-pack -y add -D prj --mr athena-ctm --cf athena
just check test-pack
just test test-pack --only server
```

Athena has another name on each platform. Pakku only links the two when it is added again after Oritech.

### 3. Measure without optimization mods

```bash
just profile test-pack --save-baseline
```

This is the only moment to get a "before" number, so do it before step 4.

### 4. Add the optimization mods

```bash
bin/pakku test-pack -y add prj --mr ferrite-core --cf ferritecore
bin/pakku test-pack -y add sodium sodium-extra entityculling immediatelyfast badoptimizations moreculling \
    lithium clumps despawn-tweaks c2me-neoforge noisium structure-layout-optimizer \
    modernfix redirected quick-pack krypton-fnp packet-fixer </dev/null
bin/pakku test-pack -y add leaky recipe-essentials-forge-fabric structure-essentials-forge-fabric \
    alltheleaks fix-gpu-memory-leak </dev/null
bin/pakku test-pack -y rm -D resourceful-config
bin/pakku test-pack -y add -D prj --cf resourceful-config:6467772 --mr resourceful-config
just check test-pack
```

- `</dev/null` answers Pakku's question about mods that exist on one platform only.
- Pakku finds no CurseForge file for Resourceful Config by itself. Add it again last, with the exact file number: added earlier, it loses that file again.
- Expect notes from `just check` about the 8 projects on one platform and about file names that differ only in `+` and `-`.

### 5. Test and compare

```bash
just test test-pack
just profile test-pack
just profile-compare test-pack
```

`just test` opens a game window for a few minutes. Read the chat messages at the end of its output.

Then try by hand, in one world: a Create machine running, a Forgeweave tool built at the Tool Station, and a powered Oritech machine. The tests only prove that the game starts. No client joins the server in them either.

If a start fails, remove the mods of one area from the table above at a time, chunks and world generation first.

### 6. Settings, only if they help

Start with every mod's defaults and the 10 GB of the template. LunarShore changes ModernFix (`config/modernfix-mixins.properties`), C2ME's `maxConcurrentChunkLoads` and the garbage collector. Its `NOTES.md` says that the effect of the last one was never measured. Copy one at a time, and keep it only if `just profile-compare` shows a gain.

### 7. Record it

Fill in the pack's `NOTES.md`: the mods left out, the ones on one platform, the licence warning and the results. Commit `pakku.json` and `pakku-lock.json` together.

## Done when

- `just check test-pack` and `just test test-pack` pass.
- The three content mods work in the world tried by hand.
- The comparison of step 5 is in `NOTES.md`, also if it shows no gain.
