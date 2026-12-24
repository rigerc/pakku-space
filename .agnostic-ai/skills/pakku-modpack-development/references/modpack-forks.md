# Native Pakku modpack forks

## What native fork mode is

Pakku v1.6.0 introduced `pakku fork` to maintain a downstream pack that inherits another Pakku-managed pack from Git.

A fork has two layers:
- Parent checkout: `.pakku/parent`, used as read-only upstream input and ignored by Git.
- Local fork layer: the fork repository's own `pakku.json` and `pakku-lock.json`.

The fork's exported project set is composed from the parent plus local changes. This is not a normal Git branch that edits upstream files, and it is not equivalent to `pakku remote`.

## Initialize

Current source implements these options:

```sh
pakku fork init --git-url https://example.com/owner/parent-pack.git --ref-name main
pakku fork init --from-current --ref-name main
pakku fork init --from-path ../parent-pack --ref-name v2.4.0 --ref-type tag
pakku fork init --git-url https://example.com/owner/parent-pack.git --ref-name <commit-sha> --ref-type commit
```

Supported source selectors are mutually alternative:
- `--git-url`: parent Git URL.
- `--from-current`: use the current repository's configured remote (default remote name `origin`; `--remote` can select another name).
- `--from-path`: use an existing local Git clone.

Ref controls:
- `--ref-name`: branch, tag, or commit to track; default is `main`.
- `--ref-type`: `branch`, `tag`, or `commit`.
- A 7–40 character hexadecimal ref name is inferred as a commit if no ref type is provided by the current implementation.

Important initialization constraints confirmed in source:
- The fork must already have a valid local Pakku config.
- The `.pakku/parent` destination must be absent or empty.
- When `--from-path` is used, the source must be a Git repository with a clean worktree; Pakku reads the configured remote URL and uses it as the parent identity.
- Pakku adds `.pakku/parent` to `.gitignore`.
- The parent metadata records source URL, selected ref, ref type, remote name, and a short commit version.
- Parent config and lock hashes are recorded after initialization.

Initialize in a clean, backed-up fork worktree. Do not point the command at a source directory with uncommitted changes or assume it copies uncommitted edits.

## Sync upstream

```sh
pakku fork sync
pakku fork show
```

Sync fetches/updates the parent checkout to its configured ref, updates the recorded parent commit, and refreshes SHA-256 hashes for parent `pakku.json` and `pakku-lock.json`.

A sync does not mean the fork has automatically reviewed or accepted the new upstream content. It updates the tracked parent snapshot used by the merge. Review the new parent commit, config/lock changes, and export result before publishing.

The exporter warns when the parent lock hash differs from the hash recorded at the last sync. Treat that warning as a required review gate; do not suppress it by manually editing hash fields.

## Merge model during export

The source implementation's merge function:
1. Reads the parent lock file without inheriting parent config into it.
2. Drops parent projects that match a locally managed project identity.
3. Drops parent projects whose slug, name, or Pakku ID appears in local `excludes`.
4. Applies local project config properties to the remaining inherited parent projects.
5. Appends all projects in the local lock file.
6. Sorts the merged projects by display name.

Consequences:
- A local project with the same Pakku identity replaces the inherited parent project in the merged output.
- A local config override can alter an inherited project's side, update strategy, type, redistributability, subpath, aliases, or export behavior where supported.
- An exclusion removes the inherited parent project from the fork export; it does not delete the upstream project.
- A local project addition is layered on top of the parent.
- Fork changes should be expressed as a small local delta, not by editing `.pakku/parent`.

## Promote, exclude, include

Promote parent projects when the fork needs to take direct local ownership:

```sh
pakku fork promote sodium lithium
```

Promotion copies selected project records from the parent lock into the local lock file. Review the local lock diff immediately. Promotion is not a promise that every transitive dependency is independently promoted; inspect the dependency relationships and merged export.

Exclude projects inherited from the parent:

```sh
pakku fork exclude <project-slug> <another-project>
pakku fork include <project-slug>
```

Selectors can match parent project slug, name, or Pakku ID. Exclusions are stored in local `pakku.json`. Keep them deliberate and documented, especially when excluding required libraries or content mods.

## Inspect and remove fork metadata

```sh
pakku fork show
pakku fork unset
```

`show` reports the parent URL, ref/ref type, remote name, last synced commit, recorded parent lock hash, and exclusions.

`unset` removes fork metadata, clears exclusions and parent hashes, and deletes the parent checkout after a confirmation prompt. This is destructive. Before running it:
1. Back up the full repository.
2. Decide whether the fork should become an independent pack.
3. If independent, ensure the local lock/config contain all required projects and settings.
4. Export and test the independent pack.
5. Only then remove fork metadata.

## Recommended downstream maintenance cycle

1. Keep a stable release branch for the downstream pack.
2. Record the upstream ref policy: branch for continuous tracking, tag for release tracking, commit for immutable baseline.
3. Sync upstream on a dedicated integration branch.
4. Review upstream commit, config, and lock diffs.
5. Inspect upstream project additions, removals, version changes, and config changes.
6. Reconcile local additions, overrides, promotions, and exclusions.
7. Run `pakku status`, `pakku ls`, and project inspections.
8. Export all supported targets and inspect the resulting archives.
9. Test client, server, and existing-world upgrade paths.
10. Merge the reviewed fork-layer change into the stable branch and publish release notes that identify the upstream commit.

## Common fork mistakes

- Editing `.pakku/parent` and expecting edits to persist: it is upstream input and may be replaced on sync.
- Using `pakku remote` when a layered fork is intended.
- Promoting every parent project without a reason, making upstream inheritance harder to maintain.
- Excluding a parent library without checking dependents.
- Updating the parent ref and exporting without reviewing the parent lock/config hash changes.
- Assuming fork export copies parent source files into the local repository.
- Removing fork metadata before verifying the resulting standalone lock/config and export.
