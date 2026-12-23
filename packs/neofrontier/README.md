# NeoFrontier

Based on [NeoFrontier 2.0.7](https://modrinth.com/modpack/neofrontier/version/2.0.7) from Modrinth, without its quests and realms.

## Decisions

- The version is 2.0.7, as on Modrinth. The archive's own index says 2.0.3.
- Each mod's CurseForge file is pinned to the version in the Modrinth pack, because Pakku otherwise picks the newest one there.
- Removed: The Aether, The Twilight Forest and The Undergarden. `owo-lib` went with The Aether, the only mod that needed it.
- Removed: Ember's Questing with all quests, and the Nine Horizons portals mod with Custom Portal API Reforged.
- The `nine_horizons_core` datapack keeps only the Neo Origins races, the Curios slots and the general recipes. Its realms, boss locks, teams, relic rules and weekly unlocks are gone. So are the tags that limited three L_Ender's Cataclysm structures to those realms.
- The Valkyrie race uses `minecraft:feather` as its icon, because the original icon was an Aether item.
