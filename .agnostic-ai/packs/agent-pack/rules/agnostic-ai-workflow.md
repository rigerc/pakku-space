---
name: agnostic-ai-workflow
description: Keep shared instructions in agnostic-ai sources and regenerate tool files with sync.
alwaysApply: true
---

- Edit instructions, rules, skills, hooks, and MCP servers under `.agnostic-ai/`, and project config in `agnostic-ai.yaml`. Never hand-edit generated tool files such as `AGENTS.md`, `CLAUDE.md`, `.claude/`, `.codex/`, `.opencode/`, `.pi/`, `.agents/`, or the managed blocks in `.gitignore` and `.worktreeinclude`.
- Shared specs (skills, agents, rules, hooks, commands, permissions) come from the `agent-pack` pack in `.agnostic-ai/packs/agent-pack/`. Never edit that folder: change the pack repository (github.com/rigerc/agent-pack), or override one spec for this project by adding a spec with the same name under `.agnostic-ai/`. Run `agnostic-ai packs update --latest` and then `agnostic-ai sync` to pull pack changes.
- Define each MCP server once under `.agnostic-ai/mcps/` so T3 Code does not connect duplicate servers by name.
- After changing `.agnostic-ai/` or `agnostic-ai.yaml`, run `agnostic-ai sync --plan`, then `agnostic-ai sync`, and finish with `agnostic-ai sync --check`.
- Keep `claude` and `codex` enabled in `targets` because T3 Code runs those agents. Use scoped rules for directory-specific instructions.
