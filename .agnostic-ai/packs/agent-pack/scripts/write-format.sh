#!/usr/bin/env bash
# =============================================================================
# PostToolUse - Write/Edit Auto-Format (Claude Code, OpenCode V2, Codex)
# =============================================================================
# Formate automatiquement les fichiers après écriture.
# Supporte: TypeScript, JavaScript, Python, JSON
# Input: JSON via stdin. Claude sends file_path under tool_input; OpenCode V2
#        sends path under input (or patchText for patch); Codex reports
#        apply_patch with the patch in tool_input.command.
#
# Copyright: Delanoe Pirard / Aedelon. Apache 2.0
# =============================================================================

set -euo pipefail

# Lire stdin JSON
input=$(cat)

file_path=$(printf '%s' "$input" | jq -r '
    (.tool_input? // {}) as $t |
    (.input? // {}) as $i |
    ($t.file_path // $t.filePath // $t.path // $i.file_path // $i.filePath // $i.path // empty)
' 2>/dev/null || echo "")

patch_text=$(printf '%s' "$input" | jq -r '
    (.tool_input? // {}) as $t |
    (.input? // {}) as $i |
    ($t.command // $i.patchText // empty)
' 2>/dev/null || echo "")

paths="$file_path"
if [ -n "$patch_text" ]; then
    patch_paths=$(printf '%s\n' "$patch_text" | sed -nE \
        -e 's/^\*\*\* (Add|Update) File: (.+)$/\2/p' \
        -e 's/^\*\*\* Move to: (.+)$/\1/p')
    if [ -n "$patch_paths" ]; then
        paths=$(printf '%s\n%s' "$paths" "$patch_paths")
    fi
fi

format_file() {
    local f="$1"
    if [ ! -f "$f" ] && [ -n "${CLAUDE_PROJECT_DIR:-}" ] && [ -f "$CLAUDE_PROJECT_DIR/$f" ]; then
        f="$CLAUDE_PROJECT_DIR/$f"
    fi
    [ -f "$f" ] || return 0

    case "$f" in
        *.ts|*.tsx|*.js|*.jsx|*.mjs|*.cjs)
            if command -v npx >/dev/null 2>&1; then
                npx --no-install prettier --write "$f" 2>/dev/null || true
            fi
            ;;
        *.py)
            if command -v ruff >/dev/null 2>&1; then
                ruff format --quiet "$f" 2>/dev/null || true
            elif command -v black >/dev/null 2>&1; then
                black --quiet "$f" 2>/dev/null || true
            fi
            ;;
        *.json)
            if command -v npx >/dev/null 2>&1; then
                npx --no-install prettier --write "$f" 2>/dev/null || true
            fi
            ;;
    esac
}

if [ -n "$paths" ]; then
    while IFS= read -r f; do
        [ -z "$f" ] && continue
        format_file "$f"
    done <<< "$paths"
fi

exit 0
