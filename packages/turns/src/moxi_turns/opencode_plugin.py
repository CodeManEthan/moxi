"""turns' OpenCode plugin: the file it ships, the settings file beside it, and where
turns places both so every OpenCode run on the machine is judged.

The plugin (`opencode-plugin/moxi-turns-guards.js` in this package) judges each OpenCode
tool call by the guards-only ping (`guards_ping`), and refuses a call the removal or
no-nested-agents guard covers by the record of the last table when the ping doesn't
answer. It reads the ping's command and the record's path from `SETTINGS_FILE` beside
itself, which `write_settings` writes: the ping's command, the last guard table's path and
the hook-results directory (`{"ping": [argv...], "guards_seen": path, "hook_results": dir}`).
Each refusal the plugin throws is kept there for the Sessions page; a settings file from
before that directory was added keeps no result. The plugin is one default export that
OpenCode 1 and OpenCode 2 both load, as the file's header says.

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
plugin that is missing where OpenCode is installed, and passes only when OpenCode reports
the guard plugin active by its id (moxi.turns.guards); a placed plugin OpenCode reports
failed, or whose activation it can't confirm, never passes.

Writing, removing and reading the pair, and the settings checks the row makes, are
`plugin_place`'s, which turns' Pi extension (`pi_setup`) shares; how OpenCode reports the
plugin active is this module's own.

Host mode. Under turns' OpenCode host the server's environment names the host's hook
server (`HOST_ENV`), and the plugin sends each call to it through the ping (the settings'
command without `--guards-only`) before it runs and after: the host judges the calls of
its own session tree and adds the after-tool rows' text to a call's output, on OpenCode
2 to its result's content. `points`
reads whether the placed plugin can do that for an environment: only this turns' own
copy, whose settings name this environment's ping, reads true.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

#: The plugin's file name, in this package's `opencode-plugin` directory.
PLUGIN_FILE = "moxi-turns-guards.js"
#: The settings file the plugin reads beside itself.
SETTINGS_FILE = "moxi-turns-guards.json"
#: The ping's console script.
PING_SCRIPT = "moxi-turns-ping"
#: The plugin folder under that root: OpenCode's config folder, then its plugins.
PLUGIN_SUBDIR = ("opencode", "plugins")
#: The id the shipped plugin's default export holds, which OpenCode 2 reports an
#: activation failure by.
PLUGIN_ID = "moxi.turns.guards"
#: The variable naming turns' OpenCode host's hook server (its `moxi.ipc` name), which the
#: host sets in its server's environment and the plugin reads.
HOST_ENV = "MOXI_TURNS_OPENCODE_HOST"
#: A JSON object naming a per-launch path and random value the plugin writes from its
#: load function, before OpenCode answers ACP initialize.
CONTACT_ENV = "MOXI_TURNS_OPENCODE_PLUGIN_CONTACT"
#: The doctor row's name.
ROW = "OpenCode plugin"
#: The command that places the plugin again, as the words of a row's fix.
_INSTALL = ["moxi", "install", "turns"]
_CHECK = ["moxi", "doctor", "turns"]
_RETRY_WORDS = "Check that OpenCode itself starts, then try the turns checks again"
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
    ping's command (`ping`, default `ping_argv()`), the guard-table record's path and the
    OpenCode hook-results directory for `env`. Returns its path; raises `OSError` when it
    can't be written."""
    from . import hookresults, plugin_place
    from .guards import seen

    data = {"ping": list(ping) if ping is not None else ping_argv(),
            "guards_seen": str(seen.record_path(env)),
            "hook_results": str(hookresults.harness_dir("opencode", env))}
    return plugin_place.write_settings_file(Path(plugin_dir) / SETTINGS_FILE, data)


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
    from . import hookresults, plugin_place
    from .guards import seen

    plugins_dir = plugin_dir(env)
    source = plugin_source().read_bytes()
    settings = {"ping": list(ping) if ping is not None else ping_argv(),
                "guards_seen": str(seen.record_path(env)),
                "hook_results": str(hookresults.harness_dir("opencode", env))}
    wrote = plugin_place.write_pair(
        plugins_dir, PLUGIN_FILE, source, SETTINGS_FILE, settings,
        write_settings=lambda: write_settings(plugins_dir, ping=settings["ping"], env=env))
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
    from . import plugin_place

    removed = plugin_place.remove_pair(plugins_dir, (PLUGIN_FILE, SETTINGS_FILE))
    return [f"removed the OpenCode guards plugin from {plugins_dir}"] if removed else []


