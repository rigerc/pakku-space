#!/usr/bin/env bash
# =============================================================================
# PreToolUse - Bash Guard (Claude Code, OpenCode V2, Codex)
# =============================================================================
# Blocks dangerous bash commands before execution. Privilege escalation (sudo)
# is intentionally allowed; the command sudo runs is still checked.
#
# With python3 the check is quote-aware: quoted strings, comments and heredoc
# bodies are data, so `git commit -m "rm -rf /"` passes. What actually runs is
# checked: command and process substitutions, `sh -c`/`eval` scripts, and
# commands behind sudo, env, xargs and similar wrappers. Without python3 a
# plain regex fallback runs, which also matches text inside quotes.
#
# Input: JSON via stdin with the command in tool_input.command (Claude/Codex)
#        or input.command (OpenCode V2).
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

# Extract command from Claude/Codex tool_input or OpenCode input
command=$(printf '%s' "$input" | jq -r '.tool_input.command // .input.command // empty' 2>/dev/null || echo "")

[ -z "$command" ] && exit 0

# === Rules ===
# - find: stay inside the project root with an explicit -maxdepth (default
#   maximum 10; override with AGNOSTIC_AI_FIND_MAX_DEPTH)
# - Recursive force delete of /, top-level dirs, home, ., .. or bare wildcards
# - Device writes (> /dev/sd*, mkfs, dd of=/dev/...)
# - Permission bombs (chmod 777, chmod +s), fork bombs, truncate, shred
# - Pipe to shell (curl|sh, base64 -d|sh), shell on process substitution
# - eval with variables, sed execute flag, awk system()
FIND_MAX_DEPTH_LIMIT="${AGNOSTIC_AI_FIND_MAX_DEPTH:-10}"
project_root="${CLAUDE_PROJECT_DIR:-}"
if [ -z "$project_root" ]; then
    project_root=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
fi

