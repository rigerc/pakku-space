# Pakku command reference

This is a compact map of commands documented by upstream Pakku. Exact options are version-dependent. Start with `pakku --help` and the relevant subcommand's help before scripting or performing destructive actions.

Official sources:
- Documentation: https://juraj-hrivnak.github.io/Pakku/
- Repository: https://github.com/juraj-hrivnak/Pakku
- Changelog: https://github.com/juraj-hrivnak/Pakku/blob/main/CHANGELOG.md

## Project and pack commands

| Command | Responsibility |
|---|---|
| `pakku init` | Initialize a pack |
| `pakku import <path>` | Import CurseForge ZIP/manifest or Modrinth MRPack/index |
| `pakku add` | Add projects and resolve dependencies |
| `pakku rm` | Remove projects with dependency checks |
| `pakku update` | Update selected projects or all projects |
| `pakku ls` | List resolved projects |
| `pakku insp` | Inspect project information |
| `pakku status` | Show pack status and available updates |
| `pakku diff <old-lock> <new-lock>` | Compare pack lock files |
| `pakku fetch` | Download managed project files and synchronize manual overrides into the pack directory |
| `pakku sync` | Reconcile local project files with Pakku metadata |
| `pakku export` | Export CurseForge, Modrinth, and/or server pack artifacts |

## Configuration and advanced operations

| Command | Responsibility |
|---|---|
| `pakku cfg` | Change pack metadata and project-type paths |
| `pakku cfg prj` | Configure per-project type, side, update strategy, redistributability, subpath, alias, or export |
| `pakku set` | Change target, Minecraft versions, and loader versions in the lock file |
| `pakku link <projectout> <projectin>` | Link one project to another |
| `pakku credentials` | Manage stored API credentials |
| `pakku remote` | Install a pack from a Git URL |
| `pakku remote update` | Update an installed remote pack |
| `pakku fork` | Manage a downstream fork of a Git-hosted Pakku pack |

## Common project selectors

Current docs describe:
- CurseForge: slug or project ID; `<slug>:<file_id>` selects a specific file.
- Modrinth: slug or project ID; `<slug>:<version_id>` selects a specific version.
- GitHub: `<owner>/<repo>` or repository URL; `<owner>/<repo>@<tag>` selects a release tag.
- Explicit provider mapping: `pakku add prj --cf <slug-or-id> --mr <slug-or-id>`.
- `pakku add prj` also supports `--gh` and project `--type`.

The exact selectors are not interchangeable. Do not copy sample IDs from docs without verifying the project and release.

## Update strategies

Current docs/changelog describe `LATEST` (default), `FLEXVER` (filename FlexVer parsing, introduced in 1.4.0), and `NONE` (no automatic updates). Set a project strategy through `pakku cfg prj --update-strategy <strategy> <project>` or `pakku.json`. Check the installed version's enum/help.

## Fork subcommands (introduced in v1.6.0)

```sh
pakku fork init --git-url <url> --ref-name main
pakku fork init --from-current --ref-name main
pakku fork init --from-path <clean-local-clone> --ref-name <ref>
pakku fork sync
pakku fork show
pakku fork promote <projects...>
pakku fork exclude <projects...>
pakku fork include <projects...>
pakku fork unset
```

Init source options are `--git-url`, `--from-current`, and `--from-path`; ref controls include `--ref-name`, `--ref-type branch|tag|commit`, and `--remote`. Read [modpack-forks.md](modpack-forks.md) before use.

## Credentials

Current docs describe:
```sh
pakku credentials set --cf-api-key '<key>'
pakku credentials set --gh-access-token '<token>'
```

CurseForge requires a user-provided API key. In Pakku 1.6.0 it may also be supplied via `CURSEFORGE_API_KEY` (undocumented). GitHub token may also be supplied via `GITHUB_ACCESS_TOKEN`. Never commit credentials or echo them in CI logs.

## Remote installation

```sh
pakku remote <git-url>
pakku remote <git-url> update
pakku remote update
pakku remote --server-pack <git-url>
```

A remote install requires an uninitialized/empty destination. Remote update behavior changed in v1.6.0 and no longer cleans up old files/configs automatically. See [git-collaboration-and-remotes.md](git-collaboration-and-remotes.md).

## Safe execution procedure

1. Confirm the working directory and current Git status.
2. Record Pakku version and inspect parent/subcommand help.
3. Identify the files and project records the operation may change.
4. Back up or commit before broad updates, removals, syncs, fork unset, or migration.
5. Run the exact verified command.
6. Review `pakku.json`, `pakku-lock.json`, file changes, and `pakku diff`.
7. Run the relevant runtime tests and inspect export archives.

## Do not assume

- That the online documentation matches an older installed Pakku binary.
- That project update selectors are permanent pins; set `NONE` for update-policy pinning.
- That a successful dependency resolution proves runtime compatibility.
- That `sync` copies manual overrides; since v1.5.0 manual overrides are ignored by sync.
- That `remote update` removes stale files; v1.6.0 changed this behavior.
- That `pakku-lock.json` should be edited manually.
- That `redistributable: true` grants legal redistribution rights.