def _opencode_failure(line: str) -> str:
    """The useful reason in OpenCode's one-line failed-plugin report."""
    line = re.sub(r"\x1b\[[0-9;]*m", "", line)
    missing = "Plugin must export a default definition with an id and an effect or setup function."
    if missing in line:
        return missing
    built = re.search(r"BuildMessage: ([^)]+)", line)
    if built:
        return built.group(1)
    thrown = re.search(r"Error: ([^)\]]+)", line)
    if thrown:
        return thrown.group(1).strip()
    said = re.search(r'error="([^"]+)"', line) or re.search(r"error=(.+)$", line)
    if said:
        return said.group(1).strip()
    return "OpenCode reports it failed to load"


def _opencode_run_failure(lines: list[str], returncode: int) -> str:
    """OpenCode's first stated reason for an abnormally ended dry run."""
    for line in lines:
        plain = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
        transport = re.search(r"Transport: (.+?)(?: \(cause:|\)\]\)|$)", plain)
        if transport:
            return f"Transport: {transport.group(1).strip()}"
    for line in lines:
        plain = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
        if plain.startswith("Error:"):
            return plain.removeprefix("Error:").strip()
    return f"OpenCode's dry run exited {returncode}"


def _normalised_opencode_path(value: str | Path) -> str | None:
    """Return OpenCode's path spelling in the OS's resolved, case-folded form."""
    value = str(value).strip("\"'")
    parsed = urlparse(value)
    if parsed.scheme == "file":
        value = url2pathname(unquote(parsed.path))
        if parsed.netloc and parsed.netloc != "localhost":
            value = f"//{parsed.netloc}{value}"
    try:
        return os.path.normcase(str(Path(value).resolve()))
    except (OSError, RuntimeError, ValueError):
        return None


def _opencode_loading_paths(line: str) -> list[str]:
    """Extract normalized paths from a loading report's path-bearing fields."""
    values = re.findall(r'(?:^|\s)(?:id|entrypoint|path|target)=("[^"]+"|\S+)', line)
    paths = [_normalised_opencode_path(value) for value in values]
    return [path for path in paths if path is not None]


def _doctor_run(binary, args, *, env, cwd, timeout_s: float,
                include_stderr: bool = False) -> tuple[int, str]:
    """Read OpenCode's activation report with the doctor's process lifetime."""
    from . import opencode
    from .doctor import _probe_process

    try:
        done = _probe_process([binary, *args], timeout_s=timeout_s, env=env, cwd=cwd)
    except subprocess.TimeoutExpired:
        return opencode.TIMED_OUT, ""
    except (OSError, subprocess.SubprocessError):
        return opencode.COULD_NOT_RUN, ""
    output = f"{done.stderr}\n{done.stdout}" if include_stderr else done.stdout
    return done.returncode, output


def _opencode_activation(binary: str, target: Path,
                         env: Mapping[str, str]) -> tuple[str, str]:
    """OpenCode's activation report and its reason.

    On OpenCode 2 the dry run is `opencode models --standalone --print-logs
    --log-level info`. It waits for plugin activation without contacting a model.
    A loading line alone proves only an attempt. The report is active only when the
    command exits zero, reaches OpenCode's shutdown marker, names this exact target
    in a loading line, and names no failed plugin of any id. Any plugin failure is
    authoritative because one failing plugin can stop later plugins from loading.
    OpenCode 1 instead reports active plugin origins through `debug config`.
    The state distinguishes an active plugin, a negative report, an abnormal run and
    an unavailable report (when Node can still check the module).
    """
    from . import opencode
    from .doctor import _READS

    reads = _READS.get()
    version = opencode.version_text(binary) if reads is None else reads.opencode_version(binary)
    run = opencode.run_opencode if reads is None else _doctor_run
    major = opencode.major_version(version)
    if major != 1:
        code, output = run(
            binary, ["models", "--standalone", "--print-logs", "--log-level", "info"],
            env=env, cwd=str(target.parent), timeout_s=30, include_stderr=True)
        if code == opencode.COULD_NOT_RUN:
            return "unavailable", "OpenCode's dry run couldn't run"
        if code == opencode.TIMED_OUT:
            return "unavailable", "OpenCode's dry run did not answer within 30 s"
        lines = output.splitlines()
        failed = next((line for line in lines if "failed to load plugin" in line), None)
        if failed is not None:
            plain = re.sub(r"\x1b\[[0-9;]*m", "", failed)
            expected = _normalised_opencode_path(target)
            ids = re.findall(r'(?:^|\s)plugin\.id=("[^"]+"|\S+)', plain)
            if expected in _opencode_loading_paths(plain) or any(
                    item.strip('"') == PLUGIN_ID for item in ids):
                return "plugin-failed", _opencode_failure(failed)
            return "other-plugin-failed", _opencode_failure(failed)
        if code != 0 or any("Transport:" in re.sub(r"\x1b\[[0-9;]*m", "", line) for line in lines):
            return "run-failed", _opencode_run_failure(lines, code)
        if not any('message="shutdown started"' in line for line in lines):
            return "run-ended-early", "OpenCode's dry run ended without its shutdown report"
        expected = _normalised_opencode_path(target)
        if expected is None or not any(
                "loading plugin" in line and expected in _opencode_loading_paths(line)
                for line in lines):
            return "not-loaded", "OpenCode's dry run did not report this plugin loading"
        return "active", ""

    code, output = run(binary, ["debug", "config"], env=env,
                                         cwd=str(target.parent), timeout_s=10)
    if code == opencode.COULD_NOT_RUN:
        return "unavailable", "OpenCode's config report couldn't run"
    elif code == opencode.TIMED_OUT:
        return "unavailable", "OpenCode's config report did not answer within 10 s"
    else:
        try:
            config = json.loads(output) if code == 0 else None
        except ValueError:
            config = None
        origins = config.get("plugin_origins") if isinstance(config, dict) else None
        if isinstance(origins, list):
            specs = [origin.get("spec") if isinstance(origin, dict) else origin
                     for origin in origins]
            if target.as_uri() in specs:
                return "active", ""
            return "not-active", "its debug config does not report this plugin active"
        return "unavailable", (f"OpenCode's config report exited {code} without "
                               "plugin origins")


