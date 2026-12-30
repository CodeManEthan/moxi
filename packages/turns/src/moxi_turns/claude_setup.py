"""turns' Claude plugin on disk: `SETUP` and `TEARDOWN`, the plugin folders and endpoint
for one launch, and its doctor rows.

The plugin ships inside the package as a folder marketplace, `moxi_turns/claude/`
(`claude_root()`), holding `.claude-plugin/marketplace.json` and three plugins: the runner
(`moxi-turns`), the gate (`moxi-turns-gate`) and `/previous` (`moxi-turns-previous`).
Nothing writes into it.

`/previous` opens a pane, which Claude Code has from 2.1.351 (`PANES_CLAUDE`), and Claude
Code refuses a whole hooks module that names an event it does not know. So its plugin is
one of its own, and turns installs and loads it only on a Claude Code that has panes
(`has_panes`, the one place the rule is kept): a version that can't be read counts as
older. The runner and the gate are installed and loaded the same on every version.

The runner finds the endpoint command it spawns in this order: `MOXI_TURNS_ENDPOINT` in
its session's environment, else `endpoint.json` beside it. A variable that is set but not
an absolute path is no endpoint; the runner does not fall back to the file then. It finds
the record of the last guard table (`moxi_turns.guards.seen`) the same way:
`MOXI_TURNS_GUARDS_SEEN`, else `guards_seen` in `endpoint.json`.

`SETUP` is one step, Claude's, in three parts:

1. Place a copy of the package's folder at `DATA/turns/claude/` (`placed_root()`),
   through the core's placer as owner `turns`, so the core's ledger knows it and the
   settle step leaves it. It is a copy, never a link, so a write into it never reaches
   the package. The paths that change after placing (`endpoint.json`, and what Claude
   Code lays beside a plugin it loads from a folder: `tsconfig.json` and
   `.claude-plugin/types/`) are the placement's volatile paths.
2. Write `endpoint.json` beside the placed runner: the absolute endpoint command, which
   is `claude.endpoint` when the key is set and otherwise this environment's
   `moxi-turns-endpoint` (`moxi.paths.script`, never a PATH lookup), the record of the
   last guard table's path (`guards_seen`), and the turns version that placed the copy.
   Every run rewrites it, so a changed key or a moved
   environment takes effect at the next `moxi install turns`.
3. `claude plugin marketplace add <placed folder>`, then install the runner and the gate
   at user scope, and `/previous`'s plugin too where `claude --version` names a Claude
   Code with panes, skipping each one already done. Claude Code runs a user-scope plugin from its
   own cache, one folder per version, so a plugin installed at another version than the
   placed copy's manifest names is updated (`claude plugin update`), and its new cache
   folder is read from the placed copy. A marketplace of the same name added from a
   package's own folder (a path ending in `moxi_turns/claude`, as an older turns added
   it) is removed and added again from the placed folder, and both plugins are installed
   again. One added from any other folder is refused.

When `claude` is not on PATH the step is skipped as a whole, with one line, and `SETUP`
succeeds: run `moxi install turns` again once Claude Code is installed.

Only a user-scope install reads `endpoint.json`: it has no launch to name its endpoint.
A launch that loads the plugins for itself gets them from
`moxi_turns.launch_additions("claude", ...)`, which names the runner's and the gate's
folders for `--plugin-dir` (`claude_plugin_dirs()`), and `/previous`'s third when the
`claude` the launch's PATH finds has panes, the endpoint command in `MOXI_TURNS_ENDPOINT`
(`launch_endpoint()`) and the record's path in `MOXI_TURNS_GUARDS_SEEN`. Its folders are
the placed copy's when that copy belongs to this environment and is current. The owning
environment's launch places a behind copy again before using it, without waiting for the
core lock. Another environment warns once and uses its package folders without changing
the copy. The package's folders also serve when there is no placed copy or a refresh
fails, so a read-only install with no setup run still launches. SETUP and an owner's
refresh write `endpoint.json` through a temp file of their own beside the placed folder
each time, so two writes at once don't fail each other.

`TEARDOWN` removes the marketplace from Claude Code when it was added from the placed
folder, then removes turns' placements.

`reach()` says, from the doctor's own readings and without writing anything, whether a
Claude Code session started by hand runs with turns on this machine: `start`, `setup`
(`moxi install turns` would fix it), `absent` (no `claude` and nothing placed), or None
when it can't tell or the install would not fix it.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

log = logging.getLogger("moxi.turns.claude")

#: The module these placements and rows belong to.
MODULE = "turns"
#: The marketplace and plugin names (`claude plugin install moxi-turns@moxi-turns`).
MARKETPLACE = "moxi-turns"
RUNNER = "moxi-turns"
GATE = "moxi-turns-gate"
PREVIOUS = "moxi-turns-previous"
#: The first Claude Code with panes: turns installs and loads `PREVIOUS` only on it or a
#: newer one (`has_panes`).
PANES_CLAUDE = (2, 1, 351)
#: The bound on the `claude --version` that `claude_has_panes` runs.
PANES_WAIT_S = 10.0
#: The file a user-scope install's runner reads through `${CLAUDE_PLUGIN_ROOT}`.
ENDPOINT_FILE = "endpoint.json"
#: The variable a launch names the endpoint command in; the runner reads it first.
ENDPOINT_ENV = "MOXI_TURNS_ENDPOINT"
#: The endpoint's console script.
ENDPOINT_SCRIPT = "moxi-turns-endpoint"
#: The Claude Code versions the live probes of the plugins passed on.
PASSED_VERSIONS = ("2.1.296",)
#: The bound on each `claude` command SETUP and the rows run.
CLAUDE_TIMEOUT_S = 60.0
#: The bound on `reach()`'s one `claude` command.
REACH_TIMEOUT_S = 10.0
#: The placed copy's folder name under turns' data dir, and its placement's name.
PLACED_NAME = "claude"
#: What Claude Code lays beside a plugin it loads from a folder, relative to the plugin.
LOADER_FILES = ("tsconfig.json", ".claude-plugin/types")
#: The line SETUP says when it skips its Claude step.
SKIPPED = ("Claude Code not found; skipped its plugin. Run moxi install turns again "
           "after installing it.")
#: The two last parts of a package's own marketplace folder, which SETUP moves from.
PACKAGE_DIR = ("moxi_turns", "claude")
#: The doctor row that compares the placed copy with the package.
PLACED_ROW = "claude placed copy"
#: The doctor row that reads the placed `endpoint.json`.
ENDPOINT_ROW = "claude endpoint.json"
#: The doctor row, on Windows alone, that says why the endpoint can't listen there.
SOCKET_ROW = "claude session socket"
#: How each doctor row that speaks of Claude's plugin, its endpoint or its runner says
#: Claude Code isn't here (`installed`).
NOT_INSTALLED = "Claude Code is not installed here"


class SetupError(Exception):
    """A setup step that could not be done, with why."""


def claude_root() -> Path:
    """The folder marketplace inside the package: the source of the placed copy, and the
    folders a launch uses when there is no current copy. A test points this at a copy of
    its own, so no test reads or writes the package's folder."""
    return Path(__file__).resolve().parent / "claude"


