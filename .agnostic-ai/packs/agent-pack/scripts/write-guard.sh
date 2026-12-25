#!/usr/bin/env bash
# =============================================================================
# PreToolUse - Write/Edit Guard (unified; Claude Code, OpenCode V2, Codex)
# =============================================================================
# Blocks writes to protected files AND detects secrets in written content.
# Adapt the patterns below to your threat model.
#
# Input: JSON via stdin. Claude sends file_path/content/new_string under
#        tool_input; OpenCode V2 sends path/content/newString/patchText under
#        input; Codex reports apply_patch with the patch in tool_input.command.
# Output: Claude Code gets JSON permissionDecision deny; OpenCode V2 and Codex
#         block via exit code 2 with stderr.
#
# Copyright: Delanoe Pirard / Aedelon. Apache 2.0
# =============================================================================

set -euo pipefail

target="${AGNOSTIC_AI_TARGET:-claude}"

block() {
    local reason="$1"
    if [ "$target" = "opencode" ] || [ "$target" = "codex" ]; then
        printf '%s\n' "$reason" >&2
        exit 2
    fi
    if command -v jq >/dev/null 2>&1; then
        jq -n --arg reason "$reason" '{
            hookSpecificOutput: {
                hookEventName: "PreToolUse",
                permissionDecision: "deny",
                permissionDecisionReason: $reason
            }
        }'
    else
        # Fallback without jq: reasons are fixed ASCII strings, escape quotes/backslashes.
        local escaped
        escaped=$(printf '%s' "$reason" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')
        printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"%s"}}\n' "$escaped"
    fi
    exit 0
}

# Fail-closed: if anything errors, deny by default
trap 'block "Hook error - fail-closed"' ERR

# Fail-closed: the guard cannot parse tool input without jq
command -v jq >/dev/null 2>&1 || block "jq is required by this hook - fail-closed"

# Read stdin JSON
input=$(cat)

# === 1. Protected file paths ===
# Block writes to sensitive files (credentials, keys, configs)
file_path=$(printf '%s' "$input" | jq -r '
    (.tool_input? // {}) as $t |
    (.input? // {}) as $i |
    ($t.file_path // $t.filePath // $t.path // $i.file_path // $i.filePath // $i.path // empty)
' 2>/dev/null || echo "")

# Codex apply_patch carries the patch in tool_input.command; OpenCode's patch
# tool carries it in input.patchText.
patch_text=$(printf '%s' "$input" | jq -r '
    (.tool_input? // {}) as $t |
    (.input? // {}) as $i |
    ($t.command // $i.patchText // empty)
' 2>/dev/null || echo "")

patch_paths=""
if [ -n "$patch_text" ]; then
    patch_paths=$(printf '%s\n' "$patch_text" | sed -nE \
        -e 's/^\*\*\* (Add|Update|Delete) File: (.+)$/\2/p' \
        -e 's/^\*\*\* Move to: (.+)$/\1/p')
fi

# Categories to protect (add your own patterns):
# - Environment files (.env, .env.production, .env.local)
# - SSH keys (id_rsa, id_ed25519)
# - TLS certificates (.pem, .key, .p12, .pfx, .jks)
# - Cloud credentials (.aws/, .docker/config.json, kubeconfig)
# - Package registry auth (.npmrc, .pypirc, .netrc)
# - Database credentials (.pgpass)
# - HTTP auth (.htpasswd)
# - Git credentials (.git-credentials)
protected_patterns='(^|/)\.env($|\.)|(^|/)\.ssh/|\.(pem|key|p12|pfx|jks)$|(^|/)\.aws/|(^|/)\.docker/config\.json$|(^|/)kubeconfig$|(^|/)\.npmrc$|(^|/)\.pypirc$|(^|/)\.netrc$|(^|/)\.pgpass$|(^|/)\.htpasswd$|(^|/)\.git-credentials$'

while IFS= read -r p; do
    [ -z "$p" ] && continue
    if printf '%s\n' "$p" | grep -qiE '\.env\.(example|sample|template)$'; then
        continue
    fi
    if printf '%s\n' "$p" | grep -qiE "$protected_patterns"; then
        block "Cannot write to protected file: $p"
    fi
done <<EOF
$file_path
$patch_paths
EOF

# === 2. Secret detection in content ===
# Scan content being written for hardcoded secrets
content=$(printf '%s' "$input" | jq -r '
    (.tool_input? // {}) as $t |
    (.input? // {}) as $i |
    (($t.content // "") + "\n" + ($t.new_string // "") + "\n" + ($i.content // "") + "\n" + ($i.newString // "") + "\n" + ($i.patchText // ""))
' 2>/dev/null || echo "")
if [ -n "$patch_text" ]; then
    content="${content}"$'\n'"$patch_text"
fi

if [ -n "$content" ]; then
    # Categories of secrets to detect (add regex for each):
    # - AI provider API keys (OpenAI, Anthropic, etc.)
    # - Cloud provider access keys (AWS, GCP, Azure)
    # - VCS tokens (GitHub, GitLab)
    # - Chat platform tokens (Slack, Discord)
    # - Private keys (PEM-encoded)
    # - OAuth tokens
    # - JWT tokens
    # - Payment processor keys (Stripe, etc.)
    # - Email service keys (SendGrid, etc.)
    # - Package registry tokens (npm, PyPI)
    # - Cloud storage keys (Azure, S3)
    # - Database connection strings with embedded passwords
    # See: https://docs.gitguardian.com/secrets-detection/detectors
    # Tokens must start at a boundary so words such as "task-..." do not match.
    b='(^|[^A-Za-z0-9_-])'
    secret_patterns="${b}(sk-[A-Za-z0-9_-]{20,}|sk_live_[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{35}|SG\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|AKIA[0-9A-Z]{16})|-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"

    if printf '%s' "$content" | grep -qE "$secret_patterns"; then
        block "Potential secret/API key detected in content"
    fi
fi

exit 0
