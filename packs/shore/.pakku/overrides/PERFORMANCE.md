# Shore: memory, Java arguments and optimizations

Minecraft 1.21.1, NeoForge 21.1.268, Java 21.

## Set these in your launcher

A Modrinth pack file cannot carry memory or Java settings, so add them yourself.

**Memory:** 10240 MB (8-10 GB). With 4 GB the game froze for up to 52 seconds.

**Java arguments:**

```
-XX:ReservedCodeCacheSize=512m -XX:-G1UseAdaptiveIHOP -XX:InitiatingHeapOccupancyPercent=60
```

If your launcher has no memory setting, also add `-Xmx10240m`.

| Argument | Why |
|---|---|
| `-Xmx10240m` | Maximum memory. About 5 GB stays in use all the time. |
| `-XX:ReservedCodeCacheSize=512m` | Room for compiled code. The default 240 MB is almost full with this many mods, which keeps triggering the garbage collector. |
| `-XX:-G1UseAdaptiveIHOP` | Makes Java use the fixed value below instead of choosing its own. |
| `-XX:InitiatingHeapOccupancyPercent=60` | Starts garbage collector marking at 60 % memory use instead of 45 %. |

Together, the last three cut garbage collector marking from about every 15 seconds to every 32-43 seconds.
They reduce background CPU work; no better tick times were measured from them.
They are for the G1 garbage collector, Java's default. Do not combine them with ZGC or with "Aikar's flags".

## What the pack already does

| Change | Effect |
|---|---|
| C2ME | Generates chunks more than twice as fast: 1,089 chunks in 19-24 s instead of 48-52 s |
| Distant Horizons: 2 threads, radius 128 chunks | A quarter of the area of radius 256; in a new world it was filled in after about 8 minutes |
| Distant Horizons: `surfaceRegenMaxDistancePercent` 0.25 | Less second-pass terrain work |
| Simulation distance 8 (new installs) | Fewer active chunks. Farms and machines more than 8 chunks away stop |
| KubeJS web server off | It used almost a full CPU core for nothing |
| Ragdoll debug logging off | Less log writing |

Measured on a Ryzen 5 3600, RTX 3070 and 32 GB RAM. Your numbers will differ.

Other performance mods included: Sodium, Lithium, FerriteCore, ModernFix, ImmediatelyFast, Entity Culling, Fast Noise,
Clumps, Create Better FPS, AllTheLeaks and GPU Memory Leak Fix.

## If you want to change something

- **Distant terrain fills in too slowly:** raise the Distant Horizons thread count. It costs CPU while you play.
- **Low frame rate:** lower the render distance to 8 first, then try without shaders.
- **Far-away farms stop:** raise the simulation distance. It costs tick time.
- **Leave ModernFix's `mixin.perf.optimize_surface_rules` on.** Turning it off made chunk generation about 25 % slower.
- **Do not add Worn Path.** The game does not start with Worn Path 1.6.1 and C2ME together.
- **Back up your worlds.** C2ME is an alpha version and also handles saving chunks.
