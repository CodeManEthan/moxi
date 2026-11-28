"""turns' OpenCode plugin file: where it ships, and the settings file beside it.

The plugin (`opencode-plugin/moxi-turns-guards.js` in this package) judges each OpenCode
tool call by the guards-only ping (`guards_ping`), and refuses a call the removal or
no-nested-agents guard covers by the record of the last table when the ping doesn't
answer. It reads the ping's command and the record's path from `SETTINGS_FILE` beside
itself, which `write_settings` writes: `{"ping": [argv...], "guards_seen": path}`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

#: The plugin's file name, in this package's `opencode-plugin` directory.
PLUGIN_FILE = "moxi-turns-guards.js"
#: The settings file the plugin reads beside itself.
SETTINGS_FILE = "moxi-turns-guards.json"
#: The ping's console script.
PING_SCRIPT = "moxi-turns-ping"


def plugin_source() -> Path:
    """The plugin file this package ships."""
    return Path(__file__).parent / "opencode-plugin" / PLUGIN_FILE


def ping_argv() -> list[str]:
    """The guards-only ping's command for OpenCode, from this environment's scripts.
    Raises `FileNotFoundError` when the environment holds no ping."""
    from moxi import paths

    return [str(paths.script(PING_SCRIPT)), "--guards-only", "--harness", "opencode"]


def write_settings(plugin_dir, *, ping: list[str] | None = None,
                   env: Mapping[str, str] | None = None) -> Path:
    """Write `SETTINGS_FILE` in `plugin_dir`, the directory the plugin sits in: the
    ping's command (`ping`, default `ping_argv()`) and the record's path for `env`.
    Returns its path; raises `OSError` when it can't be written."""
    from moxi import files

    from .guards import seen

    path = Path(plugin_dir) / SETTINGS_FILE
    data = {"ping": list(ping) if ping is not None else ping_argv(),
            "guards_seen": str(seen.record_path(env))}
    files.atomic_write(path, json.dumps(data, indent=1) + "\n", mode=0o644)
    return path


__all__ = ["PING_SCRIPT", "PLUGIN_FILE", "SETTINGS_FILE", "ping_argv", "plugin_source",
           "write_settings"]