violation=""
if command -v python3 >/dev/null 2>&1; then
    if ! violation=$(AGNOSTIC_BASH_COMMAND="$command" \
        AGNOSTIC_PROJECT_ROOT="$project_root" \
        AGNOSTIC_CWD="$PWD" \
        AGNOSTIC_FIND_MAX_DEPTH="$FIND_MAX_DEPTH_LIMIT" \
        python3 - <<'PY'
import os
import re

command = os.environ.get("AGNOSTIC_BASH_COMMAND", "")
project_root = os.path.realpath(os.environ.get("AGNOSTIC_PROJECT_ROOT") or os.getcwd())
cwd = os.path.realpath(os.environ.get("AGNOSTIC_CWD") or os.getcwd())
try:
    max_depth_limit = int(os.environ.get("AGNOSTIC_FIND_MAX_DEPTH") or "10")
except ValueError:
    max_depth_limit = 10

ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
SHELL_KEYWORDS = {"then", "do", "else", "elif", "if", "while", "until", "!"}
VALUE_OPTIONS = {
    "-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename",
    "-lname", "-ilname", "-regex", "-iregex", "-regextype",
    "-type", "-xtype", "-user", "-group", "-uid", "-gid", "-perm", "-size",
    "-mtime", "-atime", "-ctime", "-mmin", "-amin", "-cmin",
    "-newer", "-anewer", "-cnewer", "-newermt", "-newerat", "-newerct",
    "-printf", "-fprintf", "-fprint", "-fprint0", "-fls",
    "-inum", "-links", "-samefile", "-used", "-context", "-fstype",
    "-files0-from",
}
EXEC_OPTIONS = {"-exec", "-execdir", "-ok", "-okdir"}
VALUE_OPTION_ARGS = {"-fprintf": 2}


def resolve_command(tokens):
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        base = os.path.basename(tok)
        if ASSIGN_RE.match(tok) or base in SHELL_KEYWORDS or tok == "{":
            i += 1
            continue
        if base in ("command", "builtin"):
            i += 1
            while i < len(tokens) and tokens[i].startswith("-"):
                i += 1
            continue
        if base == "exec":
            i += 1
            while i < len(tokens) and tokens[i].startswith("-"):
                if tokens[i] == "-a" and i + 1 < len(tokens):
                    i += 2
                else:
                    i += 1
            continue
        if base in ("sudo", "doas"):
            i += 1
            while i < len(tokens) and tokens[i].startswith("-"):
                if tokens[i] in ("-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U", "--user", "--group"):
                    i += 2
                else:
                    i += 1
            continue
        if base in ("nohup", "time"):
            i += 1
            continue
        if base == "env":
            i += 1
            while i < len(tokens):
                tok2 = tokens[i]
                if tok2 == "--":
                    i += 1
                    break
                if tok2 in ("-u", "--unset", "-C", "--chdir", "-S", "--split-string"):
                    i += 2
                    continue
                if tok2.startswith("-"):
                    i += 1
                    continue
                if ASSIGN_RE.match(tok2):
                    i += 1
                    continue
                break
            continue
        if base == "timeout":
            i += 1
            while i < len(tokens):
                tok2 = tokens[i]
                if tok2 == "--":
                    i += 1
                    break
                if tok2 in ("-s", "--signal", "-k", "--kill-after"):
                    i += 2
                    continue
                if tok2.startswith("-"):
                    i += 1
                    continue
                break
            if i < len(tokens):
                i += 1
            continue
        if base == "nice":
            i += 1
            while i < len(tokens):
                tok2 = tokens[i]
                if tok2 == "--":
                    i += 1
                    break
                if tok2 in ("-n", "--adjustment"):
                    i += 2
                    continue
                if tok2.startswith("-"):
                    i += 1
                    continue
                break
            continue
        if base == "stdbuf":
            i += 1
            while i < len(tokens) and tokens[i].startswith("-"):
                if tokens[i] in ("-i", "-o", "-e") and i + 1 < len(tokens):
                    i += 2
                else:
                    i += 1
            continue
        if base == "busybox":
            i += 1
            while i < len(tokens) and tokens[i].startswith("-"):
                i += 1
            continue
        if base == "xargs":
            i += 1
            while i < len(tokens):
                tok2 = tokens[i]
                if tok2 == "--":
                    i += 1
                    break
                if tok2 in (
                    "-I", "--replace", "-n", "--max-args", "-P", "--max-procs",
                    "-d", "--delimiter", "-L", "--max-lines", "-s", "--max-chars",
                    "-E", "--eof", "-e", "--eof-str", "-a", "--arg-file",
                ):
                    i += 2
                    continue
                if tok2.startswith("-"):
                    i += 1
                    continue
                break
            continue
        return i
    return len(tokens)


def check_find(args):
    if args and all(a in ("--help", "--version", "-help", "-version") for a in args):
        return None
    if any(a == "-files0-from" or a.startswith("-files0-from=") for a in args):
        return "find -files0-from is blocked; pass explicit project-scoped starting paths."

    maxdepths = []
    k = 0
    while k < len(args):
        a = args[k]
        if a in EXEC_OPTIONS:
            k += 1
            while k < len(args) and args[k] not in (";", "+"):
                k += 1
            k += 1
            continue
        if a in VALUE_OPTIONS:
            k += 1 + VALUE_OPTION_ARGS.get(a, 1)
            continue
        if a == "-maxdepth":
            if k + 1 >= len(args) or not re.fullmatch(r"[0-9]+", args[k + 1]):
                return "find -maxdepth requires a whole number (for example: find . -maxdepth 3)."
            maxdepths.append(int(args[k + 1]))
            k += 2
            continue
        if a.startswith("-maxdepth="):
            value = a.split("=", 1)[1]
            if not re.fullmatch(r"[0-9]+", value):
                return "find -maxdepth requires a whole number (for example: find . -maxdepth 3)."
            maxdepths.append(int(value))
            k += 1
            continue
        k += 1

    if not maxdepths:
        return (
            f"find is blocked unless it specifies -maxdepth N (maximum {max_depth_limit}; "
            "for example: find . -maxdepth 3 -name '*.py')."
        )
    too_deep = [d for d in maxdepths if d > max_depth_limit]
    if too_deep:
        return f"find -maxdepth must be <= {max_depth_limit} (got {max(too_deep)})."

    paths = []
    j = 0
    while j < len(args):
        a = args[j]
        if a in ("-H", "-L", "-P"):
            j += 1
            continue
        if a == "-D":
            j += 2
            continue
        if a.startswith("-D") and len(a) > 2:
            j += 1
            continue
        if a in ("-O",):
            j += 2
            continue
        if a.startswith("-O"):
            j += 1
            continue
        break
    while j < len(args):
        a = args[j]
        if a.startswith("-") or a in ("(", ")", "!", ",") or a.startswith(("(", "!", ",")):
            break
        paths.append(a)
        j += 1

    for raw in paths:
        expanded = os.path.expanduser(os.path.expandvars(raw))
        if "$" in expanded or "`" in expanded:
            return f"find starting path cannot be resolved safely: {raw}"
        check_path = expanded
        glob_positions = [expanded.find(ch) for ch in "*?[" if ch in expanded]
        if glob_positions:
            prefix = expanded[: min(glob_positions)]
            if prefix and not prefix.endswith(os.sep):
                check_path = os.path.dirname(prefix) or "."
            else:
                check_path = prefix or "."
        if os.path.isabs(check_path):
            candidate = check_path
        else:
            candidate = os.path.join(cwd, check_path)
        resolved = os.path.realpath(candidate)
        try:
            inside = os.path.commonpath([project_root, resolved]) == project_root
        except ValueError:
            inside = False
        if resolved == os.path.sep or not inside:
            return (
                f"find is limited to the project root ({project_root}); "
                f"starting path outside project: {raw}"
            )
    return None


SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}
FETCHERS = {"curl", "wget"}
AWKS = {"awk", "gawk", "mawk", "nawk"}
MAX_DEPTH = 5


