# agent-pack

Shared [agnostic-ai](https://agnostic-ai.org/) specs for my projects: skills, agents, rules, hooks, commands and Claude permissions. Projects created from [template-workspace](https://github.com/rigerc/template-workspace) install it automatically.

## Contents

- **Rules:** `core-instructions` (always on), `agnostic-ai-workflow` (always on), `python`, `typescript`
- **Skills:** `anti-hallucination`, `brainstorm`, `code-patterns`, `commit-message`, `core-protocols`, `research-protocol`, `security-audit`, `uv-workflow`
- **Agents:** `finance-advisor`, `midjourney-expert`, `prompt-engineer`, `research-synthesizer`
- **Commands:** `agent`, `docs`, `review`
- **Hooks** (Claude Code, Codex, OpenCode): quote-aware bash guard, write guard (protected files and secrets), auto-formatter, dependency vulnerability warning, destructive Git warning, prompt secret warning. Scripts live in `scripts/`.
- **Settings:** Claude Code permissions (`settings/permissions-claude.yaml`)

Hook commands point at `.agnostic-ai/packs/agent-pack/scripts/`, so install the pack under its default name.

## Use in a project

```bash
agnostic-ai packs add github.com/rigerc/agent-pack@main
agnostic-ai sync
```

Pull later changes into a project:

```bash
agnostic-ai packs update --latest
agnostic-ai sync
```

To change one spec for a single project, add a spec with the same name under that project's `.agnostic-ai/`; project specs win over pack specs.

## New project helper

`bin/new-t3-project <name> [--public]` creates a GitHub repo from the template, clones it into `~/.t3/projects/<name>`, installs this pack at its newest commit, syncs, installs the git hook and pushes. Link it onto your `PATH`:

```bash
ln -s ~/.t3/projects/agent-pack/bin/new-t3-project ~/.local/bin/new-t3-project
```

## Bootstrap an existing project

`bin/bootstrap-project [dir]` applies the template to an existing project (skips when `agnostic-ai.yaml` already exists; `--force` to reapply). It preserves an existing `README.md` and `assets/icon.svg`, then runs `agnostic-ai packs update && agnostic-ai sync && agnostic-ai install-hook`.

Use it as a T3 **global default Project Action** (Settings → Projects → All environments → Actions) with `runOnWorktreeCreate` to auto-bootstrap worktrees/projects that inherit defaults:

```bash
~/.t3/projects/agent-pack/bin/bootstrap-project
```

## Change the pack

Edit the specs here, check them, and push to `main`:

```bash
agnostic-ai packs check .
```
