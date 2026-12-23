# Modpack design and development workflow

## 1. Define the product

Write a short design brief before choosing mods:

- Pack name and one-sentence premise.
- Intended audience and player count.
- Minecraft version and loader.
- Client-only, server, or both.
- Core gameplay loop and progression.
- Must-have features and explicit exclusions.
- Distribution platforms.
- Target hardware and performance expectations.
- Expected world lifetime and upgrade policy.

Separate hard constraints from preferences. A loader or game-version constraint is a hard compatibility boundary; a preferred feature may have alternatives.

## 2. Build a compatibility ledger

Maintain a table for every candidate or installed project:

| Field | Record |
|---|---|
| Project | Canonical title and official URL |
| Platform | Modrinth, CurseForge, or both |
| Project/release ID | Exact identifier where available |
| Game versions | Explicit supported range |
| Loader | Supported loader(s) |
| Release | Exact selected version and channel |
| Side | Client, server, both, unknown |
| Dependencies | Required and optional |
| Conflicts | Known incompatibilities/overlap |
| License | Redistribution conditions |
| Decision | Required, optional, rejected, pending |
| Evidence | Source and date checked |

Do not treat unknown as compatible. Mark missing evidence as pending.

## 3. Stage the pack in layers

Recommended implementation order:

1. Establish Minecraft, Java, and loader baseline.
2. Add essential APIs/libraries.
3. Add core gameplay and progression.
4. Add world generation and dimensions.
5. Add content systems (technology, magic, exploration, etc.).
6. Add quality-of-life and UI.
7. Add performance tools after compatibility review.
8. Add client-only enhancements.
9. Add server administration and operational tools.

After each layer:
- Review Pakku's project and dependency changes.
- Start the game or run the most relevant available validation.
- Inspect logs.
- Commit a known-good checkpoint.

## 4. Control scope and interaction

For every proposed mod, explain:
- Which player problem or design goal it solves.
- Whether it duplicates another mod.
- Whether it adds a new progression system.
- Its dependency and compatibility footprint.
- Its client/server impact.
- Its expected performance and world-generation cost.

Avoid stacking multiple mods that change the same recipes, world generation, rendering pipeline, or progression without a deliberate integration design.

## 5. Treat world generation as an early decision

World-generation and dimension mods can have irreversible consequences for existing worlds.

Before adding or removing them:
- Review dimension, biome, structure, and feature compatibility.
- Decide whether the pack targets new worlds only.
- Test new-world creation.
- Test exploration into new chunks.
- Record whether existing worlds are supported.
- Back up worlds before release upgrades.

Do not promise that changing world-generation mods will retrofit already-generated chunks.

## 6. Progression and balance

Map major progression gates and resource loops. Check:
- Required materials and acquisition methods.
- Recipe duplication or bypasses.
- Renewable versus finite resources.
- Early-game bottlenecks.
- Multiplayer economy and fairness.
- Difficulty curve and player onboarding.
- Whether quests/documentation match actual recipes and mechanics.

If a change alters a recipe, loot table, spawn, or progression gate, test both the intended route and obvious bypasses.

## 7. Config and data ownership

Classify files into:
- Pack defaults shipped to players.
- Server/world configuration.
- Client preferences.
- Local-only generated state.
- Secrets or credentials (never commit).

Document each intentional override with its rationale and affected mod/version. Preserve player data and avoid overwriting local preferences during updates.

## 8. Pakku operation discipline

Use Pakku's documented command families for initialization, import, add/remove, update, inspection, diff, fetch/sync, remote installation, and export.

Before using a command, consult [command-reference.md](command-reference.md) and the installed command's help. The reference intentionally does not invent flags or argument syntax.

## 9. Release channels

Keep development and release changes distinct:
- Development: experiments and candidate updates.
- Staging: complete integration and multiplayer validation.
- Stable: tested and distributable artifacts.

Promote a change only after its compatibility evidence and test results are recorded. Keep the prior stable source revision and export available for rollback.