class Seg:
    """One simple command: argument tokens plus redirections and pipe context."""

    _seq = 0

    def __init__(self, pipeline):
        Seg._seq += 1
        self.seq = Seg._seq
        self.pipeline = pipeline
        self.pipe_in = False
        self.tokens = []
        self.redirects = []  # (operator, target)
        self.procsub = False


class Parser:
    """Split shell text into simple commands.

    Quoted text stays inside its token, so words in strings never count as
    commands. Command and process substitutions become their own commands
    because they run. Comments and heredoc bodies are data, except for
    substitutions inside a heredoc whose delimiter is unquoted.
    """

    def __init__(self, text):
        self.text = text
        self.segs = []
        self.extra = []  # nested texts to parse (heredoc substitutions)
        self.skeleton = []  # unquoted characters, for structural patterns
        self.pipelines = 0
        self.seg = self.new_seg()
        self.cur = []
        self.have_tok = False
        self.quote = None
        self.redirect = None
        self.frames = []
        self.heredocs = []

    def new_seg(self, pipe_from=None):
        if pipe_from is None:
            self.pipelines += 1
            seg = Seg(self.pipelines)
        else:
            seg = Seg(pipe_from.pipeline)
            seg.pipe_in = True
        return seg

    def push_token(self):
        if self.cur or self.have_tok:
            tok = "".join(self.cur)
            if self.redirect is not None:
                self.seg.redirects.append((self.redirect, tok))
                self.redirect = None
            else:
                self.seg.tokens.append(tok)
            self.cur = []
            self.have_tok = False

    def push_command(self, pipe=False):
        self.push_token()
        self.redirect = None
        done = self.seg
        if done.tokens or done.redirects:
            self.segs.append(done)
        self.seg = self.new_seg(done if pipe else None)

    def open_frame(self, kind, procsub=False):
        if procsub:
            self.seg.procsub = True
        self.frames.append((kind, self.seg, self.cur, self.have_tok, self.quote, self.redirect))
        self.seg = self.new_seg()
        self.cur = []
        self.have_tok = False
        self.quote = None
        self.redirect = None

    def close_frame(self):
        self.push_command()
        _, self.seg, self.cur, _, self.quote, self.redirect = self.frames.pop()
        # The substitution's output becomes part of the outer word.
        self.cur.append("$(...)")
        self.have_tok = True

    def read_heredoc_word(self, i):
        text, n = self.text, len(self.text)
        while i < n and text[i] in " \t":
            i += 1
        word, quoted = [], False
        while i < n and not text[i].isspace() and text[i] not in ";|&<>()":
            ch = text[i]
            if ch in "'\"":
                quoted = True
                end = text.find(ch, i + 1)
                end = n if end == -1 else end
                word.append(text[i + 1:end])
                i = end + 1
                continue
            if ch == "\\" and i + 1 < n:
                quoted = True
                word.append(text[i + 1])
                i += 2
                continue
            word.append(ch)
            i += 1
        return "".join(word), quoted, i

    def consume_heredocs(self, pos):
        text, n = self.text, len(self.text)
        for delim, strip_tabs, quoted in self.heredocs:
            body = []
            while pos < n:
                nl = text.find("\n", pos)
                end = n if nl == -1 else nl
                line = text[pos:end]
                pos = end + 1
                if (line.lstrip("\t") if strip_tabs else line) == delim:
                    break
                body.append(line)
            if not quoted:
                self.extra.extend(extract_substitutions("\n".join(body)))
        self.heredocs = []
        return pos

    def parse(self):
        text, n, i = self.text, len(self.text), 0
        while i < n:
            ch = text[i]
            nxt = text[i + 1] if i + 1 < n else ""

            if self.quote == "'":
                if ch == "'":
                    self.quote = None
                else:
                    self.cur.append(ch)
                i += 1
                continue
            if self.quote == "$'":
                if ch == "\\" and nxt:
                    self.cur.append(nxt)
                    i += 2
                    continue
                if ch == "'":
                    self.quote = None
                else:
                    self.cur.append(ch)
                i += 1
                continue
            if self.quote == '"':
                if ch == "\\" and nxt:
                    if nxt in '$`"\\\n':
                        if nxt != "\n":
                            self.cur.append(nxt)
                        i += 2
                        continue
                    self.cur.append(ch)
                    i += 1
                    continue
                if ch == '"':
                    self.quote = None
                    i += 1
                    continue
                if ch == "$" and nxt == "(":
                    self.open_frame("paren")
                    i += 2
                    continue
                if ch == "`":
                    self.open_frame("tick")
                    i += 1
                    continue
                self.cur.append(ch)
                i += 1
                continue

            # Unquoted text.
            self.skeleton.append(ch)
            if ch == "\\" and nxt:
                if nxt != "\n":
                    self.cur.append(nxt)
                    self.have_tok = True
                i += 2
                continue
            if ch == "#" and not self.cur and not self.have_tok:
                nl = text.find("\n", i)
                i = n if nl == -1 else nl
                continue
            if ch == "'":
                self.quote = "'"
                self.have_tok = True
                i += 1
                continue
            if ch == "$" and nxt == "'":
                self.quote = "$'"
                self.have_tok = True
                i += 2
                continue
            if ch == '"':
                self.quote = '"'
                self.have_tok = True
                i += 1
                continue
            if ch == "$" and nxt == "(":
                self.open_frame("paren")
                i += 2
                continue
            if ch == "`":
                if self.frames and self.frames[-1][0] == "tick":
                    self.close_frame()
                else:
                    self.open_frame("tick")
                i += 1
                continue
            if ch == ")":
                if self.frames and self.frames[-1][0] == "paren":
                    self.close_frame()
                else:
                    self.push_command()
                i += 1
                continue
            if ch == "(":
                self.push_command()
                i += 1
                continue
            if ch == "\n":
                self.push_command()
                i += 1
                if self.heredocs:
                    i = self.consume_heredocs(i)
                continue
            if ch == ";":
                self.push_command()
                i += 1
                continue
            if ch == "|":
                if nxt == "|":
                    self.push_command()
                    i += 2
                else:
                    self.push_command(pipe=True)
                    i += 2 if nxt == "&" else 1
                continue
            if ch == "&":
                if nxt == ">":
                    self.push_token()
                    i += 2
                    if i < n and text[i] == ">":
                        i += 1
                    self.redirect = ">"
                    continue
                self.push_command()
                i += 2 if nxt == "&" else 1
                continue
            if ch == ">":
                if "".join(self.cur).isdigit():
                    self.cur = []
                self.push_token()
                if nxt == "(":
                    self.open_frame("paren", procsub=True)
                    i += 2
                    continue
                i += 1
                if i < n and text[i] in ">|&":
                    i += 1
                self.redirect = ">"
                continue
            if ch == "<":
                if "".join(self.cur).isdigit():
                    self.cur = []
                self.push_token()
                if text.startswith("<<<", i):
                    self.redirect = "<<<"
                    i += 3
                    continue
                if nxt == "<":
                    i += 2
                    strip_tabs = i < n and text[i] == "-"
                    if strip_tabs:
                        i += 1
                    delim, quoted, i = self.read_heredoc_word(i)
                    self.heredocs.append((delim, strip_tabs, quoted))
                    continue
                if nxt == "(":
                    self.open_frame("paren", procsub=True)
                    i += 2
                    continue
                i += 2 if nxt == "&" else 1
                self.redirect = "<"
                continue
            if ch.isspace():
                self.push_token()
                i += 1
                continue
            self.cur.append(ch)
            i += 1

        while self.frames:
            self.close_frame()
        self.push_command()
        return self.segs


