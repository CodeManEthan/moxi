"""Read turns' hook placements for the install list."""

from collections.abc import Mapping
from pathlib import Path
from shutil import which

from moxi import harnesses, harnessfile, paths
from moxi.choices import ON, Choice


def lines(env: Mapping[str, str]) -> list[Choice]:
    """List harnesses with a user hook, from their files and without running them."""
    from . import opencode_plugin, pi_setup

    found = (
        ("claude", _claude(env)),
        ("codex", _codex(env)),
        ("grok", _grok(env)),
        ("opencode", opencode_plugin.is_placed(env) and opencode_plugin.installed(env)
         and opencode_plugin.points(env)["pre"]),
        ("pi", pi_setup.row(env).state in ("ok", "warn")),
    )
    names = [harnesses.display_name(name, env) for name, placed in found if placed]
    if not names:
        return []
    where = ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]
    return [Choice("turns", ON, f"Hooks in {where}", None)]


def _claude(env: Mapping[str, str]) -> bool:
    """Read the user plugin registry and settings used by Claude Code."""
    if which("claude", path=env.get("PATH")) is None:
        return False

    from . import claude_setup, plugin_place

    try:
        home = paths.claude_home(env)
        registry = plugin_place.read_json(home / "plugins" / "installed_plugins.json")
        settings = harnessfile.Doc(home / "settings.json", "json").data
    except (LookupError, harnessfile.Refused):
        return False
    if settings.get("disableAllHooks") is True:
        return False
    plugins = registry.get("plugins") if isinstance(registry, dict) else None
    if not isinstance(plugins, dict):
        return False
    enabled = settings.get("enabledPlugins")
    for name in (claude_setup.RUNNER, claude_setup.GATE):
        plugin = f"{name}@{claude_setup.MARKETPLACE}"
        if isinstance(enabled, dict) and enabled.get(plugin) is False:
            continue
        entries = plugins.get(plugin)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("scope") != "user":
                continue
            path = entry.get("installPath")
            if isinstance(path, str) and Path(path).is_absolute():
                hooks_dir = Path(path) / "hooks"
                hooks = plugin_place.read_json(hooks_dir / "hooks.json")
                scripts = hooks.get("modules") if isinstance(hooks, dict) else None
                if (isinstance(scripts, list) and "./register.ts" in scripts
                        and (hooks_dir / "register.ts").is_file()):
                    return True
    return False


def _codex(env: Mapping[str, str]) -> bool:
    """Read the placed hook and whether Codex trusts it with hooks enabled."""
    from moxi.config import ConfigError

    from . import codex_appserver, codex_hooks, codex_user

    try:
        if codex_user.find_program(env) is None:
            return False
        placed = codex_user.find(env)
        if placed is None or not codex_user.ping_present(placed.group):
            return False
        status = codex_user.codex_hook_trust(placed.path, codex_user.EVENT, placed.index,
                                            env=env)
    except (LookupError, ConfigError, codex_appserver.ProgramMissing, codex_user.CodexConfigError):
        return False
    return status == codex_hooks.TRUSTED


def _grok(env: Mapping[str, str]) -> bool:
    """Read the placed command and the ping its script names."""
    from . import grok_user

    if not grok_user.is_placed(env) or not grok_user.installed(env):
        return False
    hook = grok_user._group(grok_user._read_hook(grok_user.hook_path(env)))
    if hook is None:
        return False
    wanted = grok_user.wanted_hook(env, names_now=())["hooks"][grok_user.EVENT][0]
    ping = grok_user.placed_ping(env)
    return hook.get("hooks") == wanted["hooks"] and ping is not None and Path(ping).is_file()
