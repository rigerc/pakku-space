# Test Pack

LunarShore's optimization mods with Create, Forgeweave and Oritech, to try out and measure optimization mods in a pack that starts quickly. The [plan](../../docs/plans/test-pack.md) lists every mod by purpose.

**Do not publish the Modrinth archive or the server pack.** They contain Leaky, Recipe Essentials, Structure Essentials, Fix GPU Memory Leak and Cupboard, which are All Rights Reserved.

## Decisions

- JEI is added because the recipes of the three content mods are hard to find without it.
- Distant Horizons is left out. It draws and generates far more terrain, which would hide what the other mods do.
- Shaders are left out, and with them Iris and CreateBetterFps, which mainly helps with shaders.
- Reese's Sodium Options, Model Gap Fix, Load My Tags and FastQuit are left out because they do not make the game faster.
- `export_server_side_projects_to_client` is on. Pakku marks Noisium, Despawn Tweaks and Structure Layout Optimizer as server-only, but singleplayer worlds need them too.
- C2ME and Noisium are only on Modrinth. AllTheLeaks and the five mods named above are only on CurseForge. The other platform's archive contains their jars.
- Athena and Resourceful Config were added with the project of each platform named. Pakku does not link them by itself. Resourceful Config also needed its exact CurseForge file, 6467772.
- All mods use their default settings.

## Good to know

- Leaky deletes large piles of dropped items: 300 item entities after a delay, 1000 at once. Machines that spill items can reach that. `/leaky deletionHistory` restores them.
- C2ME only has alpha versions for Minecraft 1.21.1. Suspect it first when chunks fail to load or save.

## Results

`just profile` on 2026-12-25, one run each, the same mods apart from the optimization mods and their libraries:

| Server | Without | With | Change |
|---|---|---|---|
| Average tick | 6.17 ms | 4.42 ms | -28 % |
| 95 % of ticks below | 11.78 ms | 8.99 ms | -24 % |
| Garbage collection pauses in 60 s | 173 ms | 94 ms | -46 % |
| Memory allocated per second | 164 MB | 68 MB | -59 % |
| Peak memory | 1595 MB | 1326 MB | -17 % |
| Start | 23.3 s | 17.1 s | -27 % |

The FPS were not measured.

## Not tested yet

- The client. HeadlessMC had no login where the test ran, and Sodium does not start without rendering.
- Playing: a Create machine, a Forgeweave tool and an Oritech machine in a world.