def placed_root() -> Path:
    """Where SETUP places its copy of the marketplace: `claude/` in turns' data dir. The
    path, whether or not anything is placed there."""
    from moxi.paths import Layout

    return Layout(MODULE).data_dir() / PLACED_NAME


def plugin_dir(name: str, root: Path | None = None) -> Path:
    """A plugin's folder, as the marketplace names it (`source`), else `<root>/<name>`."""
    root = claude_root() if root is None else root
    try:
        market = json.loads((root / ".claude-plugin" / "marketplace.json")
                            .read_text(encoding="utf-8"))
        for entry in market.get("plugins") or ():
            if isinstance(entry, dict) and entry.get("name") == name:
                source = entry.get("source")
                if isinstance(source, str) and source:
                    return (root / source).resolve()
    except (OSError, ValueError, AttributeError):
        pass
    return root / name


def volatile_paths(root: Path | None = None) -> tuple[str, ...]:
    """The paths in a copy of `root` (default the package's folder) that change after it
    is placed: `endpoint.json` beside the runner, and each plugin's `LOADER_FILES`. A
    plugin whose folder lies outside the marketplace has none."""
    root = claude_root() if root is None else root
    base = root.resolve()
    out: list[str] = []
    for plugin in (RUNNER, GATE, PREVIOUS):
        try:
            rel = plugin_dir(plugin, root).resolve().relative_to(base)
        except ValueError:
            continue
        if plugin == RUNNER:
            out.append((rel / ENDPOINT_FILE).as_posix())
        out.extend((rel / path).as_posix() for path in LOADER_FILES)
    return tuple(out)


def endpoint_command(env: dict[str, str] | None = None) -> Path:
    """The endpoint command this environment and turns' config give now. Raises
    `SetupError` when there is none."""
    from moxi import paths
    from moxi.config import ConfigError

    from . import config

    try:
        configured = config.reader(env).start()["claude.endpoint"]
    except ConfigError as exc:
        raise SetupError(f"turns' config cannot be read: {exc}") from None
    if configured:
        path = Path(configured)
        if not path.is_absolute():
            raise SetupError(f"claude.endpoint {configured!r} is not an absolute path")
        return path
    try:
        return paths.script(ENDPOINT_SCRIPT)
    except FileNotFoundError as exc:
        raise SetupError(str(exc)) from None


def write_endpoint_file(root: Path | None = None, env: dict[str, str] | None = None) -> Path:
    """Write `endpoint.json` beside the runner in `root` (default the placed copy).
    Returns its path.

    It writes a temp file of its own beside `root`, outside the copy, then moves it into
    place, so two writes at once each land whole, neither fails the other, and no temp
    file is ever read as part of the copy."""
    from moxi import files

    root = placed_root() if root is None else root
    command = endpoint_command(env)
    target = plugin_dir(RUNNER, root) / ENDPOINT_FILE
    if not target.parent.is_dir():
        raise SetupError(f"the runner plugin's folder {target.parent} does not exist")
    from .endpoint import package_version
    from .guards import seen as guards_seen

    data = json.dumps({"command": str(command), "environment": sys.prefix,
                       "guards_seen": str(guards_seen.record_path(env)),
                       "version": package_version()}, indent=1) + "\n"
    try:
        fd, tmp = tempfile.mkstemp(dir=root.resolve().parent,
                                   prefix=f".{root.name}.{ENDPOINT_FILE}.")
    except OSError as exc:
        raise SetupError(f"cannot write {target}: {exc}") from None
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
        os.chmod(tmp, 0o644)
        files.replace(tmp, target)
    except OSError as exc:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise SetupError(f"cannot write {target}: {exc}") from None
    return target


def read_endpoint_file(root: Path | None = None) -> dict | None:
    """`endpoint.json` beside the runner in `root` (default the placed copy), or None."""
    root = placed_root() if root is None else root
    try:
        return _load_endpoint_file(root)
    except (OSError, ValueError):
        return None


