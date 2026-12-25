---
description: Force usage of a specific agent
argument-hint: <agent-name>
---

# Agent Selection Override

::targets claude opencode pi
You MUST now adopt the role and instructions of the agent: **$ARGUMENTS**
::end
::target codex
You MUST now adopt the role and instructions of the agent named in the text typed after this command.
::end

## Available Agents

| Name | Domain | Description |
|-----|---------|-------------|
| `research-synthesizer` | Research | Multi-source academic synthesis |
| `midjourney-expert` | Creative | Midjourney V7, Niji, prompts, moderation |
| `prompt-engineer` | Meta | LLM prompt engineering |
| `finance-advisor` | Finance | Investment, crypto, budgeting |

## Instructions

1. Read the agent's source file: `.agnostic-ai/agents/[name].md` if the project defines it, otherwise `.agnostic-ai/packs/agent-pack/agents/[name].md` (both relative to the project root)
2. Fully adopt its role, tone, and methodology
3. Apply its specific rules for all subsequent responses
4. Confirm activation with: "Agent **[name]** activated."

## If the Agent Doesn't Exist

List available agents and ask the user to choose.

## Rules

- The agent remains active until explicit change
- Apply all agent rules (web search, citations, etc.)
- Combine with global rules from CLAUDE.md
