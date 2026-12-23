# Neomized Horizons

Imported from [Neomized Horizons 1.0.0](https://www.curseforge.com/minecraft/modpacks/neomized-horizons/files/10515317) by Hungryman567 on CurseForge.

If this pack or one based on it is published, its public description must say "Based on Neomized by Hungryman567" with a link to the Neomized project page, and `LICENSE.txt` must stay in it. See `.pakku/overrides/LICENSE.txt`.

## Decisions

- The CurseForge files are exactly those of the original. The version is set to 1.0.0 by hand, because the original's manifest has none.
- Eleven projects have another name on Modrinth, such as FPS Overlay (`fps-overlay`) and Presence Footsteps (`pf-neoforge`). They were linked by hand, after checking that the files are identical.
- Forgematica is pinned (`update_strategy: NONE`) to 0.4.2 on Modrinth and 0.4.3 on CurseForge. Its 0.4.3 release on Modrinth lists the sources jar as the main file, and Pakku would ship that.
- Custom Nether Portals is only on CurseForge, and its author does not allow redistribution. It cannot be in the Modrinth export, so `just check` fails until that is resolved.
