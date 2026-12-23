<img src="assets/icon.svg" width="64" height="64" alt="">

# Template-workspace

Created in [T3 Code](https://t3.codes).

Default agentic workspace configured with [agnostic-ai](https://agnostic-ai.org/):

- Targets: Codex, OpenCode, Pi, Claude Code
- Shared instructions: edit `.agnostic-ai/AGNOSTIC_AI.md` and `.agnostic-ai/`, then run `agnostic-ai sync`
- Built-ins: `autosync` (sync on session start) and `handoff`
- T3 actions: `t3.json` includes worktree setup (`agnostic-ai packs update` then `agnostic-ai sync --keep-edits --quiet`)
- Workflow rule: `agnostic-ai-workflow` (from agent-pack) tells agents to edit sources, never generated files, and run sync
- Guardrails: `agnostic-ai install-hook` adds the pre-commit check
- Shared specs: installed from the [agent-pack](https://github.com/rigerc/agent-pack) pack (skills, agents, rules, hooks, commands, Claude permissions). Pull its latest version with `agnostic-ai packs update --latest && agnostic-ai sync` (T3 action "Update agent pack"). Override one spec for this project by adding a spec with the same name under `.agnostic-ai/`.
- Project files: `.agnostic-ai/AGNOSTIC_AI.md` (project instructions) and `.agnostic-ai/overlays/` (Claude settings overlay and hook-event order)

Generated tool files and installed packs are gitignored. Run `agnostic-ai packs update && agnostic-ai sync` after cloning; `new-t3-project` does this for you. Import the actions from `t3.json` in T3 Code's actions menu once per project, and trust the generated Codex hooks in `/hooks`.

## New projects from this template

This repo is a GitHub template. Create a project with the helper from agent-pack:

```bash
new-t3-project my-project          # private repo, cloned into ~/.t3/projects/my-project
new-t3-project my-project --public
```

Then add the folder in T3 Code, import the `t3.json` actions, and trust the Codex hooks in `/hooks`.
