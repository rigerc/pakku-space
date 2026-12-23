# Git collaboration and Pakku remotes

## Separate three Git concepts

1. **Fork repository**: the downstream Git repository containing local `pakku.json`, `pakku-lock.json`, overrides, and team history.
2. **Native fork parent checkout**: `.pakku/parent`, maintained by `pakku fork sync`, ignored by Git, and treated as read-only upstream input.
3. **Remote installation**: `pakku remote`, which installs a Git-hosted pack into an otherwise uninitialized target directory and can update that installation.

These workflows solve different problems. Choose the native `pakku fork` workflow for a local delta layered over upstream. Choose `pakku remote` for installing/updating a published pack from Git.

## Branching model for a downstream fork

Recommended branch layout:

- `main`: reviewed, releasable downstream pack.
- `upstream-sync/<date-or-version>`: isolated parent sync and integration work.
- `feature/<topic>`: focused local feature or config changes.
- `release/<pack-version>`: optional stabilization branch for larger packs.

Example Git operations (ordinary Git, not Pakku commands):

```sh
git status --short
git switch -c upstream-sync/2026-12
pakku fork sync
pakku fork show
git diff -- pakku.json pakku-lock.json
```

Use a date/version label that matches your real sync event; the example is illustrative.

Do not commit `.pakku/parent`. Confirm the ignore rule is present and check `git status --ignored` when diagnosing unexpectedly large worktrees.

## Multi-developer ownership

- One integration owner should coordinate upstream syncs and resolve conflicts in `pakku.json` and `pakku-lock.json`.
- Feature contributors should work in short-lived branches and avoid changing the same project/config entries concurrently.
- Review project additions/removals as dependency graph changes, not just text diffs.
- Require the contributor to state target Minecraft version, loader, source platform, exact release, and client/server side.
- Never have two contributors independently run broad `pakku update --all` and then merge their lock files without a deliberate resolution process.
- Avoid manual lock-file edits; use Pakku commands and review generated diffs.
- Keep config overrides scoped to stable project selectors.
- Re-run fetch/export after merging changes rather than assuming a text merge is a valid pack.

## Integrating upstream changes

For a native Pakku fork:
1. Create a dedicated integration branch.
2. Run `pakku fork sync`.
3. Review parent commit and hashes with `pakku fork show`.
4. Inspect parent lock/config changes from the previous parent revision where available.
5. Review the resulting merged project list.
6. Reconcile local additions, overrides, exclusions, and promoted projects.
7. Run validation and export.
8. Merge the integration branch after review.

For a conventional Git fork without native Pakku fork mode, use normal Git remotes/branches and manually reconcile the upstream modpack project/config changes. Do not describe that workflow as native Pakku fork inheritance.

## Remote installation and updates

Pakku's `remote` command installs a modpack from a Git URL. The current docs list:
- `pakku remote [<options>] [<url>]`
- `pakku remote update`
- `--branch`: check out a branch instead of remote HEAD.
- `--retry`: retry download failures (documented default is 2).
- `--server-pack`: install the server pack.
- `--remove`: remove the remote association.

The installation target must be an uninitialized Pakku development directory; upstream changelog describes it as empty or containing empty directories only. Do not run remote installation over an existing user's pack without first preserving it.

Examples from upstream docs/changelog:

```sh
pakku remote https://github.com/owner/modpack.git
pakku remote https://github.com/owner/modpack.git update
pakku remote update
pakku remote --server-pack https://github.com/owner/modpack.git
```

Check exact argument ordering and options with `pakku remote --help` in the installed version.

Remote update behavior changed in Pakku v1.6.0: it no longer cleans up old files and configs during update. Therefore, stale files/configuration may need separate inspection and cleanup. Do not assume remote update is a destructive mirror or that it deletes files removed upstream.

## Git hygiene and security

- Never commit API keys, access tokens, launcher secrets, or private download URLs.
- Avoid committing local worlds, logs, crash reports, caches, and generated binaries unless explicitly required.
- Do not use force-push as a routine conflict-resolution method.
- Tag stable pack revisions and preserve their export artifacts.
- Keep the parent ref and upstream commit in release notes.
- Review GitHub repository licenses and mod licenses separately; Git hosting does not automatically grant redistribution rights.
