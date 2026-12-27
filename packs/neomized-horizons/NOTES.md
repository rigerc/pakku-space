# Notes

What the generated README.md cannot say about this pack.

Imported from `Neomized-Horizons-ver-1.0.0.zip`, [Neomized Horizons](https://www.curseforge.com/minecraft/modpacks/neomized-horizons) by Hungryman567. The archive names no version, so 1.0.0 comes from its file name.

## Licence

- `LICENSE.txt` in `.pakku/overrides` must stay in every copy.
- Public pages of this pack must say "Based on Neomized by Hungryman567", with a link to the [original Neomized project page](https://www.curseforge.com/minecraft/modpacks/neomized). `site.json` does that for the public site: keep its tagline and links.

## Decisions

- The pack targets CurseForge only. Custom Nether Portals exists only there, and its author turned off third-party downloads, so a Modrinth export cannot include it. Its jar declares Apache 2.0. The server pack contains the jar, so settle this before publishing that archive.
- The lock file keeps Modrinth files too. To export for Modrinth, remove Custom Nether Portals or get permission, then run `bin/pakku neomized-horizons set --target multiplatform`. Configured and Jade Farmer's Delight Compatibility would be bundled there (LGPL-3.0 and MIT).
- All mods are at the versions in the archive, on both platforms. Only Forgematica differs: 0.4.2 on Modrinth, because its 0.4.3 release there lists the sources jar as the main file.
- `export_server_side_projects_to_client` is on. Pakku marks Configured, Crash Exploit Fixer and WorldEdit as server-only, but the archive also gives them to the client.
- The archive's unpacked `ComplementaryReimagined` and `ComplementaryUnbound` folders with Euphoria Patches are left out. The Euphoria Patches licence forbids direct redistribution. The Euphoria Patcher mod makes the Unbound one, which is the default shader. The Reimagined one needs Complementary Reimagined added to the pack.
- `customSchematicBaseDirectory` is removed from `config/litematica.json`. It held a folder on the original author's computer, and the setting that uses it is off.

## Tests

- 2026-12-26: `just check` and `just test --only server` passed.
- 2026-12-27: `just check` and `just test` passed, server and client.