_NODE_LOADABILITY = r"""
import { pathToFileURL } from 'node:url'
const mod = await import(pathToFileURL(process.argv[1]).href)
const plugin = mod.default
console.log(JSON.stringify({
  hasDefault: Object.prototype.hasOwnProperty.call(mod, 'default'),
  id: !!plugin && typeof plugin === 'object' && typeof plugin.id === 'string',
  setup: !!plugin && typeof plugin === 'object' && typeof plugin.setup === 'function',
  effect: !!plugin && typeof plugin === 'object' && typeof plugin.effect === 'function',
}))
"""


def _node_loadability(target: Path, env: Mapping[str, str]) -> tuple[bool | None, str]:
    """Whether Node can import `target` as the module shape OpenCode 2 accepts. It
    imports the module and reads its default export without calling its setup, so
    it confirms only the shape, never that OpenCode activated it."""
    node = shutil.which("node", path=env.get("PATH"))
    if node is None:
        return None, "node is not installed"
    from .doctor import _READS, _probe_process

    argv = [node, "--input-type=module", "-e", _NODE_LOADABILITY, str(target)]
    try:
        if _READS.get() is not None:
            done = _probe_process(argv, timeout_s=10, env=env, cwd=target.parent)
        else:
            done = subprocess.run(argv, capture_output=True, text=True, check=False,
                                  timeout=10, env=env, cwd=target.parent, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"node couldn't inspect it ({exc})"
    if done.returncode != 0:
        lines = [line.strip() for line in done.stderr.splitlines() if line.strip()]
        reason = next((line for line in lines if "SyntaxError:" in line), None)
        return False, reason or (lines[-1] if lines else f"node exited {done.returncode}")
    try:
        result = json.loads(done.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        return None, "node returned no module report"
    if not result.get("hasDefault"):
        return False, "it has no default export"
    if not result.get("id") or not (result.get("setup") or result.get("effect")):
        return False, "its default export does not hold `id` and `setup` or `effect`"
    return True, ""


def _activation_state(target: Path, env: Mapping[str, str]) -> tuple[str, str]:
    """OpenCode's report, or Node's fallback when OpenCode can't be asked.

    The fallback is `unloadable` when Node reports a module OpenCode refuses,
    `unconfirmed` when Node confirms only its shape, and `unknown` when neither can
    answer.
    """
    from . import opencode

    binary = opencode.resolve_binary(env.get("PATH"))
    state, opencode_reason = _opencode_activation(binary, target, env) \
        if binary is not None else ("unavailable", "OpenCode's program can't be found")
    if state != "unavailable":
        return state, opencode_reason
    node_ok, node_reason = _node_loadability(target, env)
    if node_ok is True:
        return "unconfirmed", opencode_reason
    if node_ok is False:
        return "unloadable", node_reason
    return "unknown", (f"{opencode_reason}; the fallback can't confirm it because "
                       f"{node_reason}")


def _ping_here() -> list[str] | None:
    """This environment's ping command; None when it holds no ping."""
    try:
        return ping_argv()
    except FileNotFoundError:
        return None


def points(env: Mapping[str, str] | None = None) -> dict:
    """Where turns acts at an OpenCode call for `env` (`os.environ` when None), read from
    the placed plugin: `{"pre": True, "after": True, "reason": ""}` only when the plugin
    file in `plugin_dir(env)` is byte for byte this turns' own (`plugin_source()`) and its
    settings name this environment's ping; else both false and `reason` says why. A
    missing copy, an older one, or one placed by another environment's turns reads
    false. It runs no OpenCode, so a launcher can read it for a run before any host
    starts."""
    from . import plugin_place

    def off(reason: str) -> dict:
        return {"pre": False, "after": False, "reason": reason}

    try:
        plugins_dir = plugin_dir(env)
    except LookupError as exc:
        return off(f"OpenCode's plugin folder can't be found: {exc}")
    placed = plugin_place.read_bytes(plugins_dir / PLUGIN_FILE)
    if placed is None:
        return off(f"turns' OpenCode plugin is not in {plugins_dir}")
    if placed != plugin_source().read_bytes():
        return off(f"{plugins_dir / PLUGIN_FILE} differs from the plugin this turns ships")
    settings = plugin_place.read_json(plugins_dir / SETTINGS_FILE)
    here = _ping_here()
    if here is None:
        return off("this environment holds no ping")
    if not isinstance(settings, dict) or settings.get("ping") != here:
        return off(f"{plugins_dir / SETTINGS_FILE} doesn't name this environment's ping")
    return {"pre": True, "after": True, "reason": ""}


#: `points` by turns' public name (`turns.opencode_points`).
opencode_points = points


def row(env: Mapping[str, str] | None = None):
    """The plugin row passes only when OpenCode reports the guard plugin ACTIVE by its id (moxi.turns.guards).

    OpenCode 2 is asked by the short dry run `_opencode_activation` runs. The
    row passes only when that run exits zero, reaches OpenCode's shutdown report,
    names this exact path in a loading line, names no failed plugin of any id,
    and the placed file byte-for-byte equals turns' shipped plugin. A loading
    line alone is never active. A failed or abnormal run fails here, naming
    OpenCode's own reason where it gives one and the fix. The Node module parse
    (`_node_loadability`) stays only as a
    fallback when OpenCode can't be asked: it imports the module without
    calling its setup, so it can fail a module OpenCode refuses (no default
    export, or invalid JavaScript), but when it confirms only the shape the
    row warns that activation is unconfirmed and never passes; when neither
    OpenCode nor Node can answer, the row fails. With OpenCode not installed
    here (`installed`) the row reads `off`, saying so, whether or not the
    plugin is left in the folder from before: nothing loads it until OpenCode
    is installed, and then the row checks it. A missing plugin fails.
    Settings that don't read, name no ping or name one that isn't there fail:
    the plugin then judges every call by the record alone. A plugin other
    than this package's that OpenCode reports active, or settings naming
    another environment's ping or record, warn."""
    from moxi.doctor import Row

    from . import plugin_place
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
        return Row(MODULE, ROW, "fail", f"OpenCode's plugin folder can't be found: {exc}",
                   problem="OpenCode's plugin folder cannot be found")
    target = plugins_dir / PLUGIN_FILE
    placed = plugin_place.read_bytes(target)
    if placed is None:
        return Row(MODULE, ROW, "fail", f"turns' guards plugin is missing from "
                   f"{plugins_dir}: OpenCode runs every call unguarded",
                   problem="Turns' OpenCode guards plugin is missing or cannot be read, "
                   "so every call runs unguarded",
                   fix_words="Install turns again so it places the guards plugin",
                   fix_command=_INSTALL)
    effective = dict(os.environ if env is None else env)
    state, reason = _activation_state(target, effective)
    if state in _ACTIVATION_PROBLEMS:
        words, command = "Install turns again so it replaces the guards plugin", _INSTALL
        if state in {"run-failed", "run-ended-early"}:
            words, command = _RETRY_WORDS, _CHECK
        elif state == "other-plugin-failed":
            words = ("Find the plugin that fails with opencode models --standalone "
                     "--print-logs --log-level info, then fix or remove it")
            command = None
        return Row(MODULE, ROW, "fail", f"{target} can't be loaded by OpenCode: "
                   f"{reason}, so OpenCode runs every call unguarded",
                   problem=_ACTIVATION_PROBLEMS[state],
                   fix_words=words, fix_command=command)
    if state == "unloadable":
        return Row(MODULE, ROW, "fail", f"{target} can't be confirmed loadable: "
                   f"{reason}, so OpenCode runs every call unguarded",
                   problem="Turns could not load its OpenCode plugin, so calls may run unguarded",
                   fix_words="Install turns again so it replaces the guards plugin",
                   fix_command=_INSTALL)
    if state == "unknown":
        return Row(MODULE, ROW, "fail", f"{target} can't be confirmed loadable: "
                   f"{reason}, so OpenCode runs every call unguarded",
                   problem="Turns could not tell whether its OpenCode plugin loads, "
                   "so calls may run unguarded",
                   fix_words=_RETRY_WORDS,
                   fix_command=_CHECK)
    if placed != plugin_source().read_bytes():
        return Row(MODULE, ROW, "fail", f"{target} differs from the plugin this turns "
                   "ships, so its moxi.turns.guards identity is not confirmed",
                   problem="The placed OpenCode plugin is not the one this turns ships",
                   fix_words="Install turns again so it replaces the guards plugin",
                   fix_command=_INSTALL)
    settings_path = plugins_dir / SETTINGS_FILE
    failed, settings_warns = plugin_place.settings_checks(
        settings_path, plugin_place.read_json(settings_path), key="ping", noun="ping",
        unguarded="the plugin judges every call by the record alone", here=_ping_here,
        record=str(seen.record_path(env)))
    if failed is not None:
        if "isn't there" in failed:
            return Row(MODULE, ROW, "fail", failed,
                       problem="The program turns' OpenCode plugin checks calls with "
                       "is not there, so guards cannot judge them",
                       fix_words="Install turns again so its OpenCode plugin starts the right program",
                       fix_command=_INSTALL)
        return Row(MODULE, ROW, "fail", failed,
                   problem="Turns' OpenCode plugin has no program to check calls with, "
                   "so the guards cannot judge them",
                   fix_words="Install turns again so its OpenCode plugin starts the right program",
                   fix_command=_INSTALL)
    warns = []
    if state == "unconfirmed":
        warns.append(f"OpenCode doesn't report {PLUGIN_ID} active here ({reason}); "
                     "Node confirms only that it imports as a plugin, so its "
                     "activation is unconfirmed")
    warns += settings_warns
    if warns:
        if not settings_warns:
            return Row(MODULE, ROW, "warn", "; ".join(warns),
                       problem="OpenCode has not confirmed that turns' guards plugin is active",
                       fix_words=_RETRY_WORDS,
                       fix_command=_CHECK)
        return Row(MODULE, ROW, "warn", "; ".join(warns),
                   problem=_warn_problem(unconfirmed=state == "unconfirmed",
                                        settings_warns=settings_warns),
                   fix_words="Install turns again so it rewrites the plugin and its "
                   "settings",
                   fix_command=_INSTALL)
    return Row(MODULE, ROW, "ok", f"in {plugins_dir}; every OpenCode run loads it but one "
               "started with --pure")


_ACTIVATION_PROBLEMS = {
    "not-active": "OpenCode does not report turns' guards plugin as active, so calls run unguarded",
    "not-loaded": "OpenCode did not report turns' guards plugin loading, so every call runs unguarded",
    "other-plugin-failed": (
        "An OpenCode plugin did not load, which can keep turns' guards plugin from working"),
    "plugin-failed": "OpenCode cannot load turns' guards plugin, so every call runs unguarded",
    "run-ended-early": (
        "Turns' test run of OpenCode ended early, so turns cannot tell whether its guards work there"),
    "run-failed": (
        "Turns' test run of OpenCode failed, so turns cannot tell whether its guards work there"),
}


def _warn_problem(*, unconfirmed: bool, settings_warns: list[str]) -> str:
    """The sentence for a plugin that is placed but not confirmed for this environment."""
    other_ping = any(item.startswith("its settings name another environment")
                     for item in settings_warns)
    other_record = any(item.startswith("its settings name another record")
                       for item in settings_warns)
    if unconfirmed:
        return ("OpenCode has not confirmed turns' plugin, and its settings do not "
                "match this install of turns")
    if other_ping and other_record:
        return "The settings of turns' OpenCode plugin do not match this install of turns"
    if other_ping:
        return ("Turns' OpenCode plugin checks calls with a different command than "
                "this install of turns would")
    return ("Turns' OpenCode plugin does not name the file where turns notes "
            "which guards are on")


__all__ = ["CONTACT_ENV", "HOST_ENV", "NOT_INSTALLED", "PING_SCRIPT", "PLUGIN_FILE", "PLUGIN_ID", "PLUGIN_SUBDIR", "ROW",
           "SETTINGS_FILE", "SKIPPED", "installed", "is_placed", "place", "ping_argv", "plugin_dir",
           "opencode_points", "plugin_source", "points", "remove", "row", "write_settings"]
