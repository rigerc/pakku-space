# Advanced CLI and project management

This guide is based on Pakku's current official command documentation and source. Verify every command with the installed binary before automation or destructive use.

## Inspect before changing

Start in the intended pack directory:

```sh
pakku --help
pakku status
pakku ls
pakku insp <project>
pakku diff <old-lock-file> <new-lock-file>
```

- `status` summarizes the pack and checks for available project updates.
- `ls` lists projects, provider slugs, dependencies, type, and side. Consult its help for update-check options.
- `insp` provides project detail.
- `diff` compares lock files and can support release-note preparation.

## Pack metadata vs lock-file metadata

Pakku separates user-facing configuration from the generated lock file.

- `pakku.json`: pack name, version, description, author, overrides, paths, per-project configuration, and fork metadata.
- `pakku-lock.json`: target platform, supported Minecraft versions, loader versions, resolved projects, and lockfile schema version. Treat it as generated state; do not hand-edit it as a routine workflow.

Use:
- `pakku cfg` for pack metadata and paths.
- `pakku cfg prj` for per-project settings.
- `pakku set` for target, Minecraft versions, and loaders.

Current docs list `pakku cfg` options `--name`, `--version`, `--description`, `--author`, plus type-specific path options such as `--mods-path`, `--resource-packs-path`, `--data-packs-path`, `--worlds-path`, and `--shaders-path`.

Current docs list `pakku set` options:
- `-t / --target`
- `-v / --mc-versions`
- `-l / --loaders`

Do not confuse `pakku set` with the old pre-1.0 behavior for project-side and update settings. Those project settings now belong to `pakku cfg prj`.

## Configure project properties

The documented `pakku cfg prj` options include:

| Option | Config property | Purpose |
|---|---|---|
| `-t / --type` | `type` | Project type |
| `-s / --side` | `side` | CLIENT, SERVER, or BOTH |
| `-u / --update-strategy` | `update_strategy` | Update policy |
| `-r / --redistributable` | `redistributable` | Redistribution permission metadata |
| `-p / --subpath` | `subpath` | Project file path |
| `-a / --alias` | `aliases` | Additional project identifiers |
| `-e / --export` | `export` | Whether to include the project in export |

Use `pakku cfg prj --help` to confirm accepted values and argument order. Examples below show the documented option shape; supply the project selector(s) required by your installed CLI:

```sh
pakku cfg prj --side CLIENT jei
pakku cfg prj --update-strategy NONE jei
pakku cfg prj --export false spark
```

For reproducible configuration, inspect the resulting `pakku.json` diff and commit it with the related project/lock change.

## Add projects from multiple providers

Pakku accepts multiple project arguments. Current docs describe:
- CurseForge slug or numeric ID.
- Modrinth slug or project ID.
- GitHub `owner/repo` or repository URL.

Exact release selectors:
- CurseForge: `<project>:<file_id>`
- Modrinth: `<project>:<version_id>`
- GitHub: `<owner>/<repo>@<tag>`

Examples documented upstream:

```sh
pakku add jei
pakku add 238222
pakku add u6dRKJwZ
pakku add jei:5101366
pakku add jei:PeYsGsQy
pakku add CaffeineMC/sodium@mc1.20.1-0.5.11
pakku add prj --cf ferritecore --mr ferrite-core
```

IDs above are examples from upstream documentation, not recommendations for a current Minecraft version. Resolve the project's current supported game version, loader, and release before using an identifier.

## Linking project identities

The `pakku link <projectout> <projectin>` command links one project to another project. It is an advanced identity/dependency relationship operation, not a general-purpose replacement for dependency declarations on Modrinth or CurseForge.

Before using it:
1. Inspect both projects and their platform identities.
2. Determine why Pakku needs to associate them.
3. Verify current help and the direction of the two arguments.
4. Check the lock-file diff and export result.
5. Document why the link is needed so maintainers do not remove it as redundant.

## Development strategies: fetch, sync, and shelve

Official docs describe three strategies:
1. Manage projects through Pakku, then use `pakku fetch` to download project files.
2. Place files in the local modpack directory manually, then use `pakku sync` to reconcile them.
3. Combine both strategies.

Important behavior:
- `fetch` downloads resolved project files, removes obsolete managed project files, and copies manual overrides from the Pakku directory into the modpack folder.
- `sync` reconciles local project files with Pakku's project metadata. It is not a generic override copier.
- Since Pakku v1.5.0, manual overrides are ignored by `sync`.
- `fetch --shelve` (introduced earlier) moves unrecognized project files into `.pakku/shelf/` rather than deleting them. Use this when rescuing old packs with untracked JARs, then identify each file and either map it to a platform project or deliberately retain it as an override.

Safe recovery pattern for an old pack:
1. Back up the entire instance.
2. Run `pakku -y sync` only after checking installed help and understanding the confirmation behavior.
3. Run `pakku fetch --shelve`.
4. Inspect `.pakku/shelf/` one file at a time.
5. Search for authoritative project/release provenance.
6. Add verified projects through Pakku; move truly unsupported files into the correct manual override path only when licensing permits.
7. Test a clean fetch and export.

## Credentials and API access

Current docs describe:
- `pakku credentials set --cf-api-key '<key>'`
- `pakku credentials set --gh-access-token '<token>'`
- `pakku credentials --delete` for deleting all stored credentials (verify help before use).

CurseForge API access requires the user's own API key. GitHub token configuration can extend GitHub API rate limits; the changelog also documents `GITHUB_ACCESS_TOKEN` as an environment variable. Pakku 1.6.0 reads `CURSEFORGE_API_KEY` too, although its docs do not say so.

Never:
- Commit credentials to `pakku.json`, Git, CI YAML, or a public issue.
- Echo secrets into shell logs.
- Paste tokens into generated documentation or a pack manifest.
- Delete all credentials without confirming the impact on other Pakku workflows.

## Automation

Before scripting:
- Use the exact installed version.
- Confirm whether the command prompts.
- Do not rely on the exit code alone: in Pakku 1.6.0, `fetch` and `export` return 0 even when the lock file is missing. Check that the expected files exist and match their hashes.
- With `-y`, `add` accepts a project found on only one platform without stopping. Check the lock file for missing platforms.
- Use a non-interactive flag only when documented for that command.
- Avoid relying on terminal formatting or parsing human-readable output if a stable file or exit code is available.
- Save logs without secrets.
- Run in a clean worktree or isolated directory.
