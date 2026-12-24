# Validation and troubleshooting

## Validation matrix

Use the relevant rows for the pack's claims. Record the environment, exact versions, steps, result, and log location.

| Test | Client pack | Server pack |
|---|---:|---:|
| Dependency/project resolution | Required | Required |
| Clean installation/startup | Required | Required |
| New-world creation | Required | Required |
| Existing-world upgrade | If upgrades are supported | If upgrades are supported |
| Core gameplay/progression | Required | Required |
| Dedicated-server startup | If multiplayer is claimed | Required |
| Client connection | If multiplayer is claimed | Required |
| Client/server mod parity | If multiplayer is claimed | Required |
| Export/install test | Required for release | Required for release |
| Log review | Required | Required |

A test is not passed merely because a command returned exit code zero. Confirm the intended outcome.

## Minimal bug report

Collect:
- Minecraft version.
- Java runtime version.
- Loader and loader version.
- Pakku version.
- Modpack revision or export version.
- Operating system and relevant hardware.
- Client or dedicated server.
- Steps to reproduce.
- Expected and actual behavior.
- Full log/crash report, with secrets and personal paths redacted.
- Whether the issue reproduces in a clean instance.

## Startup or crash failure

1. Find the first meaningful exception in the log.
2. Separate the root cause from follow-on errors.
3. Check Java, game, loader, and mod version compatibility.
4. Check missing or incompatible dependencies.
5. Check config parsing and changed config schemas.
6. Check known project conflicts and release notes.
7. Reproduce with a minimal project set if possible.
8. Change one variable at a time and retest.

Do not immediately blame the last mod listed in a crash report; load order and stack traces can be misleading.

## Missing dependency or resolution failure

- Verify the canonical project and platform.
- Verify that a release exists for the exact game version and loader.
- Check required dependency versions and release channels.
- Review Pakku's resolution output.
- Avoid manually downloading a similarly named JAR as a workaround.
- Re-run the project inspection and startup tests after correction.

## Client/server mismatch

- Check whether the mod is client-only, server-only, or required on both sides.
- Compare Minecraft and loader versions.
- Compare required project versions.
- Review network synchronization and server config.
- Test a clean dedicated server, not only an integrated single-player world.

## World corruption or missing content

Stop testing on the only copy of the world. Preserve a backup first.

Investigate:
- Removed blocks/items/entities/dimensions.
- Changed registry identifiers.
- World-generation changes.
- Data migration notes.
- Config changes affecting saved data.

Use a copy of the world for recovery experiments. Do not claim a safe downgrade unless the mod and data formats explicitly support it.

## Performance regression

Collect comparable measurements before and after the change:
- Client frame times/FPS and stutter reproduction.
- Server MSPT/tick duration.
- Memory use and garbage collection.
- Chunk generation/load behavior.
- Entity and block-entity counts.
- Relevant profiler output.

Change one logical group at a time. Avoid recommending arbitrary RAM allocation increases as a universal fix.

## Export and distribution failure

- Inspect Pakku export output. Exit status 0 does not prove success: Pakku 1.6.0 returns it even without a lock file.
- Check required metadata and project references.
- Inspect archive contents.
- Confirm platform-specific export format and current policies.
- Confirm that redistributed binaries are permitted.
- Test installation from the generated artifact in a clean environment.

## Completion report

For every significant validation run, report:
- Tests executed.
- Tests passed/failed.
- Environment and versions.
- Known limitations.
- Tests not performed and why.
- Relevant logs/artifacts.
- Rollback recommendation if the change is risky.