def extract_substitutions(body):
    """Return the inner text of $(...) and `...` found in heredoc text."""
    found = re.findall(r"`([^`]*)`", body)
    i = 0
    while True:
        start = body.find("$(", i)
        if start == -1:
            break
        depth, j = 1, start + 2
        while j < len(body) and depth:
            if body[j] == "(":
                depth += 1
            elif body[j] == ")":
                depth -= 1
            j += 1
        found.append(body[start + 2:j - 1])
        i = j
    return found


def command_of(seg):
    idx = resolve_command(seg.tokens)
    if idx >= len(seg.tokens):
        return None, []
    return os.path.basename(seg.tokens[idx]), seg.tokens[idx + 1:]


def shell_c_script(args):
    """Return the script passed to `sh -c SCRIPT`, if any."""
    k = 0
    while k < len(args):
        a = args[k]
        if a == "--":
            return None
        if a in ("-o", "+o", "-O", "+O"):
            k += 2
            continue
        if a.startswith("-") and not a.startswith("--") and "c" in a[1:]:
            for b in args[k + 1:]:
                if not b.startswith(("-", "+")):
                    return b
            return None
        if not a.startswith(("-", "+")):
            return None
        k += 1
    return None


def is_dangerous_rm_target(t):
    if "$(" in t or "`" in t:
        return False
    home = r"(~|\$HOME|\$\{HOME\})"
    patterns = [
        r"/*",                       # /
        r"/+[^/]+/*",                # /etc, /usr, /home
        home + r"/*",                # ~ and $HOME
        r"(\./*)?\.{1,2}/*",         # . and ..
        r"(\./*|/+|" + home + r"/+)?\*",  # *, ./*, /*, ~/*
        r"\.\*",                     # .*
    ]
    return any(re.fullmatch(p, t) for p in patterns)


