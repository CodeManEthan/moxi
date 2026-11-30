"""turns' OpenCode plugin: the file it ships, the settings file beside it, and where
turns places both so every OpenCode run on the machine is judged.

The plugin (`opencode-plugin/moxi-turns-guards.js` in this package) judges each OpenCode
tool call by the guards-only ping (`guards_ping`), and refuses a call the removal or
no-nested-agents guard covers by the record of the last table when the ping doesn't
answer. It reads the ping's command and the record's path from `SETTINGS_FILE` beside
itself, which `write_settings` writes: `{"ping": [argv...], "guards_seen": path}`.
The plugin is one default export that OpenCode 1 and OpenCode 2 both load, as the file's
header says.

Where. turns' setup (`place`) puts both files in the user's OpenCode plugin folder
(`plugin_dir`): `opencode/plugins` under `XDG_CONFIG_HOME` when it is set, else under
`.config` in the home folder, on every system. OpenCode loads each `*.js` or `*.ts` at the
top level of that folder as a plugin, in every run: one typed by hand, and the
`opencode serve` turns' host starts. The JSON file beside it is not loaded, and no other
`.js` of turns' sits there. A run started with `--pure` (or `OPENCODE_PURE=1`) loads no
plugin and is unguarded.

What it costs. OpenCode's hook has no tool filter, so every tool call starts one short
ping process.

Setup places it only where OpenCode is installed (`installed`: `opencode` on PATH, else
in OpenCode's installer folder, as the host finds it), and makes no OpenCode folder where
it isn't. Removal takes the files out whether or not OpenCode is still installed.

Removal (`remove`) takes the two files out and leaves the folder and every other file in
it, and the `package.json`, `package-lock.json`, `node_modules` and `.gitignore` OpenCode
writes into its config folder, which are OpenCode's. The doctor's row (`row`) names a
plugin that is missing where OpenCode is installed, and fails a placed plugin OpenCode
can't load.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path

#: The plugin's file name, in this package's `opencode-plugin` directory.
PLUGIN_FILE = "moxi-turns-guards.js"
#: The settings file the plugin reads beside itself.
SETTINGS_FILE = "moxi-turns-guards.json"
#: The ping's console script.
PING_SCRIPT = "moxi-turns-ping"
#: The plugin folder under that root: OpenCode's config folder, then its plugins.
PLUGIN_SUBDIR = ("opencode", "plugins")
#: The doctor row's name.
ROW = "OpenCode plugin"
_FIX = "moxi install turns"
#: The line setup says when it skips OpenCode's step.
SKIPPED = ("OpenCode is not installed; skipped its guards plugin. Run moxi install turns "
           "again once OpenCode is installed to place it.")
#: How each doctor row that speaks of OpenCode's plugin says OpenCode isn't here
#: (`installed`).
NOT_INSTALLED = "OpenCode is not installed here"


def installed(env: Mapping[str, str] | None = None) -> bool:
    """Whether OpenCode is installed here, found as turns' OpenCode host finds it
    (`opencode.resolve_binary`): `opencode` on `env`'s PATH, else in OpenCode's installer
    folder."""
    from . import opencode

    return opencode.resolve_binary((os.environ if env is None else env).get("PATH")) \
        is not None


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


def plugin_dir(env: Mapping[str, str] | None = None) -> Path:
    """The user's OpenCode plugin folder for `env` (`os.environ` when None), by OpenCode's
    rule on every system: `XDG_CONFIG_HOME` when it is set and not empty, else `.config`
    in the home folder, then `opencode/plugins`."""
    from moxi import paths

    effective = os.environ if env is None else env
    given = effective.get("XDG_CONFIG_HOME")
    base = Path(given) if given else paths.home(effective) / ".config"
    return base.joinpath(*PLUGIN_SUBDIR)


def is_placed(env: Mapping[str, str] | None = None) -> bool:
    """Whether the plugin file is in the user's OpenCode plugin folder."""
    try:
        return (plugin_dir(env) / PLUGIN_FILE).is_file()
    except LookupError:
        return False


def place(env: Mapping[str, str] | None = None, *, ping: list[str] | None = None) -> str:
    """Put the plugin and its settings file in the user's OpenCode plugin folder, each
    written only when it differs. Returns one line saying what it did. Raises `OSError`
    when a file can't be written, and `FileNotFoundError` when this environment holds no
    ping."""
    from moxi import files

    from .guards import seen

    plugins_dir = plugin_dir(env)
    source = plugin_source().read_bytes()
    settings = {"ping": list(ping) if ping is not None else ping_argv(),
                "guards_seen": str(seen.record_path(env))}
    plugins_dir.mkdir(parents=True, exist_ok=True)
    wrote = False
    target = plugins_dir / PLUGIN_FILE
    if _read_bytes(target) != source:
        files.atomic_write(target, source, mode=0o644)
        wrote = True
    if _read_json(plugins_dir / SETTINGS_FILE) != settings:
        write_settings(plugins_dir, ping=settings["ping"], env=env)
        wrote = True
    if wrote:
        return f"placed the OpenCode guards plugin in {plugins_dir}"
    return f"the OpenCode guards plugin is in place in {plugins_dir}"


