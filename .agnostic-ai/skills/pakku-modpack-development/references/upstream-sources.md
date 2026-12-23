# Upstream source map and verification notes

Research baseline: Pakku repository default branch at commit `2f9d5ac5f1cf8967262ba0be1e20a9ff540e3e79` as retrieved during this skill update. The upstream changelog at that revision documents v1.6.0 and the native fork feature. Always re-check the live repository and installed CLI before relying on a version-sensitive detail.

## Primary sources

- Pakku repository: https://github.com/juraj-hrivnak/Pakku
- Official documentation: https://juraj-hrivnak.github.io/Pakku/
- Changelog: https://github.com/juraj-hrivnak/Pakku/blob/main/CHANGELOG.md
- Forking guide in source tree: https://github.com/juraj-hrivnak/Pakku/blob/main/docs/topics/Forking-a-Modpack.md
- Config file guide: https://github.com/juraj-hrivnak/Pakku/blob/main/docs/topics/Config-File.md
- Lock file guide: https://github.com/juraj-hrivnak/Pakku/blob/main/docs/topics/Lock-File.md
- Update strategy guide: https://github.com/juraj-hrivnak/Pakku/blob/main/docs/topics/Changing-Project-s-Update-Strategy.md
- Project override guide: https://github.com/juraj-hrivnak/Pakku/blob/main/docs/topics/Overriding-Projects-Properties.md
- Manual override guide: https://github.com/juraj-hrivnak/Pakku/blob/main/docs/topics/Adding-Overrides.md
- Project management guide: https://github.com/juraj-hrivnak/Pakku/blob/main/docs/topics/Managing-Projects.md
- Setup/import/migration guide: https://github.com/juraj-hrivnak/Pakku/blob/main/docs/topics/Setting-Up-a-Modpack.md
- Remote command guide: https://juraj-hrivnak.github.io/Pakku/pakku-remote.html
- Export guide: https://juraj-hrivnak.github.io/Pakku/exporting-a-modpack.html

## Source files inspected

- `pakku-core/src/main/kotlin/teksturepako/pakku/cli/cmd/Fork.kt`: fork init/sync/show/unset/promote/exclude/include options, validation, Git operations, parent metadata, ignore behavior, and SHA-256 recording.
- `pakku-core/src/main/kotlin/teksturepako/pakku/api/data/Fork.kt`: parent paths, hashing, and fork-parent lock composition.
- `pakku-core/src/main/kotlin/teksturepako/pakku/api/data/ConfigFile.kt`: parent metadata, excludes, project configuration schema, override lists, and per-project properties.
- `pakku-core/src/main/kotlin/teksturepako/pakku/api/data/LockFile.kt`: lock schema, project identity matching, dependency links, and local/parent merge behavior.
- `pakku-core/src/main/kotlin/teksturepako/pakku/cli/cmd/CfgPrj.kt`: exact project config option types, including enum and boolean values.

## Version-sensitive findings

- v1.6.0 adds native `pakku fork`; do not assume earlier binaries expose it.
- v1.6.0 remote update no longer cleans old files/configs.
- v1.5.0 makes `pakku sync` ignore manual overrides.
- v1.4.0 adds `FLEXVER` and `export_server_side_projects_to_client`.
- v1.0.0 requires a user-provided CurseForge API key and moves project property configuration to `pakku cfg prj`; old `pakku set` project options were removed.

## Evidence discipline

This skill distinguishes:
- **Documented behavior**: described by official docs/changelog.
- **Source-confirmed behavior**: additionally inspected in the implementation.
- **Recommended workflow**: operational advice authored for modpack maintainers, not a Pakku guarantee.

Do not turn recommendations into claims about Pakku internals. If a later Pakku release changes source or documentation, update this reference map and the affected operational guides.
