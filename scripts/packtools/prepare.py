"""Installs a pack for headlessmc-mcp, which then launches and controls it."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import keybinds, packops, perf, spark
from .build import export_if_changed
from .clients import require_unused
from .core import CACHE, Pack, SetupError, check, pinned_file_name, pinned_mod, place, say
from .instance import install_client, locked, prepare, remove_broken_version
from .jvm import CLIENT_FILE, CLIENT_MEMORY, SERVER_FILE, SERVER_MEMORY, read_options, write_options
from .levels import write_client_options
from .mcp import FILES, Session
from .process import free_port, is_free

CONTROL_MOD = "hmc-specifics"


def client(pack: Pack, with_packops: bool, with_spark: bool, fresh_keys: bool = False) -> None:
    """The exported pack as a profile for launch_client. Its worlds stay, and its keys unless fresh_keys."""
    require_login()
    if fresh_keys:
        keybinds.require_default_options(pack)
    folder = pack.run_dir("mcp-client")
    mods = spark.mods(pack) if with_spark else []
    port = packops.INSPECT_PORT
    if with_packops:
        mods.append(packops.jar_for(pack))
        if not is_free(port):
            raise SetupError(
                f"Port {port} is in use. Stop the game with Packops first, so that its tools reach one game."
            )
    place_control_mod(pack)
    with locked(pack.run_dir(".mcp-client.lock")):
        require_unused(folder)
        export_if_changed(pack)
        install_client(pack, folder, fresh=False, mods=mods)
        write_client_options(folder)
        if fresh_keys:
            keybinds.forget_keys(pack, folder)
        options = read_options(pack.dir / CLIENT_FILE, CLIENT_MEMORY)
        write_options(folder / CLIENT_FILE, [*options, *(spark.OPTIONS if with_spark else ())])
        if with_packops:
            packops.configure(folder, port)
            keybinds.link_shares(pack, folder)
        else:
            packops.remove_config(folder)
        remove_broken_version(FILES / "minecraft" / "versions", pack.mc_version)
        register(pack, "profile", pack.slug, folder)
    say(f"[{pack.slug}] ready. Launch it with the headlessmc MCP tool:")
    say("  launch_client " + json.dumps({"profile": pack.slug, "headless": False, "offline": True}))
    if with_spark:
        spark.show_calls(pack, client=True)


def server(pack: Pack, questpack: str | None, fresh_quests: bool, with_spark: bool) -> None:
    """The exported server with Packops, for start_server. Its world and edited quests stay."""
    mods = [packops.jar_for(pack), *(spark.mods(pack) if with_spark else [])]
    folder, name = pack.run_dir("inspect"), f"{pack.slug}-server"
    port, mcp_port = free_port(), packops.inspect_port()
    with locked(pack.run_dir(".inspect.lock")):
        require_unused(folder)
        export_if_changed(pack)
        # Registering runs the NeoForge installer in the folder, so the pack's files have to come after it.
        prepare(folder, fresh=False)
        register(pack, "server", name, folder)
        perf.install_inspect_server(pack, port, mcp_port, mods, questpack, fresh_quests)
        options = read_options(folder / SERVER_FILE, SERVER_MEMORY)
        write_options(folder / SERVER_FILE, [*options, *(spark.OPTIONS if with_spark else ())])
        become_java(folder / "run.sh")
    say(f"[{pack.slug}] ready. Start it with the headlessmc MCP tool:")
    say("  start_server " + json.dumps({"name": name}))
    say(f"Then: Packops at http://127.0.0.1:{mcp_port}/mcp, and players join 127.0.0.1 port {port}.")
    if with_spark:
        spark.show_calls(pack, client=False)


def require_login() -> None:
    if not any((CACHE / "headlessmc" / ".auth").glob("*/.accounts.json")):
        raise SetupError("Without a login the game is not drawn. Run once: bin/hmc account login")


def place_control_mod(pack: Pack) -> None:
    """headlessmc-mcp would download this mod without checking it, but uses a file that is already here."""
    mod = pinned_mod(pack, CONTROL_MOD)
    if mod is None:
        raise SetupError(f"testing/mods.json has no {CONTROL_MOD} for {pack.mc_version} {pack.loader[0]}.")
    place(mod, FILES / "mcp" / CONTROL_MOD / pinned_file_name(pack, CONTROL_MOD))


def register(pack: Pack, kind: str, name: str, folder: Path) -> None:
    """Tells headlessmc-mcp about this folder. Clients and servers share one list of names."""
    wanted = (pack.loader[0], pack.mc_version, pack.loader_build, folder)
    file = FILES / "profiles" / f"{name}.json"
    if _registered(file) == wanted:
        return
    say(f"Installing Minecraft {pack.mc_version} with {' '.join(pack.loader)} (once, about half a minute)...")
    # For a client, -f would reinstall the loader that the packs share, and then fail because no new version appeared.
    force = "-f " if kind == "server" else ""
    file.unlink(missing_ok=True)
    with Session() as session:
        session.hmc(f'{kind} add {force}-n {name} -d "{folder}" {" ".join(wanted[:3])}')
    check(_registered(file) == wanted, f"HeadlessMC did not register {name}.")


def _registered(file: Path) -> tuple[str, str, str, Path] | None:
    try:
        saved = json.loads(file.read_text())
        version = saved["version"]
        return version["platform"], version["version"], version["build"], Path(unquote(urlparse(saved["path"]).path))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def become_java(script: Path) -> None:
    """Lets Java replace the shell. Otherwise stopping the script leaves the server running. Also without its window."""
    text, changes = re.subn(r'^java (.*) "\$@"$', r'exec java \1 nogui "$@"', script.read_text(), flags=re.MULTILINE)
    check(changes == 1, f"{script} does not start Java the way NeoForge's script does.")
    script.write_text(text)
