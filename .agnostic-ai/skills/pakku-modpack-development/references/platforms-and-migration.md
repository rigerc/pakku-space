# CurseForge, Modrinth, GitHub projects, and pack migration

## Pack targets

Pakku supports targets:
- `curseforge`
- `modrinth`
- `multiplatform`

The lock file records the target, Minecraft versions, loader versions, and projects. Use `pakku set` for target/game-version/loader changes and `pakku init` for a new project baseline.

## Cross-platform project mapping

A multiplatform pack must resolve each selected project on each target platform. Similar names do not prove project equivalence.

Current docs show `pakku add prj` with explicit `--cf`, `--mr`, and `--gh` selectors. For example:

```sh
pakku add prj --cf ferritecore --mr ferrite-core
```

Before mapping:
1. Verify the projects are the same upstream mod or intended equivalent.
2. Verify each platform release supports the same Minecraft and loader baseline.
3. Compare dependencies and release dates.
4. Check client/server environment metadata.
5. Verify the exported manifests refer to valid downloadable project files.

If a project is only available on one platform, do not fabricate a counterpart. Decide whether the pack can omit it on the other platform, whether a GitHub release is suitable, or whether the pack should not claim parity.

## CurseForge credentials

Pakku v1.0.0 changed CurseForge API access to require the user's own API key. Configure it using the documented credentials command:

```sh
pakku credentials set --cf-api-key '<key>'
```

Pakku 1.6.0 also reads the key from the `CURSEFORGE_API_KEY` environment variable. This is in its source (`Main.kt`) but not in its docs, so verify it on other versions. `pakku init` looks only at the stored credentials and can still prompt when the variable is set.

Use the official CurseForge for Studios developer console to obtain a key. Never store it in the public pack repository, manifest, config override, or CI log. If a key has leaked, revoke/rotate it with the provider.

## GitHub projects and access

Pakku supports GitHub projects with releases. Current docs/changelog describe adding `owner/repo` and selecting a tag with `@tag`. GitHub project files are handled differently by exports:
- CurseForge exports GitHub projects through overrides.
- Modrinth exports GitHub projects into `modrinth.index.json` with generated SHA-512 and SHA-1 hashes.
- Pakku determines GitHub redistributability from the repository SPDX license; missing license is treated as ARR.
- GitHub projects default to side BOTH unless overridden.

A GitHub token can be configured with `pakku credentials set --gh-access-token '<token>'` or the `GITHUB_ACCESS_TOKEN` environment variable. Treat it as a secret. Do not assume a repository's public availability means its release assets may be redistributed.

## Export formats

Official docs describe:
- CurseForge ZIP under `build/curseforge/`.
- Modrinth `.mrpack` under `build/modrinth/`.
- ServerPack ZIP under `build/serverpack/`.

The `--no-server` option exports without server-side content (and skips the ServerPack export). Review current docs for the precise behavior of the installed release.

For each target:
1. Export.
2. Inspect archive contents and manifest.
3. Confirm project identifiers, versions, download URLs, and hashes.
4. Check overrides and client/server classification.
5. Install from the artifact in a clean launcher/server environment.

## Import and platform migration

Pakku's import workflow accepts:
- CurseForge modpack ZIP or its `manifest.json`.
- Modrinth `.mrpack` or its `modrinth.index.json`.

Import resolves project records; it does not automatically copy all overrides. Copy and classify overrides manually, then add them to `pakku.json` using the correct override list.

For cross-platform migration:
1. Initialize a new pack with the desired target (or `multiplatform`).
2. Import the source platform archive/manifest.
3. Review projects that cannot be mapped or resolved.
4. Copy source overrides and configuration intentionally.
5. Reconcile client/server sides and project availability.
6. Test each target export independently.

Do not overwrite the source archive or source pack directory during migration. Keep a clean copy for comparison and rollback.

## Redistribution and legal constraints

Pakku's `redistributable` project property is metadata for export decisions, not a license grant. A project may be available from CurseForge, Modrinth, or GitHub while still imposing restrictions on redistribution. Verify the mod author's current license and platform terms before bundling binaries or publishing an export. If uncertain, prefer platform manifest references or exclude the project from redistribution pending permission, according to the platform's allowed workflow.