def check_rm(args):
    recursive = force = False
    targets = []
    end_opts = False
    for a in args:
        if not end_opts and a == "--":
            end_opts = True
            continue
        if not end_opts and a.startswith("--"):
            recursive |= a == "--recursive"
            force |= a == "--force"
            continue
        if not end_opts and a.startswith("-") and len(a) > 1:
            recursive |= "r" in a or "R" in a
            force |= "f" in a
            continue
        targets.append(a)
    if recursive and force and any(is_dangerous_rm_target(t) for t in targets):
        return "Recursive force delete of a root, home, project or wildcard path is blocked."
    return None


SED_EXEC_RE = re.compile(r"s([^\w\s\\])(?:\\.|(?!\1).)*\1(?:\\.|(?!\1).)*\1[A-Za-z0-9]*e")
SETUID_RE = re.compile(r"[ugoa]*[+=][rwxXt]*s[rwxXst]*")


def check_segment(seg, pipelines, depth):
    for op, target in seg.redirects:
        if op == ">" and re.match(r"/dev/(sd|nvme|hd|vd|xvd|mmcblk)", target):
            return "Writing to a block device is blocked."

    name, args = command_of(seg)
    if name is None:
        return None

    if name == "find":
        return check_find(args)
    if name == "rm":
        return check_rm(args)
    if name.startswith("mkfs"):
        return "mkfs is blocked."
    if name == "dd" and any(a.startswith("of=/dev/") for a in args):
        return "dd to a device is blocked."
    if name in ("truncate", "shred"):
        return f"{name} is blocked."
    if name == "chmod":
        if any(a in ("777", "0777") for a in args):
            return "chmod 777 is blocked."
        if any(SETUID_RE.fullmatch(a) for a in args):
            return "chmod setuid/setgid is blocked."
    if name == "eval":
        if any("$" in a or "`" in a for a in args):
            return "eval with variables or substitutions is blocked."
        return analyze(" ".join(args), depth + 1)
    if name in SHELLS:
        if seg.procsub:
            return "Running a shell on process substitution is blocked."
        if seg.pipe_in:
            for other in pipelines[seg.pipeline]:
                if other.seq >= seg.seq:
                    continue
                oname, oargs = command_of(other)
                if oname in FETCHERS:
                    return "Piping a download into a shell is blocked."
                if oname == "base64" and any(
                    a in ("-d", "-D", "--decode") or re.fullmatch(r"-[A-Za-z]*d[A-Za-z]*", a)
                    for a in oargs
                ):
                    return "Piping base64-decoded data into a shell is blocked."
        script = shell_c_script(args)
        if script is not None:
            return analyze(script, depth + 1)
    if name == "sed" and any(SED_EXEC_RE.search(a) for a in args):
        return "sed with the execute flag is blocked."
    if name in AWKS and any(re.search(r"\bsystem\s*\(", a) for a in args):
        return "awk system() calls are blocked."
    return None


