# Builds, tests and profiles the modpacks in packs/. See README.md.

set positional-arguments

export PYTHONPATH := justfile_directory() / "scripts"

_default:
    @just --list --unsorted

# Install the pinned tools
setup:
    MISE_TRUSTED_CONFIG_PATHS="$PWD" mise install

# Create a pack: just new my-pack [--mc 1.21.1] [--loader neoforge=21.1.268] [--target multiplatform]
new slug *options:
    @python3 -m packtools new "$@"

# Make a pack from a .mrpack or CurseForge .zip: just import my-pack pack.mrpack [--target multiplatform]
[no-cd]
import slug file *options:
    @python3 -m packtools import "$@"

# Download and verify a pack's mods
fetch slug:
    @python3 -m packtools fetch "$@"

# Download, export and verify a pack (test level 1)
check slug:
    @python3 -m packtools check "$@"

# Build and verify a pack's archives
export slug:
    @python3 -m packtools export "$@"

# Run a pack's server in this terminal [--port 25565]
server slug *options: (export slug)
    @python3 -m packtools server "$@"

# Play a pack in a normal window
client slug: (export slug)
    @python3 -m packtools client "$@"

# Test a pack: static checks, server, client, join [--levels 1,2,3,4]
test slug *options:
    @python3 -m packtools test "$@"

# Test every pack
test-all:
    @python3 -m packtools test-all

# Profile a pack (test level 5) [--save-baseline] [--seconds 60] [--load 1]
profile slug *options:
    @python3 -m packtools profile "$@"

# Show what changed since the baseline
profile-compare slug:
    @python3 -m packtools profile-compare "$@"

# Keep a server with Questy and spark running for bin/questy
inspect slug:
    @python3 -m packtools inspect "$@"

# Check the scripts themselves
lint:
    uv run ruff format --check .
    uv run ruff check .
    uv run mypy
    uv run pytest -q
    shellcheck bin/* scripts/*.sh