def _load_endpoint_file(root: Path) -> dict:
    data = json.loads((plugin_dir(RUNNER, root) / ENDPOINT_FILE).read_text("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("the endpoint file must hold a JSON object")
    return data


# -- the placed copy ---------------------------------------------------------------------


def _same_path(one: str | os.PathLike, other: str | os.PathLike) -> bool:
    """Whether two paths name the same place, including through links."""
    first = os.path.normcase(os.path.abspath(os.fspath(one)))
    second = os.path.normcase(os.path.abspath(os.fspath(other)))
    return first == second or os.path.realpath(first) == os.path.realpath(second)


def _copy_owner(root: Path) -> tuple[Path | None, str | None]:
    """The source and placing prefix recorded for the copied marketplace.

    A copy's placer mark always records its source. `endpoint.json` adds the prefix
    under `environment` when setup completes its next step. Either record may be
    unreadable after an interrupted or external change, so each half can be None.
    """
    from moxi import place

    try:
        mark = json.loads((root / place.MARK).read_text("utf-8"))
    except (OSError, ValueError):
        mark = {}
    source = mark.get("source") if isinstance(mark, dict) else None
    if not isinstance(source, str) or not os.path.isabs(source):
        source = None
    prefix = (read_endpoint_file(root) or {}).get("environment")
    if not isinstance(prefix, str) or not os.path.isabs(prefix):
        prefix = None
    return Path(source) if source is not None else None, prefix


def _owned_here(source: Path | None, prefix: str | None) -> bool:
    """Whether this process's prefix is the one that placed the copy."""
    if prefix is not None:
        return _same_path(prefix, sys.prefix)
    return source is not None and _same_path(source, claude_root())


def placed_copy() -> tuple[str, str]:
    """The placed copy, read against its owner: `("none", why)` when none is placed,
    `("foreign", why)` when another environment owns it, `("current", detail)` when the
    owner's placement and endpoint are current, else `("behind", why)`. Takes no lock
    and writes nothing."""
    from moxi import place

    from .endpoint import package_version

    root = placed_root()
    key = Path(place.target_key(root))
    found = next((p for p in place.status(MODULE) if p.path == key), None)
    if found is None:
        return "none", "no placed copy; launches use the package's folders"
    source, prefix = _copy_owner(root)
    if not _owned_here(source, prefix):
        owner = prefix or (str(source) if source is not None else "an unknown install")
        condition = "current" if found.state == "ok" else found.state
        return "foreign", (f"the placed copy at {root} belongs to {owner} and is "
                           f"{condition}; this install's launches use its package "
                           f"folders without changing the copy")
    if found.state != "ok":
        return "behind", (f"the placed copy at {root} is {found.state}; its owner's "
                          f"launch places it again")
    written = read_endpoint_file(root) or {}
    have, want = written.get("version"), package_version()
    if have != want:
        held = "no version" if have is None else f"version {have}"
        return "behind", (f"the placed copy at {root} holds {held}, the package is {want}; "
                          f"its owner's launch places it again")
    return "current", f"version {want} at {root}, the package's; launches use it"


def launch_root() -> Path:
    """The marketplace a launch and the plugin rows read: the placed copy when it is
    this environment's and current, placing its behind copy again without waiting;
    otherwise the package's own folder. Never raises for a copy it cannot read or
    refresh."""
    try:
        state, why = placed_copy()
        if state == "current":
            return placed_root()
    except Exception as exc:  # noqa: BLE001 - the package's folder always serves
        log.debug("the placed copy could not be read: %s", exc)
        return claude_root()
    if state == "none":
        return claude_root()

    root = placed_root()
    if state == "foreign":
        log.warning("turns: %s", why)
        return claude_root()
    try:
        refresh_copy()
        state, why = placed_copy()
    except (SetupError, OSError) as exc:
        why = str(exc)
    except Exception as exc:  # noqa: BLE001 - the package's folder always serves
        why = str(exc)
    else:
        if state == "current":
            return root
    log.warning(
        "turns: the placed Claude plugin at %s is behind and could not be placed again "
        "(%s); this launch loads the package's folder, which a reinstall rewrites",
        root,
        why,
    )
    return claude_root()


def place_copy(*, lock_timeout_s: float | None = None) -> tuple[Path, list[str]]:
    """SETUP's first part: place a copy of the package's folder at `placed_root()`, or
    keep the one there. Only the environment that owns an existing copy may replace it.
    Returns the folder and the lines the placer said; raises `SetupError` when nothing
    current is placed. `lock_timeout_s=0` tries the core lock once.

    It plans this one item and applies only its step: the plan takes its items as the
    owner's whole set, so applying every step would remove turns' other placements. A
    path in the way (a folder the placer did not mark, or a copy changed outside its
    volatile paths) is moved to the core's displaced folder, never deleted, whatever it
    holds: the copy is turns' own, so setup replaces it without the placer's compare."""
    from moxi import files, paths, place

    root = placed_root()
    item = place.Item(claude_root(), "claude", PLACED_NAME, dest=root,
                      volatile=volatile_paths())
    lines: list[str] = []
    with files.lock(paths.core_lock(), nested=True, timeout_s=lock_timeout_s):
        state, detail = placed_copy()
        if state == "foreign":
            raise SetupError(detail)
        step = next(s for s in place.plan(MODULE, [item], form="copy") if s.item == item)
        if step.action == "refuse" and step.cause not in ("occupant", "tracked"):
            raise SetupError(step.reason)
        done = place.apply([step], replace=True, accept_diff=True, say=lines.append)
    key = Path(place.target_key(root))
    if not any(p.path == key and p.state == "ok" for p in done):
        why = "; ".join(lines) or step.reason
        raise SetupError(f"the copy at {root} was not placed: {why}")
    if step.action != "keep":
        lines.append(f"placed the Claude plugin at {root}")
    return root, lines


def refresh_copy() -> Path:
    """Place a behind copy again and write this environment's `endpoint.json` into it.
    Unlike `setup()`, this does not change Claude Code's user-scope installation or wait
    for the core lock."""
    root, _ = place_copy(lock_timeout_s=0)
    write_endpoint_file(root)
    return root


# -- launches ----------------------------------------------------------------------------


def claude_plugin_dirs(claude: str | None = None) -> tuple[Path, ...]:
    """The runner's and the gate's folders, for a per-launch `--plugin-dir` each, and
    `/previous`'s third when `claude`, the program the launch runs, is a Claude Code with
    panes (`claude_has_panes`): the placed copy's when it is current or can be
    refreshed, else the package's (`launch_root()`). With no `claude`, or one older or
    whose version can't be read, it is the two. Internal: a launch reaches it through
    `launch_additions`. It writes only when refreshing a behind copy.

    Raises `moxi_turns.TurnsError` when the runner's folder is missing.
    """
    from .client import TurnsError

    root = launch_root()
    runner = plugin_dir(RUNNER, root)
    if not runner.is_dir():
        raise TurnsError(f"the Claude plugin cannot be loaded: the runner plugin's folder "
                         f"{runner} does not exist")
    dirs = (runner, plugin_dir(GATE, root))
    if claude is None or not claude_has_panes(claude):
        return dirs
    previous = plugin_dir(PREVIOUS, root)
    if not previous.is_dir():
        log.warning("the /previous plugin's folder %s does not exist; the launch loads "
                    "turns without it", previous)
        return dirs
    return (*dirs, previous)


def has_panes(version_text: str | None) -> bool:
    """The version rule: whether the Claude Code whose `claude --version` printed
    `version_text` has panes, so turns installs and loads `/previous`'s plugin for it. A
    version that can't be read counts as older."""
    from .claude_host import claude_version

    version = claude_version(version_text or "")
    return version is not None and version >= PANES_CLAUDE


def claude_has_panes(claude: str) -> bool:
    """`has_panes` of what `claude --version` prints, bounded by `PANES_WAIT_S`; False
    when it can't be run, fails or runs out of time.

    It runs through `moxi.proc.run` with `end_leftovers`, so the bound holds whatever
    the program started: a child that keeps the output open past the bound (the node
    behind an npm `.cmd` shim on Windows) is ended with it, and the wait is not left on
    its pipes."""
    from moxi.proc import run

    try:
        done = run([claude, "--version"], timeout_s=PANES_WAIT_S, end_leftovers=True)
    except (OSError, subprocess.SubprocessError) as exc:
        log.info("`%s --version` could not be read: %s", claude, exc)
        return False
    if done.returncode != 0 or not done.stdout:
        return False
    return has_panes(done.stdout.decode("utf-8", "replace"))


def launch_endpoint() -> str:
    """The endpoint command one launch names in `MOXI_TURNS_ENDPOINT`: the command
    `endpoint_command()` gives with turns' config read from this process's own
    environment, as SETUP reads it. Internal: a launch reaches it through
    `launch_additions`. It writes nothing.

    Raises `moxi_turns.TurnsError` when the config cannot be read, `claude.endpoint` is
    not absolute, or this environment has no endpoint script.
    """
    from .client import TurnsError

    try:
        return str(endpoint_command())
    except SetupError as exc:
        raise TurnsError(f"the Claude plugin has no endpoint command: {exc}") from None


# -- SETUP and TEARDOWN ------------------------------------------------------------------


def _claude() -> str | None:
    return shutil.which("claude")


def installed() -> bool:
    """Whether Claude Code is installed here: `claude` on PATH. SETUP skips its Claude
    step without it, and the doctor's Claude rows and guard rows say so."""
    return _claude() is not None


def _run(argv: list[str]) -> subprocess.CompletedProcess:
    from .doctor import _READS, _probe_process

    if _READS.get() is not None:
        return _probe_process(argv, timeout_s=CLAUDE_TIMEOUT_S, env=dict(os.environ))
    return subprocess.run(argv, capture_output=True, text=True, check=False,
                          timeout=CLAUDE_TIMEOUT_S, stdin=subprocess.DEVNULL,
                          env=dict(os.environ))


def _json_list(claude: str, *args: str) -> list:
    done = _run([claude, "plugin", *args, "--json"])
    if done.returncode != 0:
        raise SetupError(f"`claude plugin {' '.join(args)} --json` failed "
                         f"(exit {done.returncode}): {done.stderr.strip()}")
    try:
        data = json.loads(done.stdout)
    except ValueError:
        raise SetupError(f"`claude plugin {' '.join(args)} --json` printed no JSON") \
            from None
    return data if isinstance(data, list) else []


def _must(claude: str, *args: str) -> None:
    done = _run([claude, "plugin", *args])
    if done.returncode != 0:
        raise SetupError(f"`claude plugin {' '.join(args)}` failed "
                         f"(exit {done.returncode}): {done.stderr.strip()}")


def _marketplace_dir(claude: str) -> str | None:
    """The folder Claude Code's `moxi-turns` marketplace was added from, "" for one it
    names no folder for, or None when there is none."""
    markets = {m.get("name"): m for m in _json_list(claude, "marketplace", "list")
               if isinstance(m, dict)}
    have = markets.get(MARKETPLACE)
    if have is None:
        return None
    return have.get("path") or have.get("installLocation") or ""


def _same_dir(a: str, b: Path) -> bool:
    try:
        return Path(a).resolve() == b.resolve()
    except (OSError, RuntimeError):
        return False


def install_plugins(root: Path | None = None) -> list[str]:
    """SETUP's last part: add the marketplace from `root` (default the placed copy) and
    install the runner and the gate at user scope, and `/previous`'s plugin where this
    Claude Code has panes (`claude_has_panes`); on an older one, or one whose version
    can't be read, that plugin is skipped with a line. Returns one line per action;
    raises `SetupError` for a step that failed. Without `claude` on PATH it does nothing
    and returns the one line that says so."""
    root = placed_root() if root is None else root
    claude = _claude()
    if claude is None:
        return [SKIPPED]
    lines = []
    marketplace_dir = str(root.resolve())
    where = _marketplace_dir(claude)
    moved = False
    if where is None:
        _must(claude, "marketplace", "add", marketplace_dir)
        lines.append(f"added the marketplace {MARKETPLACE} from {marketplace_dir}")
    elif where and not _same_dir(where, root):
        if Path(where).parts[-2:] != PACKAGE_DIR:
            raise SetupError(
                f"a marketplace named {MARKETPLACE} is already added from {where}, not "
                f"{marketplace_dir}; remove it with `claude plugin marketplace remove "
                f"{MARKETPLACE}` and run `moxi install turns` again")
        _must(claude, "marketplace", "remove", MARKETPLACE)
        _must(claude, "marketplace", "add", marketplace_dir)
        moved = True
        lines.append(f"moved the marketplace {MARKETPLACE} from {where} to {marketplace_dir}")
    else:
        lines.append(f"the marketplace {MARKETPLACE} is already added")
    installed = {} if moved else {
        p.get("id"): p.get("version") for p in _json_list(claude, "list")
        if isinstance(p, dict) and p.get("scope") == "user"}
    plugins = [RUNNER, GATE]
    if claude_has_panes(claude):
        plugins.append(PREVIOUS)
    else:
        lines.append(f"skipped {PREVIOUS}@{MARKETPLACE}: this Claude Code has no panes "
                     f"(they need {_dotted(PANES_CLAUDE)}), so /previous is left out")
    for plugin in plugins:
        ident = f"{plugin}@{MARKETPLACE}"
        if ident not in installed:
            _must(claude, "install", ident)
            lines.append(f"installed {ident}")
            continue
        have, want = installed[ident], _manifest_version(plugin_dir(plugin, root))
        if isinstance(have, str) and want is not None and have != want:
            _must(claude, "update", ident, "--scope", "user")
            lines.append(f"updated {ident} from {have} to {want}")
            continue
        lines.append(f"{ident} is already installed")
    return lines


def _dotted(version: tuple[int, ...]) -> str:
    return ".".join(str(part) for part in version)


def _manifest_version(plugin_dir: Path) -> str | None:
    """The version a plugin folder's manifest names, or None when it names none."""
    try:
        version = json.loads((plugin_dir / ".claude-plugin" / "plugin.json")
                             .read_text("utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return version if isinstance(version, str) else None


def setup() -> int:
    """turns' `SETUP`: its Claude step, which places the copy, writes `endpoint.json`
    there and installs the plugins (`install_plugins`). Skipped as a whole, returning 0, when `claude` is
    not on PATH (`installed`). Safe to repeat. Prints what it did; returns 0, or 1 when a
    part that ran failed."""
    if not installed():
        print(f"turns: {SKIPPED}")
        return 0
    try:
        root, lines = place_copy()
    except (SetupError, OSError) as exc:
        print(f"turns: cannot place the Claude plugin: {exc}", file=sys.stderr)
        return 1
    for line in lines:
        print(f"turns: {line}")
    try:
        path = write_endpoint_file(root)
        print(f"turns: wrote {path}")
    except SetupError as exc:
        print(f"turns: cannot write endpoint.json: {exc}", file=sys.stderr)
        return 1
    try:
        for line in install_plugins(root):
            print(f"turns: {line}")
    except (SetupError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"turns: the Claude plugin is not installed at user scope: {exc}. "
              "A launcher can still load it per launch with --plugin-dir.",
              file=sys.stderr)
        return 1
    return 0


def teardown() -> int:
    """turns' `TEARDOWN`: remove the `moxi-turns` marketplace from Claude Code when it
    was added from the placed copy, then remove turns' placements. A marketplace added
    from any other folder is left. Returns 0, or 1 when Claude Code could not be read or
    the removal failed, which stops the uninstall."""
    from moxi import place

    root = placed_root()
    claude = _claude()
    if claude is not None:
        try:
            where = _marketplace_dir(claude)
            if where and _same_dir(where, root):
                _must(claude, "marketplace", "remove", MARKETPLACE)
                print(f"turns: removed the marketplace {MARKETPLACE} from Claude Code")
        except (SetupError, OSError, subprocess.TimeoutExpired) as exc:
            print(f"turns: cannot remove the marketplace {MARKETPLACE} from Claude Code: "
                  f"{exc}. Fix that and uninstall again, or uninstall without it: moxi "
                  "uninstall turns --skip-teardown", file=sys.stderr)
            return 1
    gone = place.remove(MODULE, say=lambda line: print(f"turns: {line}"))
    for placed in gone:
        print(f"turns: removed {placed.path}")
    if claude is None and gone:
        print(f"turns: Claude Code not found; if it still lists the {MARKETPLACE} "
              f"marketplace, remove it with `claude plugin marketplace remove "
              f"{MARKETPLACE}`")
    return 0


# -- doctor rows -------------------------------------------------------------------------


def rows(*, read_entry=None, read_version=None) -> list:
    """`check()`'s Claude rows: each plugin's presence and version in the folders a launch
    would use, the placed copy against the package, whether the placed `endpoint.json`
    names the command the config and the environment give now, the leg of the runner
    Claude Code runs at user scope (its cached copy) against the endpoint's, and the
    Claude Code version against the ones the probes passed. On Windows a row follows
    (`_windows_rows`): why the endpoint can't listen, when it can't.

    A missing or stale `endpoint.json` fails when the runner is installed at user scope,
    since every such session then runs without turns and nothing but SETUP rewrites the
    file; otherwise it warns, since only a user-scope install reads it. With no setup run
    no row fails: the plugin rows read the package. With Claude Code not installed
    (`installed`) the plugin, placed copy and `endpoint.json` rows read `off` in one
    wording (`_not_installed_rows`), a copy left from before included."""
    from moxi.doctor import Row

    from .doctor import _Late, _late_row

    if not installed():
        return [*_not_installed_rows(Row, MODULE), _version_row(Row, MODULE)]
    late_entry = False
    out = []
    try:
        state, detail = placed_copy()
    except Exception as exc:  # noqa: BLE001 - a doctor reports, it does not raise
        state, detail = "unreadable", f"the placed copy could not be read: {exc}"
    root = placed_root() if state == "current" else claude_root()
    where = "the placed copy" if state == "current" else "the package"
    for plugin in (RUNNER, GATE, PREVIOUS):
        plugin_root_dir = plugin_dir(plugin, root)
        try:
            manifest = json.loads((plugin_root_dir / ".claude-plugin" / "plugin.json")
                                  .read_text("utf-8"))
            only = (f"; loaded only on Claude Code {_dotted(PANES_CLAUDE)} or newer"
                    if plugin == PREVIOUS else "")
            out.append(Row(MODULE, f"claude plugin {plugin}", "ok",
                           f"version {manifest.get('version', '?')} at {plugin_root_dir}"
                           + only))
        except (OSError, ValueError) as exc:
            if state == "current":
                out.append(Row(MODULE, f"claude plugin {plugin}", "fail",
                               f"missing from {where} at {plugin_root_dir}: {exc}",
                               problem="A Claude Code plugin turns needs is missing",
                               fix_words="Reinstall turns",
                               fix_command=["moxi", "install", "turns"]))
            else:
                out.append(Row(MODULE, f"claude plugin {plugin}", "fail",
                               f"missing from {where} at {plugin_root_dir}: {exc}",
                               problem="A Claude Code plugin turns needs is missing",
                               fix_words="Reinstall turns"))
    if state in ("behind", "unreadable"):
        problem = ("Moxi could not read the placed copy of turns' plugins"
                   if state == "unreadable" else
                   "The placed copy of turns' plugins does not match this version of turns")
        out.append(Row(MODULE, PLACED_ROW, "warn", detail,
                       problem=problem, fix_words="Reinstall turns",
                       fix_command=["moxi", "install", "turns"]))
    else:
        out.append(Row(MODULE, PLACED_ROW, {"none": "off", "current": "ok"}.get(state, "warn"),
                       detail, problem="The placed copy of turns' plugins is not marked as "
                       "belonging to this Moxi installation"))
    written = None
    endpoint_root = placed_root()
    try:
        written = _load_endpoint_file(endpoint_root)
    except FileNotFoundError:
        problem = "Turns' endpoint file for Claude Code is missing"
    except (OSError, ValueError):
        problem = "Turns could not read its endpoint file for Claude Code"
    else:
        command = written.get("command")
        problem = ("Turns' endpoint file for Claude Code names the wrong command"
                   if isinstance(command, str) and command else
                   "Turns' endpoint file for Claude Code names no command")
    try:
        want = str(endpoint_command())
    except SetupError as exc:
        want = None
        out.append(Row(MODULE, ENDPOINT_ROW, "fail", f"no endpoint command: {exc}",
                       problem="Turns found no command that starts its Claude Code endpoint"))
    if want is not None:
        if written is not None and written.get("command") == want:
            out.append(Row(MODULE, ENDPOINT_ROW, "ok", f"names {want}"))
        else:
            detail = ("missing" if written is None else
                      f"names {written.get('command')!r}, but the config and this "
                      f"environment give {want!r}")
            try:
                out.append(_endpoint_file_row(Row, MODULE, detail, problem=problem,
                                              read_entry=read_entry))
            except _Late:
                out.append(_late_row(ENDPOINT_ROW))
                late_entry = True
    if not late_entry:
        try:
            out.extend(_installed_runner_rows(Row, MODULE, read_entry=read_entry))
        except _Late:
            out.append(_late_row("claude installed runner"))
    try:
        out.append(_version_row(Row, MODULE, read_version=read_version))
    except _Late:
        out.append(_late_row("claude code"))
    if sys.platform == "win32":
        out.extend(_windows_rows(Row, MODULE))
    return out


def _windows_rows(row_type, module) -> list:
    """The row Windows alone shows: `claude session socket` fails with the reason a trial
    listen gave (`socket_problem`), and is left out when it listened."""
    problem = socket_problem()
    return [] if problem is None else [
        row_type(module, SOCKET_ROW, "fail", problem,
                 problem="Turns cannot open the socket its Claude Code sessions need")]


def socket_problem() -> str | None:
    """Why the Claude endpoint can't listen here, or None when it can. It tries: a host's
    run's endpoint (`claude_endpoint.GuardsOnly`) makes a folder of its own under version
    2's root, listens on `mod.sock` there as the endpoint does
    (`claude_endpoint.serve_private`), and is closed at once, which removes the folder.
    The reason is that no Unix sockets open here, that both of `mod.sock`'s paths are too
    long, or that a folder or the socket can't be made private."""
    import io

    from . import claude_endpoint, protocol, unix_link

    if sys.platform == "win32" and not unix_link.has_unix_sockets():
        return "Windows here opens no Unix sockets (version 1803 or later has them)"
    harness = claude_endpoint.GuardsOnly(io.BytesIO())
    try:
        sock = protocol.endpoint_socket(harness.make_dir(), protocol.MOD_SOCK)
        claude_endpoint.serve_private(harness, sock)
    except Exception as exc:  # noqa: BLE001 - a doctor reports, it does not raise
        return f"the endpoint can't listen: {exc}"
    finally:
        with contextlib.suppress(Exception):
            harness.close()
    return None


def _not_installed_rows(row_type, module) -> list:
    """The plugin, placed copy and `endpoint.json` rows with Claude Code not installed:
    `off`, in `NOT_INSTALLED`'s words, with no fix, since SETUP would skip. A copy left
    from before (one that can't be read included) is named and left unchecked; SETUP
    neither rewrites nor removes it, and TEARDOWN removes it either way."""
    try:
        left = placed_copy()[0] != "none"
    except Exception as exc:  # noqa: BLE001 - a doctor reports, it does not raise
        log.info("the placed copy could not be read: %s", exc)
        left = True
    if left:
        detail = (f"{NOT_INSTALLED}; turns' plugin copy from before is still in "
                  f"{placed_root()}, unchecked until Claude Code is installed")
    else:
        detail = (f"{NOT_INSTALLED}, so turns places no plugin for it; moxi install turns "
                  "places it once Claude Code is installed")
    names = [f"claude plugin {plugin}" for plugin in (RUNNER, GATE, PREVIOUS)]
    return [row_type(module, name, "off", detail)
            for name in (*names, PLACED_ROW, ENDPOINT_ROW)]


def _user_scope_entry() -> dict | None:
    """The runner's user-scope entry in `claude plugin list`, {} when it is not installed
    at user scope, or None when `claude` is not on PATH or the call fails."""
    claude = _claude()
    if claude is None:
        return None
    try:
        listed = _json_list(claude, "list")
    except (SetupError, OSError, subprocess.TimeoutExpired):
        return None
    return _runner_entry(listed)


def _runner_entry(listed: list) -> dict:
    """The runner's user-scope entry in a `claude plugin list --json`, or {}."""
    return next((p for p in listed if isinstance(p, dict) and p.get("scope") == "user"
                 and p.get("id") == f"{RUNNER}@{MARKETPLACE}"), {})


# -- the reach -------------------------------------------------------------------------


def reach(timeout_s: float = REACH_TIMEOUT_S) -> str | None:
    """Whether a Claude Code session started by hand runs with turns here, from the
    doctor's own readings. Takes no lock and writes nothing; its one `claude` command is
    bounded by `timeout_s`.

    - `start`: `claude` is on PATH, the runner is installed at user scope and not
      disabled, and the placed `endpoint.json` names the endpoint command the config and
      this environment give now.
    - `setup`: `claude` is on PATH, there is an endpoint command, and `moxi install
      turns` would fix what is not so: the runner is not at user scope, or
      `endpoint.json` is missing or names a command that is not an executable file.
    - `absent`: `claude` is not on PATH and nothing is placed, so SETUP skipped its
      Claude step.
    - None: it can't be told, or the install would not fix it: `claude` not on PATH with
      a copy placed, the plugin list not answering within the bound, no endpoint command,
      the runner listed with `enabled` false (SETUP leaves that as it is), or
      `endpoint.json` naming another executable command, which may be the one another
      environment gives.

    On Windows that one command runs through `moxi.proc.run` with `end_leftovers`, so
    a `claude` that hangs, one whose child holds the output open, and one that isn't
    there each give an answer within the bound, and nothing they started is left
    running. On Linux and macOS it runs in a process group of its own, which is killed
    at the bound.
    """
    claude = _claude()
    if claude is None:
        try:
            state = placed_copy()[0]
        except Exception as exc:  # noqa: BLE001 - a copy that can't be read can't tell
            log.info("the placed copy could not be read: %s", exc)
            return None
        return "absent" if state == "none" else None
    try:
        want = str(endpoint_command())
    except SetupError:
        return None
    listed = _bounded_plugin_list(claude, timeout_s)
    if listed is None:
        return None
    entry = _runner_entry(listed)
    if entry.get("enabled") is False:
        return None
    named = (read_endpoint_file() or {}).get("command")
    if named == want:
        return "start" if entry else "setup"
    if isinstance(named, str) and _is_executable(named):
        return None
    return "setup"


def _is_executable(path: str) -> bool:
    return os.path.isabs(path) and os.path.isfile(path) and os.access(path, os.X_OK)


def _bounded_plugin_list(claude: str, timeout_s: float) -> list | None:
    """`claude plugin list --json`'s list, or None when it failed, printed no list, could
    not be started, or did not finish within `timeout_s`.

    On Linux and macOS the command runs in a process group of its own, and the whole
    group is killed at the bound, so a child of `claude` that holds its output open
    can't keep the read past it. Where those systems have no POSIX process groups the
    command is not run, and the reach reads None.

    On Windows the command runs through `moxi.proc.run` with `end_leftovers`, which
    holds it in a job and ends that job when the command ends and at the bound. A
    `claude` that hangs, one whose child holds the output open, and one that isn't
    there each read None within the bound, and nothing they started is left running."""
    if os.name == "nt":
        return _bounded_plugin_list_windows(claude, timeout_s)
    if not hasattr(os, "killpg"):
        return None
    try:
        proc = subprocess.Popen([claude, "plugin", "list", "--json"], text=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        log.info("`claude plugin list --json` could not start: %s", exc)
        return None
    try:
        out, _ = proc.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            pass
        if proc.stdout is not None:
            proc.stdout.close()
        log.info("`claude plugin list --json` did not finish within %g s", timeout_s)
        return None
    if proc.returncode != 0:
        return None
    try:
        data = json.loads(out)
    except ValueError:
        return None
    return data if isinstance(data, list) else None


def _bounded_plugin_list_windows(claude: str, timeout_s: float) -> list | None:
    """The Windows plugin list: `moxi.proc.run` with `end_leftovers`, or None when the
    command can't be started, fails, prints no list, or runs past `timeout_s`."""
    from moxi.proc import run

    try:
        done = run([claude, "plugin", "list", "--json"], timeout_s=timeout_s,
                   end_leftovers=True)
    except subprocess.TimeoutExpired:
        log.info("`claude plugin list --json` did not finish within %g s", timeout_s)
        return None
    except OSError as exc:
        log.info("`claude plugin list --json` could not start: %s", exc)
        return None
    if done.returncode != 0 or not done.stdout:
        return None
    try:
        data = json.loads(done.stdout)
    except (ValueError, UnicodeError):
        return None
    return data if isinstance(data, list) else None


def _user_scope_runner() -> bool | None:
    """Whether the runner is installed at user scope, as SETUP reads it; None when
    `claude` is not on PATH or the call fails."""
    entry = _user_scope_entry()
    return None if entry is None else bool(entry)


#: How the runner's source names the leg it speaks.
_LEG_LINE = re.compile(r"^const LEG = (\d+)\s*$", re.MULTILINE)


def _installed_runner_rows(row_type, module, *, read_entry=None) -> list:
    """The runner Claude Code runs at user scope is its cached copy, not the placed one:
    one row comparing that copy's leg with the endpoint's. No row when the runner is not
    installed at user scope or Claude Code cannot say."""
    from .claude_leg import LEG

    entry = _user_scope_entry() if read_entry is None else read_entry()
    if not entry:
        return []
    name = "claude installed runner"
    where = entry.get("installPath")
    if not isinstance(where, str) or not where:
        return [row_type(module, name, "warn",
                    f"Claude Code names no folder for {RUNNER}@{MARKETPLACE}, so its leg "
                    "cannot be read",
                    problem="Claude Code names no folder for turns' runner plugin")]
    try:
        found = _LEG_LINE.search((Path(where) / "hooks" / "register.ts").read_text("utf-8"))
    except (OSError, UnicodeError) as exc:
        found, why = None, f"cannot be read: {exc}"
    else:
        why = "names no leg"
    if found is None:
        return [row_type(module, name, "warn", f"the runner at {where} {why}",
                    problem="The protocol version of turns' runner plugin in Claude Code "
                    "could not be read")]
    have = int(found.group(1))
    if have == LEG:
        return [row_type(module, name, "ok",
                    f"version {entry.get('version', '?')} at {where}, leg {have} as the "
                    "endpoint")]
    return [row_type(module, name, "fail",
                f"version {entry.get('version', '?')} at {where} speaks leg {have}, the "
                f"endpoint leg {LEG}: every session it loads in runs without turns",
                problem="Turns' runner plugin in Claude Code does not match, so its "
                "sessions run without turns",
                fix_words="Reinstall turns", fix_command=["moxi", "install", "turns"])]


def _endpoint_file_row(row_type, module, detail: str, *, problem: str, read_entry=None):
    if read_entry is None:
        installed = _user_scope_runner()
    else:
        entry = read_entry()
        installed = None if entry is None else bool(entry)
    if installed:
        return row_type(module, ENDPOINT_ROW, "fail",
                   f"{detail}: {RUNNER}@{MARKETPLACE} is installed at user scope, so "
                   "every session it loads in runs without turns until the file is "
                   "rewritten", problem=problem,
                   fix_words="Reinstall turns", fix_command=["moxi", "install", "turns"])
    why = ("no user-scope install of the runner reads it" if installed is False else
           "only a user-scope install of the runner reads it, and `claude plugin list` "
           "could not say whether there is one")
    return row_type(module, ENDPOINT_ROW, "warn",
               f"{detail}; {why}. A launch through launch_additions names its endpoint "
               f"in {ENDPOINT_ENV} and needs no file",
               problem=problem,
               fix_words="Reinstall turns", fix_command=["moxi", "install", "turns"])


def _version_row(row_type, module, *, read_version=None):
    claude = _claude()
    if claude is None:
        return row_type(module, "claude code", "off", "`claude` is not on PATH")
    try:
        done = _run([claude, "--version"]) if read_version is None else read_version()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return row_type(module, "claude code", "fail", f"`claude --version` failed: {exc}",
                        problem="The Claude Code version could not be read")
    version = (done.stdout.split() or ["?"])[0]
    if version in PASSED_VERSIONS:
        return row_type(module, "claude code", "ok", f"{version}, which the probes passed")
    return row_type(module, "claude code", "warn",
               f"{version}, which the probes have not seen (passed: "
               f"{', '.join(PASSED_VERSIONS)})",
               problem="This Claude Code version has not been tested with turns")


__all__ = ["MARKETPLACE", "RUNNER", "GATE", "PREVIOUS", "PANES_CLAUDE", "has_panes",
           "claude_has_panes", "ENDPOINT_FILE", "ENDPOINT_SCRIPT",
           "PASSED_VERSIONS", "SetupError", "claude_root", "placed_root", "plugin_dir",
           "volatile_paths", "endpoint_command", "write_endpoint_file",
           "read_endpoint_file", "placed_copy", "launch_root", "place_copy",
           "claude_plugin_dirs", "launch_endpoint", "ENDPOINT_ENV",
           "install_plugins", "setup", "teardown", "rows", "reach", "REACH_TIMEOUT_S",
           "ENDPOINT_ROW", "NOT_INSTALLED", "PLACED_ROW", "installed"]
