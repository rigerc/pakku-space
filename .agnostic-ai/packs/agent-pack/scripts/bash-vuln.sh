#!/usr/bin/env bash
# =============================================================================
# PostToolUse - Bash Vulnerability Detection (Claude Code, OpenCode V2, Codex)
# =============================================================================
# Détecte les vulnérabilités après npm/yarn/pnpm install.
# Input: JSON via stdin avec la commande et la sortie de l'outil.
# Output: JSON {"systemMessage": "..."} si vulnérabilités détectées
#
# Copyright: Delanoe Pirard / Aedelon. Apache 2.0
# =============================================================================

set -euo pipefail

# Lire stdin JSON
input=$(cat)

# Extraire command et stdout depuis l'input
command=$(printf '%s' "$input" | jq -r '
    (.tool_input? // {}) as $t |
    (.input? // {}) as $i |
    ($t.command // $i.command // empty)
' 2>/dev/null || echo "")

stdout=$(printf '%s' "$input" | jq -r '
    (.result? // {}) as $r |
    (if (.error? | type) == "object" then (.error.message? // "") else (.error? // "") end) as $err |
    ($r.output // $r.content // .tool_response? // .stdout? // $err // empty)
' 2>/dev/null || echo "")

if echo "$command" | grep -qE '(^|[;&|(]|\$\()[[:space:]]*(npm|pnpm|yarn)[[:space:]]+(install|i|add|remove)([[:space:]]|$)'; then
    if echo "$stdout" | grep -qiE '(vulnerabilit|CVE-)'; then
        echo '{"systemMessage":"⚠️ Vulnerabilities detected. Run npm audit for details."}'
    fi
fi

exit 0
