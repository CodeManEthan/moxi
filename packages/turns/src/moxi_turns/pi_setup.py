"""turns' Pi extension in Pi's global extensions folder, so every Pi run on the machine
loads it, and the doctor's row for it.

The extension (`pi-extension/moxi-turns.ts` in this package, `pi_endpoint.extension_path`)
spawns the session's endpoint and runs turns' guards inside Pi. A launch Moxi composes
loads the package's own file with `-e` (`additions.launch_additions`); this module places
a copy for every other Pi run, a hand-typed one too.

Where. turns' setup (`place`) puts one folder, `moxi-turns` (`extension_dir`), in the
`extensions` folder of Pi's agent folder: `PI_CODING_AGENT_DIR` when it is set and not
empty, else `~/.pi/agent` under the home, each read by Pi's own path rule
(`moxi.paths.pi_agent_dir`), on every system. Pi
loads `index.ts` from each folder there in every run, but one started with
`--no-extensions`, which runs unguarded unless a launch's `-e` names the extension. The
folder holds `index.ts`, the package's extension byte for byte, and `SETTINGS_FILE`
(`pi_endpoint.SETTINGS_FILE`), which names the endpoint command, the last guard table's
record and Pi's hook-results directory (`{"endpoint": [argv...], "guards_seen": path,
"hook_results": dir}`). The endpoint command is the one `claude_setup.endpoint_command`
gives (turns' `claude.endpoint`, else this environment's `moxi-turns-endpoint`); the
extension adds `--harness pi`. A copy loaded with `-e` and this one in one process are
harmless: the extension keeps one endpoint per process, and the second copy does nothing.

Setup places it only where Pi is installed (`installed`: `pi` on PATH), and makes no Pi
folder where it isn't. Removal (`remove`) takes the two files out, then the folder when it
is empty, whether or not Pi is still installed; `extensions` and every other extension
stay, and so does turns' folder while it holds a file a person put there. Writing,
removing and reading the pair, and the settings checks of the row (`row`), are
`plugin_place`'s, which OpenCode's guards plugin shares.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Mapping
from pathlib import Path

#: The extension's folder under Pi's agent folder: its extensions folder, then turns'.
EXTENSION_SUBDIR = ("extensions", "moxi-turns")
#: The extension's file in that folder, the one Pi loads from it.
PLACED_FILE = "index.ts"
#: The doctor row's name.
ROW = "Pi placed extension"
#: The command that places the extension again, as the words of a row's fix.
_INSTALL = ["moxi", "install", "turns"]
#: The line setup says when it skips Pi's step.
SKIPPED = ("Pi is not installed; skipped its extension. Run moxi install turns again once "
           "Pi is installed to place it.")
#: How each doctor row that speaks of Pi's extension says Pi isn't here (`installed`).
NOT_INSTALLED = "Pi is not installed here"
#: What a Pi run does when the placed settings name no endpoint it can start.
_UNGUARDED = "a hand-typed Pi run starts no endpoint and only the guards' stand-in holds"


def installed(env: Mapping[str, str] | None = None) -> bool:
    """Whether Pi is installed here: `pi` on `env`'s PATH (`os.environ` when None), which
    finds `pi.cmd` on Windows through PATHEXT."""
    effective = os.environ if env is None else env
    return shutil.which("pi", path=effective.get("PATH", os.defpath)) is not None


def extension_dir(env: Mapping[str, str] | None = None) -> Path:
    """turns' folder in Pi's global extensions folder for `env` (`os.environ` when None):
    `extensions/moxi-turns` under Pi's agent folder (`moxi.paths.pi_agent_dir`). Raises
    `LookupError` when nothing places the home and the agent folder needs it, or when
    `PI_CODING_AGENT_DIR` is a `file://` URL Pi can't read."""
    from moxi import paths

    return paths.pi_agent_dir(env).joinpath(*EXTENSION_SUBDIR)


def placed_settings(env: Mapping[str, str] | None = None) -> dict:
    """What the placed settings file holds for `env`: the endpoint command, the record of
    the last guard table and Pi's hook-results directory. Raises `claude_setup.SetupError`
    when there is no endpoint command."""
    from . import claude_setup, hookresults
    from .guards import seen

    command = claude_setup.endpoint_command(None if env is None else dict(env))
    return {"endpoint": [str(command)],
            "guards_seen": str(seen.record_path(env)),
            "hook_results": str(hookresults.harness_dir("pi", env))}


def is_placed(env: Mapping[str, str] | None = None) -> bool:
    """Whether the extension file is in turns' folder of Pi's extensions folder."""
    try:
        return (extension_dir(env) / PLACED_FILE).is_file()
    except LookupError:
        return False


def place(env: Mapping[str, str] | None = None) -> str:
    """Put the extension and its settings file in turns' folder of Pi's extensions folder,
    each written only when it differs. Returns one line saying what it did. Raises
    `OSError` when a file can't be written, `LookupError` when the folder can't be found,
    and `claude_setup.SetupError` when there is no endpoint command."""
    from . import pi_endpoint, plugin_place

    target_dir = extension_dir(env)
    data = placed_settings(env)
    source = pi_endpoint.extension_path().read_bytes()
    if plugin_place.write_pair(target_dir, PLACED_FILE, source, pi_endpoint.SETTINGS_FILE,
                               data):
        return f"placed the Pi extension in {target_dir}"
    return f"the Pi extension is in place in {target_dir}"


