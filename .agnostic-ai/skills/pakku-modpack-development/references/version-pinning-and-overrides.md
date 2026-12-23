# Version pinning and project overrides

## Two different kinds of pinning

Do not conflate:

1. **Selection pin**: select an exact provider file/version when adding a project.
2. **Update-policy pin**: prevent Pakku from selecting a newer release during later update operations.

For the initial selection, current Pakku docs support:
- CurseForge: `project-slug:file-id`
- Modrinth: `project-slug:version-id`
- GitHub: `owner/repo@tag`

For update-policy pinning, set the project's `update_strategy` to `NONE`.

## Update strategies

Official documentation/changelog identifies:
- `LATEST`: default; uses file publication date to choose the latest release.
- `FLEXVER`: introduced in Pakku 1.4.0; uses FlexVer parsing of filenames, useful when publication timestamps are delayed or misleading.
- `NONE`: prevents the project from updating.

Confirm accepted enum values with the installed CLI and docs. Do not invent custom strategies or assume a project provider implements version ordering identically.

Example from the documented config model:

```json
{
  "projects": {
    "jei": {
      "update_strategy": "NONE"
    }
  }
}
```

Or use the documented project configuration command (check option argument order in local help):

```sh
pakku cfg prj --update-strategy NONE jei
```

Pin critical libraries, world-generation mods, content mods with breaking migrations, and any project whose latest release has not passed the pack's test matrix. Do not pin every project indiscriminately: create a scheduled review process so pinned projects do not become abandoned or insecure.

## Controlled update policy

Recommended policy:
- Production/stable branch: pin high-risk projects and update only through reviewed batches.
- Development branch: permit selected updates, then validate.
- CI: use a known Pakku release and a committed project state.
- Release: capture the exact resulting lock file and export artifact.

When reviewing an update:
1. Check release notes and game/loader support.
2. Review dependency changes.
3. Check whether the project changes registries, world generation, saved data, or network protocol.
4. Update one logical group.
5. Inspect `pakku diff` and `pakku status`.
6. Run client, server, and world regression tests.
7. Keep a rollback commit and previous export.

## Per-project configuration model

The current `pakku.json` project config supports these properties:

| Property | Meaning |
|---|---|
| `type` | Project type |
| `side` | CLIENT, SERVER, BOTH, or unspecified |
| `update_strategy` | Update selection strategy |
| `redistributable` | Whether Pakku should treat the project as redistributable |
| `subpath` | Destination subpath |
| `aliases` | Additional project identifiers |
| `export` | Whether to include the project in exports |

Project selectors in the config may be slugs, names, IDs, or filenames. Prefer a stable canonical selector and verify it resolves to exactly one intended project.

Example:

```json
{
  "projects": {
    "jei": {
      "side": "CLIENT",
      "update_strategy": "NONE"
    },
    "spark": {
      "export": false
    }
  }
}
```

Do not override `redistributable` to true merely to silence a warning. Only do so when the project owner/license and distribution platform explicitly permit redistribution. The config flag changes Pakku's metadata/behavior; it does not grant legal permission.

## Project side and export behavior

Pakku supports CLIENT, SERVER, BOTH, and unspecified side metadata. Unspecified is treated as BOTH in the documented model.

Since 1.4.0, `export_server_side_projects_to_client` controls treatment of SERVER-side projects in client exports:
- Default false for new packs: CurseForge excludes SERVER projects from its client manifest; Modrinth can include them with client environment marked unsupported.
- true: includes projects regardless of side, preserving older behavior.

CurseForge does not offer the same environment fields as Modrinth, so the two exports cannot always represent side metadata identically. Validate both output archives.

## Overrides

Three config lists identify pack files to include:
- `overrides`
- `server_overrides`
- `client_overrides`

Manual override directories are under `.pakku/overrides`, `.pakku/server-overrides`, and `.pakku/client-overrides`. Configured override globs use documented patterns including `*`, `**`, `?`, bracket expressions, brace alternatives, and leading `!` to exclude paths matched earlier.

Examples:

```json
{
  "overrides": ["config", "scripts/**", "README.md"],
  "server_overrides": ["ops/**", "server.properties"],
  "client_overrides": ["resourcepacks/**", "options.txt"]
}
```

Use only paths and patterns supported by the installed version. Review the export contents to ensure secrets, local saves, logs, caches, and machine-specific settings are not shipped.

## Export filtering

A project may be deliberately excluded from export using `export: false`. This is not the same as removing it from the development lock file. Document why it remains in the development environment but is omitted from a player-facing package.

After changing side, redistributability, export, or overrides:
1. Inspect `pakku.json`.
2. Run `pakku status` and `pakku ls`.
3. Export each target.
4. Inspect CurseForge, Modrinth, and server-pack contents as applicable.
5. Verify client/server behavior in clean instances.
