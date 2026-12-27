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

# Download, export and verify a pack, and update its README.md
check slug:
    @python3 -m packtools check "$@"

# Build and verify a pack's archives
export slug:
    @python3 -m packtools export "$@"

# Run a pack's server in this terminal [--port 25565]
server slug *options: (export slug)
    @python3 -m packtools server "$@"

# Play a pack in a normal window
client slug:
    @python3 -m packtools client "$@"

# Check a pack and update its instance in Prism Launcher, or make it [--dry-run] [--reset config/some-file.toml]
prism slug *options:
    @python3 -m packtools prism "$@"

# Play a pack in Prism Launcher, as last synced
prism-launch slug:
    @python3 -m packtools prism-launch "$@"

# Launch a pack's server, then its client in a normal window [--only server]
test slug *options:
    @python3 -m packtools test "$@"

# Check and test every pack
test-all:
    @python3 -m packtools test-all

# Profile a pack's server, or its client in a window [--client [--new-scene]] [--save-baseline] [--spark] [--seconds 60] [--load 1 | --world FOLDER], or how fast it makes terrain --worldgen
[no-cd]
profile slug *options:
    @python3 -m packtools profile "$@"

# Show what changed since the baseline [--client | --worldgen] [--world FOLDER]
[no-cd]
profile-compare slug *options:
    @python3 -m packtools profile-compare "$@"

# Show the time per mod from a profile that spark saved: just spark-report my-pack [file] [--client]
[no-cd]
spark-report slug *options:
    @python3 -m packtools spark-report "$@"

# Make a world, generate it in advance with Distant Horizons and zip it [--name pregen] [--radius 128] [--dimension minecraft:overworld] [--seed S] [--world-type amplified] [--biome minecraft:desert] [--no-structures] [--no-zip]
pregen slug *options:
    @python3 -m packtools pregen "$@"

# Zip a world that `just pregen` made: just zip-world my-pack [name]
zip-world slug *name:
    @python3 -m packtools zip-world "$@"

# Install a pack for headlessmc-mcp, which agents launch it with [--packops] [--fresh-keys] [--spark] [--server [--questpack ID] [--fresh-quests]]
prepare slug *options:
    @python3 -m packtools prepare "$@"

# Save the quests edited on the server of `just prepare --server` as a patch for the pack
quests-pull slug:
    @python3 -m packtools quests-pull "$@"

# Draw the keys of the running client of `just prepare --packops`, next to the pack's own, as an HTML page
keymap slug:
    @python3 -m packtools keymap "$@"

# List what the other commands left behind and can make again, and delete it with --yes: just clean [my-pack] [--yes]
clean *options:
    @python3 -m packtools clean "$@"

# Remove a pack, with its downloads and test folders. Lists them first, and does it with --yes
remove slug *options:
    @python3 -m packtools remove "$@"

# Write the short README.md of a pack, or of every pack: just readme [my-pack]
readme *slug:
    @python3 -m packtools readme "$@"

# Write a public player page for a pack [--output PATH] [--refresh-meta] [--require-meta] [--refresh-names]
site slug *options:
    @python3 -m packtools site "$@"

# Write the front page and the page of every listed pack [--refresh-meta] [--require-meta] [--refresh-names]
site-index *options:
    @python3 -m packtools site-index "$@"

# Write the front page and every pack's page, and remove the pages of packs that are gone [--refresh-meta] [--require-meta] [--refresh-names]
sites *options:
    @python3 -m packtools sites "$@"

# Check the scripts themselves
lint:
    uv run ruff format --check .
    uv run ruff check .
    uv run mypy
    uv run pytest -q
    shellcheck bin/hmc* bin/packops bin/pakku bin/guard/bin/java scripts/*.sh