def remove(env: Mapping[str, str] | None = None) -> list[str]:
    """Take the extension and its settings file out of turns' folder, then the folder
    when it is empty, leaving `extensions` and every other extension. Returns a line when
    it removed one. Raises `OSError` when a file can't be removed."""
    from . import pi_endpoint, plugin_place

    try:
        target_dir = extension_dir(env)
    except LookupError:
        return []
    removed = plugin_place.remove_pair(target_dir, (PLACED_FILE, pi_endpoint.SETTINGS_FILE),
                                       drop_empty_dir=True)
    return [f"removed the Pi extension from {target_dir}"] if removed else []


def _endpoint_here(env: Mapping[str, str] | None) -> list[str] | None:
    """This environment's endpoint command as the settings name it; None without one."""
    from . import claude_setup

    try:
        return [str(claude_setup.endpoint_command(None if env is None else dict(env)))]
    except claude_setup.SetupError:
        return None


def row(env: Mapping[str, str] | None = None):
    """The placed extension's row. With Pi not installed here (`installed`) it reads
    `off`, saying so, and that turns' extension from before is still in the folder,
    unchecked, when it is. Where Pi is installed it fails when the folder can't be found,
    when `index.ts` is missing (a hand-typed Pi run is then unguarded; a Moxi launch still
    loads the package's copy with -e) or differs from the package's, and when the
    settings don't read, name no absolute endpoint command or name one that isn't there;
    it warns when they name another environment's command or another record of the last
    guard table; else it passes."""
    from moxi.doctor import Row

    from . import pi_endpoint, plugin_place
    from .config import MODULE
    from .guards import seen

    if not installed(env):
        if is_placed(env):
            return Row(MODULE, ROW, "off", f"{NOT_INSTALLED}; turns' extension from before "
                       f"is still in {extension_dir(env)}, unchecked until Pi is installed")
        return Row(MODULE, ROW, "off", f"{NOT_INSTALLED}, so turns places no extension for "
                   "it; moxi install turns places it once Pi is installed")
    try:
        target_dir = extension_dir(env)
    except LookupError as exc:
        return Row(MODULE, ROW, "fail", f"Pi's agent folder can't be found: {exc}",
                   problem="Pi's agent folder cannot be found, so the extension cannot "
                   "be placed")
    target = target_dir / PLACED_FILE
    placed = plugin_place.read_bytes(target)
    if placed is None:
        return Row(MODULE, ROW, "fail", f"turns' extension is missing from {target_dir}: "
                   "Pi runs hand-typed sessions without turns' guards (a Moxi launch still "
                   "loads it with -e)",
                   problem="Turns' Pi extension is missing or cannot be read, so a "
                   "hand-typed Pi run has no guards",
                   fix_words="Install turns again so it places the Pi extension",
                   fix_command=_INSTALL)
    if placed != pi_endpoint.extension_path().read_bytes():
        return Row(MODULE, ROW, "fail", f"{target} differs from the extension this turns "
                   "ships",
                   problem="The placed Pi extension is not the copy this turns ships",
                   fix_words="Install turns again so it replaces the Pi extension",
                   fix_command=_INSTALL)
    settings_path = target_dir / pi_endpoint.SETTINGS_FILE
    failed, warns = plugin_place.settings_checks(
        settings_path, plugin_place.read_json(settings_path), key="endpoint",
        noun="endpoint command", unguarded=_UNGUARDED, here=lambda: _endpoint_here(env),
        record=str(seen.record_path(env)), absolute=True)
    if failed is not None:
        if "isn't there" in failed:
            return Row(MODULE, ROW, "fail", failed,
                       problem="The program turns' Pi extension starts is not there, "
                       "so a hand-typed Pi run goes without turns",
                       fix_words="Install turns again so its Pi extension starts the "
                       "right program; if claude.endpoint is set, correct it first",
                       fix_command=_INSTALL)
        return Row(MODULE, ROW, "fail", failed,
                   problem="Turns' Pi extension has no program to start, so a hand-typed "
                   "Pi run goes without turns",
                   fix_words="Install turns again so its Pi extension starts the right program",
                   fix_command=_INSTALL)
    if warns:
        other_command = any(item.startswith("its settings name another environment")
                            for item in warns)
        other_record = any(item.startswith("its settings name another record")
                           for item in warns)
        if other_command and other_record:
            problem = "The settings of turns' Pi extension do not match this install of turns"
        elif other_command:
            problem = "Turns' Pi extension starts a different command than this install of turns would"
        else:
            problem = ("Turns' Pi extension does not name the file where turns notes "
                       "which guards are on")
        return Row(MODULE, ROW, "warn", "; ".join(warns),
                   problem=problem,
                   fix_words="Install turns again so it rewrites the Pi extension "
                   "settings",
                   fix_command=_INSTALL)
    return Row(MODULE, ROW, "ok", f"in {target_dir}; every Pi run loads it but one started "
               "with --no-extensions")


def rows(env: Mapping[str, str] | None = None) -> list:
    """The doctor's rows for the placed extension: `row`'s, as a list."""
    return [row(env)]


__all__ = ["EXTENSION_SUBDIR", "NOT_INSTALLED", "PLACED_FILE", "ROW", "SKIPPED",
           "extension_dir", "installed", "is_placed", "place", "placed_settings", "remove",
           "row", "rows"]