def remove(env: Mapping[str, str] | None = None) -> list[str]:
    """Take the plugin and its settings file out of the user's OpenCode plugin folder,
    leaving the folder and every other file in it. Returns a line when it removed one.
    Raises `OSError` when a file can't be removed."""
    try:
        plugins_dir = plugin_dir(env)
    except LookupError:
        return []
    removed = False
    for name in (PLUGIN_FILE, SETTINGS_FILE):
        try:
            (plugins_dir / name).unlink()
        except FileNotFoundError:
            continue
        removed = True
    return [f"removed the OpenCode guards plugin from {plugins_dir}"] if removed else []


def _read_bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def _unloadable_detail(target: Path, placed: bytes) -> str | None:
    """Why OpenCode can't load the placed plugin at `target`, or None when it can: a
    plugin with no default export is refused by OpenCode 2, and one that isn't valid
    JavaScript is refused by every OpenCode. The JavaScript check runs `node`'s module
    syntax check when `node` is here and never runs the plugin; without `node` a text
    with a default export is taken as loadable."""
    try:
        text = placed.decode("utf-8")
    except UnicodeDecodeError:
        return (f"{target} can't be loaded by OpenCode: it isn't valid JavaScript "
                f"(not UTF-8 text), so OpenCode runs every call unguarded")
    node = shutil.which("node")
    if node is not None:
        try:
            done = subprocess.run([node, "--input-type=module", "--check"],
                                  input=placed, capture_output=True, check=False,
                                  timeout=10)
        except (OSError, subprocess.SubprocessError):
            done = None
        if done is not None and done.returncode != 0:
            said = done.stderr.decode("utf-8", "replace")
            reason = next((line.strip() for line in said.splitlines()
                           if "SyntaxError" in line), "a syntax error")
            return (f"{target} can't be loaded by OpenCode: it isn't valid "
                    f"JavaScript ({reason}), so OpenCode runs every call unguarded")
    if not re.search(r"\bexport\s+default\b", text):
        return (f"{target} can't be loaded by OpenCode 2: it has no default export "
                f"holding `id` and `setup`, so OpenCode runs every call unguarded")
    return None


def _read_json(path: Path):
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def row(env: Mapping[str, str] | None = None):
    """The doctor's row for turns' plugin in the user's OpenCode plugin folder.

    It passes when the plugin there is the one this package ships and its settings file
    names a ping that exists. With OpenCode not installed here (`installed`) the row
    reads `off`, saying so, whether or not the plugin is left in the folder from before:
    nothing loads it until OpenCode is installed, and then the row checks it. A missing
    plugin fails. A placed plugin OpenCode can't load fails, naming why: one with no
    default export, which OpenCode 2 refuses, or one that isn't valid JavaScript.
    Settings that don't read, name no ping or name one that
    isn't there fail: the plugin then judges every call by the record alone. A plugin
    other than this package's that OpenCode can load, or settings naming another
    environment's ping or record, warn."""
    from moxi.doctor import Row

    from .config import MODULE
    from .guards import seen

    if not installed(env):
        if is_placed(env):
            return Row(MODULE, ROW, "off", f"{NOT_INSTALLED}; turns' plugin from before "
                       f"is still in {plugin_dir(env)}, unchecked until OpenCode is "
                       "installed")
        return Row(MODULE, ROW, "off", f"{NOT_INSTALLED}, so turns places no plugin for "
                   "it; moxi install turns places it once OpenCode is installed")
    try:
        plugins_dir = plugin_dir(env)
    except LookupError as exc:
        return Row(MODULE, ROW, "fail", f"OpenCode's plugin folder can't be found: {exc}")
    target = plugins_dir / PLUGIN_FILE
    placed = _read_bytes(target)
    if placed is None:
        return Row(MODULE, ROW, "fail", f"turns' guards plugin is missing from "
                   f"{plugins_dir}: OpenCode runs every call unguarded", _FIX)
    unloadable = _unloadable_detail(target, placed)
    if unloadable is not None:
        return Row(MODULE, ROW, "fail", unloadable, _FIX)
    settings = _read_json(plugins_dir / SETTINGS_FILE)
    ping = settings.get("ping") if isinstance(settings, dict) else None
    if not (isinstance(ping, list) and ping and all(isinstance(a, str) for a in ping)):
        return Row(MODULE, ROW, "fail", f"{plugins_dir / SETTINGS_FILE} doesn't name the "
                   "ping, so the plugin judges every call by the record alone", _FIX)
    if not Path(ping[0]).is_file():
        return Row(MODULE, ROW, "fail", f"{plugins_dir / SETTINGS_FILE} names a ping that "
                   f"isn't there ({ping[0]}), so the plugin judges every call by the record "
                   "alone", _FIX)
    warns = []
    if placed != plugin_source().read_bytes():
        warns.append(f"{target} differs from the plugin this turns ships")
    try:
        here = ping_argv()
    except FileNotFoundError:
        here = None
    if here is not None and ping != here:
        warns.append(f"its settings name another environment's ping ({ping[0]})")
    if settings.get("guards_seen") != str(seen.record_path(env)):
        warns.append("its settings name another record of the last guard table")
    if warns:
        return Row(MODULE, ROW, "warn", "; ".join(warns), _FIX)
    return Row(MODULE, ROW, "ok", f"in {plugins_dir}; every OpenCode run loads it but one "
               "started with --pure")


__all__ = ["NOT_INSTALLED", "PING_SCRIPT", "PLUGIN_FILE", "PLUGIN_SUBDIR", "ROW",
           "SETTINGS_FILE", "SKIPPED", "installed", "is_placed", "place", "ping_argv", "plugin_dir",
           "plugin_source", "remove", "row", "write_settings"]