def analyze(text, depth=0):
    if depth > MAX_DEPTH:
        return "Command nesting is too deep to check."
    parser = Parser(text)
    segs = parser.parse()
    skeleton = "".join(parser.skeleton)
    if re.search(r":\s*\(\s*\)\s*\{[^}]*:\s*\|\s*:", skeleton):
        return "Fork bomb pattern detected."
    pipelines = {}
    for seg in segs:
        pipelines.setdefault(seg.pipeline, []).append(seg)
    for seg in segs:
        violation = check_segment(seg, pipelines, depth)
        if violation:
            return violation
    for nested in parser.extra:
        violation = analyze(nested, depth + 1)
        if violation:
            return violation
    return None


violation = analyze(command)
if violation:
    print(violation)
PY
    ); then
        block "Bash guard failed - fail-closed"
    fi
else
    # Regex fallback (not quote-aware).
    find_root_pattern='(^|[;&|(]|\$\(|`)[[:space:]]*(command[[:space:]]+)?find([[:space:]]+-[^[:space:]]+)*[[:space:]]+["'\'']?/+["'\'']?([[:space:]]|$|[;&|)])'
    if printf '%s' "$command" | grep -qE '(^|[;&|(]|`|\$\()[[:space:]]*(command[[:space:]]+)?([^[:space:]]*/)?find([[:space:]]|$)'; then
        if ! printf '%s' "$command" | grep -qE 'find([[:space:]]|$)[^;&|]*[[:space:]]-maxdepth[[:space:]]+[0-9]+'; then
            block "find is blocked unless it specifies -maxdepth N (for example: find . -maxdepth 3 -name '*.py')."
        fi
        if printf '%s' "$command" | grep -qE "$find_root_pattern"; then
            block "find searching / is blocked. Scope the search to the project or a specific directory."
        fi
    fi

    dangerous_patterns='(^|[;&|[:space:]])(rm[[:space:]]+-[^[:space:]]*r[^[:space:]]*f|rm[[:space:]]+-[^[:space:]]*f[^[:space:]]*r)[[:space:]]+(/|~|\*|\$HOME|\$\{HOME\})([[:space:]]|$|[;&|)]|/|\*)|>[[:space:]]*/dev/(sd|nvme|hd)|(^|[;&|[:space:]])(mkfs|dd[[:space:]]+.*of=/dev/)|chmod[[:space:]]+(-[[:alpha:]]*R[[:space:]]+)?777|chmod[[:space:]]+[+][sS]|:\(\)\{.*\}|(curl|wget)[^|]*\|[[:space:]]*(sh|bash)|(^|[;&|[:space:]])(truncate|shred)[[:space:]]'
    if printf '%s' "$command" | grep -qE "$dangerous_patterns"; then
        block "Dangerous command pattern detected"
    fi
    obfuscation_patterns='eval[[:space:]]+[^[:space:]]*\$|base64[[:space:]]+(-d|--decode).*\|[[:space:]]*(sh|bash)|sed[^|]*/[eE]([^[:alnum:]]|$)|awk[^|]*system[[:space:]]*\(|(bash|sh)[[:space:]]+<\('
    if printf '%s' "$command" | grep -qE "$obfuscation_patterns"; then
        block "Obfuscated execution pattern detected"
    fi
fi

if [ -n "$violation" ]; then
    block "$violation"
fi

exit 0
