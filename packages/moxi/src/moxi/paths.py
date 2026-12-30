"""Where a Moxi module keeps its files: five roots, and one directory per root per module.

`Layout(module)` resolves them for one module `M`, whose variables take the prefix
`MOXI_<M>_`. For each root the first of these that is set wins (an empty variable counts
as unset):

1. the root's own variable, `MOXI_<M>_<KIND>_HOME` (`MOXI_<M>_RUNTIME_DIR` for runtime),
   which names the root: the module's directory is `<value>/M`;
2. `MOXI_<M>_HOME`, one home for all five of the module's roots: `<value>/<kind>/M`;
3. `MOXI_HOME`, one home for every module: `<value>/<kind>/M`;
4. the platform's default:

    kind     Linux and macOS                             Windows
    data     $XDG_DATA_HOME or ~/.local/share, /moxi/M    <Local>\\moxi\\data\\M
    state    $XDG_STATE_HOME or ~/.local/state, /moxi/M   <Local>\\moxi\\state\\M
    cache    $XDG_CACHE_HOME or ~/.cache, /moxi/M         <Local>\\moxi\\cache\\M
    config   $XDG_CONFIG_HOME or ~/.config, /moxi/M       <Roaming>\\moxi\\config\\M
    runtime  $XDG_RUNTIME_DIR/moxi/M, else               <Local>\\moxi\\runtime\\M
             <state root>/runtime/M

`<Roaming>` and `<Local>` are the user's roaming and local application data folders:
`WIN_PD_OVERRIDE_APPDATA` and `WIN_PD_OVERRIDE_LOCAL_APPDATA` when set and not blank (the
names platformdirs and test shells use), else the folders the shell gives for the user,
whatever `%APPDATA%` and `%LOCALAPPDATA%` say; `windows_dirs(env)` gives the two. Only config roams: data holds machine paths
and SQLite files that must not follow a profile to another machine.

`~` in a default is the home folder the environment gives (`home(env)`): `HOME` on Linux
and macOS, else the user database's entry for this account; on Windows `USERPROFILE`, else
`HOMEDRIVE` and `HOMEPATH`, else the shell's profile folder. An empty variable reads as
unset here too.

`claude_home(env)` is Claude Code's own folder, `$CLAUDE_CONFIG_DIR` else `~/.claude`,
with a leading `~` in the variable read as that same home folder. `pi_path(value, env)`
is a path as Pi reads it (its tool form with `tool=True`), the one reader every guard
and module that judges a path Pi opens calls; it raises `LookupError` for a path it
can't place. `pi_agent_dir(env)` is Pi's agent folder, `$PI_CODING_AGENT_DIR` else
`~/.pi/agent`, read by `pi_path`.

The anchor (`anchor_dir()`) is the one directory no variable a user sets moves: the core's
data directory as the account itself places it, `~/.local/share/moxi/moxi` under the
account's home in the user database on Linux and macOS (not `HOME`), and
`<Local>\\moxi\\data\\moxi` under the local folder the shell gives on Windows (not
`LOCALAPPDATA` or an override). So two processes of one account find one anchor whatever
their environments say. The core keeps its record of the terminal's environment there,
`terminal.json` (`terminal_record()`). Only test kits set `MOXI_ANCHOR_HOME`, which stands
in for the account's folder so that a test never touches the real one.

The state and cache directories of a module that already has them under a host folder,
`<root>/<label>/M` (the layout before this one), are read where they are until they are
moved: `state_dir` and `cache_dir` return the old directory while the new one does not
exist.

`core()` is the core's own layout, for the name `moxi`: it reads only `MOXI_HOME` and the
defaults. The core keeps its device id and its install lock there.

Every method takes an optional `env` mapping and reads `os.environ` without one. Given a
mapping, a resolver reads the environment only through it, never the process's own: a
check can resolve another process's folders from the variables that process had.

A module writes only under its own five directories. `script(name)` is where one of this
environment's own console scripts lives, and `python()` is this environment's Python, for
a module that writes the path of its own entry point into a hook, a unit file or a
launcher's argv: neither is ever looked up on PATH, where another program of the same
name may stand first.

`uname()` is `platform.uname()`, read on Windows without the WMI query that can corrupt
the process (its docstring says how); Moxi's code reads the system, its release and
machine and the host name through it. In a process of Moxi's own `platform` makes no WMI
query at all, whoever asks (`moxi._mark`, No WMI query); `uname()` keeps a user's
program that imports the core from the query too.

`link_target(path)` is the target a link or junction holds, spelled as this system spells
a path (on Windows without the `\\\\?\\` prefix and with `\\` for `/`). Moxi's code reads
a link's target through it wherever it compares one.

The write guard. While a pytest run is active, the core refuses a write that would land
in a real place: the operator's own Moxi config or state, or, with Moxi code on the
writing thread's stack, a harness home or a supervisor unit folder. It judges writes, at
the call, through an audit hook (`sys.addaudithook`), never path resolution: every
resolver here returns its path as it would outside a test. A read is never refused.

- A run is active when `running_under_pytest()` names a signal: `PYTEST_CURRENT_TEST` or
  `PYTEST_VERSION` set, `MOXI_TEST_RUN_PID` naming a live process whose command line is a
  pytest run, or a frame of pytest's entry function or session wrapper on any thread's
  stack. An imported pytest alone is no run.
- The hook is installed once when the core is imported. It does nothing unless a pytest
  run is active, so a process that later acquires its first run signal has no unguarded
  write window.
- A write is what `moxi.writes` reads as one. The guard lets through making a folder and
  setting a folder's mode, owner or times; it refuses, in a real place, `open` for
  writing, creating, appending or truncating, a rename or replace with either end real, a
  removal, a link, a truncate, a file's mode, owner, times or extended attributes, a
  copy or move's destination, a SQLite connect that isn't `mode=ro`, `tempfile.mkstemp`,
  and a bind of a filesystem `AF_UNIX` socket. So a lock file opened to create it, a log
  opened for append, a read-write SQLite connect and an atomic replace's temp file are
  refused there, even for a read.
- The refusal raises `UnfencedTest`, a `RuntimeError`, before anything is written. Its
  message names the call and the path, the place and why it is real, the run signal,
  that nothing was written, and the fix.
- What counts as real: what Moxi's resolvers (the five roots of the core and of each
  module a locator names, the anchor, `claude_home` and `.claude.json`, Codex's home,
  OpenCode's config folders, Pi's agent folder (`pi_agent_dir`), systemd's user unit
  folder and launchd's agents folder)
  give from the operator's own inputs. The account's inputs every process reads itself:
  the account's home in the user database (never `HOME`) and, on Linux, logind's
  `/run/user/<uid>`; on Windows the folders the shell gives. The operator's environment
  is read only by a process no test could have chosen: at the core's first import the
  process keeps its environment (`moxi._mark`), and it is a test's when
  `PYTEST_CURRENT_TEST` was set, `MOXI_TEST_RUN_PID` named another live pytest run, or
  `PYTEST_VERSION` was set with no pytest frame on the stack. A clean process adds the
  places its environment gives and hands its whole set to every process it starts, in
  `MOXI_REAL_PLACES` (`REAL_PLACES_ENV`); a test's process adds only the set it was
  handed. When the test fence arms a run it publishes that set at arm time
  (`publish_real_places`), before any test, worker or child starts, so every
  process of the run inherits it through any environment copy; plain
  `import moxi` only reads an inherited value, and a process outside a fenced
  run resolves its set lazily from its own first-import snapshot at the first
  judged write. A relative result names no place. The short socket folder `/tmp/moxi-<uid>` is
  no place: a write at an entry `socket_path` returned in this process is judged at the
  long path it stands for. Places and write paths compare resolved, by whole
  components, without case on Windows and macOS.
- The run's own places are no real place, wherever they sit: the checkout that holds the
  folder a clean process started in (`moxi._mark`; the nearest folder at or above it
  with a `.git` entry), and the process's environment (`sys.prefix`) when it is inside
  that checkout. A real place that holds one of them guards nothing inside it, so a run
  started from a checkout under a module's cache, state or data folder writes its own
  bytecode, caches and build files there; every other path in that real place stays
  guarded. A real place inside the checkout or at its path stays guarded too, except
  inside the environment when the environment sits in it: with a home kept in git, a
  venv under a real place in that home is not guarded. A clean process hands its own
  places down with its real set; a test's process has the ones it was handed. With no
  `.git` above the start folder a run has no own places.
- Inside a fenced test the fence's own hook refuses and records: a test kit registers
  its fence (`register_fence`), and while it answers that it is active the core stands
  aside. `MOXI_TEST_REAL_SUPERVISOR=1` lifts the guard for the unit folders only.

What the guard can't see:

- A process with no run signal: a child whose environment a test builds from nothing,
  with no pytest variable and no `MOXI_TEST_RUN_PID`, or a process detached from the run
  (a double-forked daemon, a unit the supervisor starts). Pass `MOXI_TEST_RUN_PID` on to
  a child built from nothing.
- A run started without a pytest command line (an IDE or a script calling
  `pytest.main()`) is a run in its own process, but a child that carries only the run pid
  has no run signal under it.
- A program that isn't Python running the core: git, a harness's own CLI, any other
  tool a test or Moxi starts.
- Writes no audit event reports: SQLite's `ATTACH DATABASE` and `VACUUM INTO`, a write
  through a descriptor opened earlier or inherited, `os.mkfifo`, `os.mknod`, and a C
  extension's own writes.
- A write relative to a directory descriptor: `open` or `os.open` given `dir_fd`,
  which `os.*at` calls and `shutil.rmtree`'s walk use. The audit event reports the
  relative path and not the folder the descriptor stands for, so the guard judges it
  against the working directory. A real file whose relative path doesn't resolve to a
  real place from there is changed unseen. Covering it would take a wrapper around
  `os.open` in every Moxi process; the build's wrapper added a frame to ordinary
  writes and misjudged nested calls, and that wrapper is taken out. Every other write
  stays judged as before.
- The operator's own placements where no set was handed down: a test's process that was
  handed no `MOXI_REAL_PLACES` guards the account's places only.
- A placement made before the core's first import without moxi-dev (a conftest that sets
  `MOXI_HOME` at import, an ini setting, a plugin's early hook) looks like the
  operator's, so the guard refuses the tests' writes there; the message names both fixes.
- An account the system doesn't give (a uid with no user-database entry, no folder from
  the shell) has no account places; the guard installs without raising.
- A short socket path the process didn't resolve itself stands for nothing it knows, and
  a write there goes through.
- A hand-set `MOXI_REAL_PLACES` in a test's process is trusted as the run's; it can add
  places, never remove the account's.
- Code in the run that registers a fence: `register_fence` checks no caller, so code in
  the process can switch the core's guard off in that process alone. It fences mistakes,
  not a test written to get past it. One function per process, the last registered; one
  that raises or answers anything but `True` counts as no fence.

This module is imported on hook paths, so it imports nothing heavy at module level.
"""

from __future__ import annotations

import ntpath
import os
import posixpath
import re
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from . import _mark, names

_WINDOWS = sys.platform == "win32"

#: The file name of a module's config file, in its config directory.
CONFIG_FILE = "config.toml"

#: The suffixes, after a module's prefix, of every variable that moves its roots.
LOCATORS = ("HOME", "DATA_HOME", "STATE_HOME", "CACHE_HOME", "CONFIG_HOME", "RUNTIME_DIR")

#: The one home for every module's roots.
HOME_ENV = "MOXI_HOME"

#: The device label shared by every module that names none of its own.
DEVICE_ENV = "MOXI_DEVICE"

#: The longest socket path, in bytes, that `socket_path` returns under a runtime directory.
#: macOS allows 104 bytes in a socket address and Linux 108.
SOCKET_MAX = 100

#: The most bytes a test run's own tree takes below the temp root it is given, its tests'
#: Unix sockets included. A root whose resolved path is under `SOCKET_MAX -
#: TEST_TREE_MAX_BYTES` bytes leaves room for them. It is a run's own folder there (a
#: separator, a four-character prefix and 6 more: 11), an xdist worker's `/popen-gw<K>`
#: (up to 12), and the deepest socket a Moxi test binds below its `tmp_path`'s parent
#: (51, measured), with 2 spare.
TEST_TREE_MAX_BYTES = 76

#: pytest's own variable for the root its temp folders go under.
PYTEST_DEBUG_TEMPROOT_ENV = "PYTEST_DEBUG_TEMPROOT"

# Where a socket path too long for its runtime directory goes instead, as
# `<_SHORT_ROOT>/moxi-<uid>/`: `/tmp`, not `$TMPDIR`, which on macOS is long itself.
_SHORT_ROOT = "/tmp"
# Each short socket path `socket_path` has returned in this process, resolved, with the
# resolved long path it stands for.
_SHORT_SOCKETS: dict[str, str] = {}

# The XDG variable and its default for each root kind but runtime.
_XDG = {
    "data": ("XDG_DATA_HOME", "~/.local/share"),
    "state": ("XDG_STATE_HOME", "~/.local/state"),
    "cache": ("XDG_CACHE_HOME", "~/.cache"),
    "config": ("XDG_CONFIG_HOME", "~/.config"),
}


class Layout:
    """The roots and directories of one module, under one environment prefix.

    An empty `prefix` reads no variable of the module's own: that is the core's layout,
    `core()`.
    """

    def __init__(self, module: str, prefix: str | None = None):
        self.module = names.check_module_name(module)
        self.prefix = names.env_prefix(module) if prefix is None else prefix
        self.namespace = names.NAMESPACE

    def __repr__(self) -> str:
        return f"Layout({self.module!r}, {self.prefix!r})"

    def __eq__(self, other: object) -> bool:
        return (isinstance(other, Layout)
                and (self.module, self.prefix) == (other.module, other.prefix))

    def __hash__(self) -> int:
        return hash((self.module, self.prefix))

    def locators(self) -> tuple[str, ...]:
        """The names of every variable that moves this module's roots."""
        own = tuple(f"{self.prefix}{suffix}" for suffix in LOCATORS) if self.prefix else ()
        return (*own, HOME_ENV)

    def device(self, env: Mapping[str, str] | None = None, *,
               create: bool = True) -> str | None:
        """This device's label for the module (`device_label`, with its `create`)."""
        return _label(self.prefix, _env(env), create=create)

    # -- the roots ---------------------------------------------------------------------

    def _own(self, env: Mapping[str, str], suffix: str) -> str | None:
        return env.get(f"{self.prefix}{suffix}") or None if self.prefix else None

    def _root(self, kind: str, env: Mapping[str, str] | None) -> Path:
        _arm()
        effective_env = _env(env)
        if per_root := self._own(effective_env, "RUNTIME_DIR" if kind == "runtime"
                                 else f"{kind.upper()}_HOME"):
            return Path(per_root)
        if home := self._own(effective_env, "HOME") or effective_env.get(HOME_ENV):
            return Path(home) / kind
        if _WINDOWS:
            roaming, local = windows_dirs(effective_env)
            return Path(roaming if kind == "config" else local) / self.namespace / kind
        if kind == "runtime":
            if xdg := effective_env.get("XDG_RUNTIME_DIR"):
                return Path(xdg) / self.namespace
            # No login runtime directory (some containers): under the state root instead.
            return self._root("state", effective_env) / "runtime"
        variable, default = _XDG[kind]
        xdg = effective_env.get(variable) or _expanduser(default, effective_env)
        return Path(xdg) / self.namespace

    def data_root(self, env: Mapping[str, str] | None = None) -> Path:
        return self._root("data", env)

    def state_root(self, env: Mapping[str, str] | None = None) -> Path:
        return self._root("state", env)

    def cache_root(self, env: Mapping[str, str] | None = None) -> Path:
        return self._root("cache", env)

    def config_root(self, env: Mapping[str, str] | None = None) -> Path:
        return self._root("config", env)

    def runtime_root(self, env: Mapping[str, str] | None = None) -> Path:
        return self._root("runtime", env)

    # -- the module's directories ------------------------------------------------------

    def data_dir(self, env: Mapping[str, str] | None = None) -> Path:
        return self.data_root(env) / self.module

    def state_dir(self, env: Mapping[str, str] | None = None) -> Path:
        """The module's state directory, or its old one under a host folder until moved."""
        effective_env = _env(env)
        return self._in_place(self.state_root(effective_env), effective_env)

    def cache_dir(self, env: Mapping[str, str] | None = None) -> Path:
        """The module's cache directory, or its old one under a host folder until moved."""
        effective_env = _env(env)
        return self._in_place(self.cache_root(effective_env), effective_env)

    def config_dir(self, env: Mapping[str, str] | None = None) -> Path:
        return self.config_root(env) / self.module

    def runtime_dir(self, env: Mapping[str, str] | None = None, *,
                    create: bool = False) -> Path:
        """The module's runtime directory, where its sockets and page servers live.

        With `create=True` it is made private (`moxi.files.private_dir`): on POSIX 0700
        and refused when another user owns it; on Windows with an access list that grants
        only this user, read back to check. A process that serves a socket or a page
        creates its own runtime directory this way.
        """
        path = self.runtime_root(env) / self.module
        if create:
            from . import files

            files.private_dir(path)
        return path

    def config_file(self, env: Mapping[str, str] | None = None) -> Path:
        """The module's one config file."""
        return self.config_dir(env) / CONFIG_FILE

    def _in_place(self, root: Path, env: Mapping[str, str]) -> Path:
        new = root / self.module
        if os.path.exists(new):
            return new
        return self._legacy(root, env) or new

    def _legacy(self, root: Path, env: Mapping[str, str]) -> Path | None:
        """The module's old directory under a host folder in `root`, or None.

        This is the one test for it: the read in place above, the home move
        (`moxi.home`) and the doctor's home row all find the old directory here, so the
        folder the module reads is the folder the move moves and the doctor names. It is
        `<root>/<label>/<module>` for the first label tried (the module's device
        variable, then the host name) where that path is a directory, a symbolic link to
        a directory counting as one.
        """
        for label in _legacy_labels(self.prefix, env):
            old = root / label / self.module
            if os.path.isdir(old):
                return old
        return None


def core() -> Layout:
    """The core's own layout: the name `moxi`, reading only `MOXI_HOME` and the defaults.

    `core().state_dir()` is `~/.local/state/moxi/moxi/` on Linux by default.
    """
    return Layout(names.HARNESS, prefix="")


def core_lock(env: Mapping[str, str] | None = None) -> Path:
    """The core lock's file, `install.lock` in the core's state directory."""
    return core().state_dir(env) / "install.lock"


# -- the device -------------------------------------------------------------------------

#: The file in the core's state directory that holds this device's id.
DEVICE_ID = "device-id"


def device_id(env: Mapping[str, str] | None = None) -> str:
    """This device's id: a UUID (32 hex digits) written once in the core's state directory.

    Two first runs at once, in two processes or two threads of one, agree on one id: the
    file is written under a lock, and only when it is still missing once the lock is held.
    """
    path = core().state_dir(env) / DEVICE_ID
    if found := _read_id(path):
        return found
    import uuid

    from . import files

    files._make_dirs(path.parent)
    # This process's threads queue for the lock rather than being refused by it.
    with files._gated_lock(path.with_name(f"{DEVICE_ID}.lock")):
        if found := _read_id(path):
            return found
        fresh = uuid.uuid4().hex
        files.atomic_write(path, f"{fresh}\n")
    return fresh


def device_label(module: str | None = None, env: Mapping[str, str] | None = None, *,
                 create: bool = True) -> str | None:
    """This device's label: `MOXI_<M>_DEVICE` when `module` is given and that is set, else
    `MOXI_DEVICE`, else `device_id()`. The variables name the device only; neither moves
    a root.

    `create=False` only reads, for a reader such as a doctor: it gives None where
    `device_id()` would write the first id, and a state root it can't read raises
    `OSError`, on Windows after up to a second of trying again.
    """
    prefix = names.env_prefix(module) if module is not None else ""
    return _label(prefix, _env(env), create=create)


def _label(prefix: str, env: Mapping[str, str], *, create: bool = True) -> str | None:
    own = env.get(f"{prefix}DEVICE") if prefix else None
    if label := own or env.get(DEVICE_ENV):
        return label
    if create:
        return device_id(env)
    return _read_id(core().state_dir(env) / DEVICE_ID)


def _read_id(path: Path) -> str | None:
    """The id in the file at `path`, or None where the file is missing or empty.

    On Windows an open that meets another process renaming the file into place raises
    `PermissionError`, so the read is then tried again for as long as `files.replace`
    tries. `files` is imported only then, which keeps the usual read cheap for a hook.
    """
    def read() -> str:
        return path.read_text(encoding="utf-8")

    try:
        try:
            text = read()
        except PermissionError:
            if not _WINDOWS:
                raise
            from . import files

            text = files._windows_retry(read)
    except FileNotFoundError:
        return None
    return text.strip() or None


def _legacy_labels(prefix: str, env: Mapping[str, str]) -> list[str]:
    """The host-folder names the old layout used: the module's device variable, then the
    host name."""
    labels = []
    if prefix and (own := env.get(f"{prefix}DEVICE")):
        labels.append(own)
    labels.append(_host_name())
    return [label for label in labels
            if label and label not in (".", "..") and "/" not in label and "\\" not in label]


def _host_name() -> str:
    if _WINDOWS:
        return uname().node
    return os.uname().nodename


# Held while `uname` has platform's WMI query replaced.
_UNAME: list = []


def uname():
    """This system's `platform.uname()`, read without a WMI query.

    On Windows, CPython 3.12's `platform` answers its first `uname()` (and so `system()`,
    `node()`, `release()`, `version()`, `machine()` and `processor()`) with WMI queries,
    each run on a thread of its own. A query that outlasts its wait, as one does where WMI
    is slow to answer the account (an account without admin rights, a loaded machine), is
    given up while its thread runs on, holding a pointer into the caller's stack frame.
    When the thread ends it reads that frame, long reused or gone, and closes the handle
    it finds there: the process faults, or a file, pipe or socket it holds is closed under
    it. Here the query is refused while `uname()` and its processor are read, so
    `platform` takes its own fallback (`sys.getwindowsversion()`, the `ver` command, the
    `PROCESSOR_*` variables) and keeps the answer for the process: the six calls above
    then make no query. In a user's program that imports the core, `platform.win32_ver()`
    and `platform.platform()` still do; in a process of Moxi's own nothing does, since the
    core's import refuses the query there for good (`moxi._mark.no_wmi`). Moxi's own code
    reads those six through this first.

    Elsewhere it is `platform.uname()`, which makes no query.
    """
    import platform

    if not _WINDOWS:
        return platform.uname()
    import threading

    if not _UNAME:
        _UNAME.append(threading.Lock())
    with _UNAME[0]:
        query = getattr(platform, "_wmi_query", None)
        if query is None:
            return platform.uname()

        def refused(*_args):
            raise OSError("no WMI query: moxi.paths.uname reads platform's fallback")

        platform._wmi_query = refused
        try:
            answer = platform.uname()
            _ = answer.processor  # worked out on its first read, so read it here
        finally:
            platform._wmi_query = query
    return answer


# -- links --------------------------------------------------------------------------------

def link_target(path: str | os.PathLike) -> str:
    """The target the symbolic link or junction at `path` holds, spelled as this system
    spells a path: what `os.readlink` reads, and on Linux and macOS exactly that.

    On Windows `os.readlink` gives an absolute target in the form the system keeps it,
    `\\\\?\\C:\\...` (`\\\\?\\UNC\\server\\share\\...` for a share), and a target written
    with `/` keeps its `/`. Here each `/` reads as `\\`, and the prefix is dropped from a
    drive or share path (a share as `\\\\server\\share\\...`), so the text compares equal
    to the path the link was made from. A long form that names no drive or share (a
    volume's `\\\\?\\Volume{...}`) is kept as it is. A relative target stays relative.
    Raises what `os.readlink` raises: `OSError` where `path` is no link.
    """
    text = os.readlink(os.fspath(path))
    if not _WINDOWS:
        return text
    return _windows_spelling(text)


def _windows_spelling(text: str) -> str:
    """`text`, a link's target as Windows keeps it, as `link_target` spells it."""
    text = text.replace("/", "\\")
    if not text.startswith("\\\\?\\"):
        return text
    rest = text[4:]
    if rest[:4].upper() == "UNC\\":
        return "\\\\" + rest[4:]
    if rest[:1].isalpha() and rest[1:3] == ":\\":
        return rest
    return text


# -- sockets and this environment's programs --------------------------------------------

def socket_path(module: str, name: str,
                env: Mapping[str, str] | None = None, *, make: bool = True) -> str:
    """The path of module `module`'s Unix socket `name`, under `SOCKET_MAX` bytes.

    `<runtime_dir>/<name>.sock` when that is short enough, else `/tmp/moxi-<uid>/<h>.sock`
    with `h` the first 16 hex digits of the long path's SHA-256. By default the short
    directory is made private. With `make=False` its address is returned without making
    the directory or changing its mode. In either case a short directory that is a link
    or belongs to another user is refused. The hash is of the long path resolved from
    `env`. The short path is under `/tmp` because `$TMPDIR` can itself be long. The runtime
    directory is never created here. This process keeps each short path it has returned
    with the long path it stands for, so the write guard judges a write there as one at
    the long path. On Windows, where endpoints are named pipes, raises `NotImplementedError`.
    """
    if _WINDOWS:
        raise NotImplementedError("Windows has no Unix socket paths; its endpoints are "
                                  "named pipes")
    if not name or name in (".", "..") or "/" in name or "\0" in name:
        raise ValueError(f"{name!r} is not a socket name")
    path = os.path.join(_layout(module).runtime_dir(env), f"{name}.sock")
    encoded = os.fsencode(path)
    if len(encoded) < SOCKET_MAX:
        return path
    import hashlib

    short_dir = Path(_SHORT_ROOT) / f"moxi-{os.getuid()}"
    if make:
        from . import files

        files.private_dir(short_dir)
    else:
        _check_short_socket_dir(short_dir)
    found = os.path.join(short_dir, f"{hashlib.sha256(encoded).hexdigest()[:16]}.sock")
    # The write guard judges a write at this short path as one at the long path.
    _SHORT_SOCKETS[os.path.join(os.path.realpath(short_dir), os.path.basename(found))] = \
        os.path.realpath(path)
    return found


def _check_short_socket_dir(short_dir: Path) -> None:
    """Refuse an existing short socket directory with the wrong type or owner."""
    import stat

    try:
        st = short_dir.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(st.st_mode):
        raise PermissionError(f"{short_dir} is a symbolic link; a private directory must not be")
    if not stat.S_ISDIR(st.st_mode):
        raise NotADirectoryError(f"{short_dir} is not a directory")
    if st.st_uid != os.getuid():
        raise PermissionError(f"{short_dir} is owned by user {st.st_uid}, not by this user")


def script(name: str) -> Path:
    """The path of console script `name` in this Python environment's scripts directory
    (`name.exe` on Windows), never one found on PATH.

    Raises `FileNotFoundError` when the environment holds no such script. Only the scripts
    directory is looked in: not PATH, and not the working directory, which Windows'
    own search tries first.
    """
    scripts = _scripts()
    for candidate in _script_names(name):
        path = scripts / candidate
        if path.is_file() and os.access(path, os.X_OK):
            return path
    raise FileNotFoundError(f"{name} is not installed in this environment "
                            f"(looked in {scripts})")


def _script_names(name: str) -> list[str]:
    """The file names script `name` may have: `name` itself on POSIX; on Windows `name`
    with each `PATHEXT` extension, or `name` alone when it already ends in one."""
    if not name or name in (".", "..") or "/" in name or "\\" in name or "\0" in name:
        return []
    if not _WINDOWS:
        return [name]
    extensions = [e for e in os.environ.get("PATHEXT", "").split(os.pathsep) if e]
    extensions = extensions or [".COM", ".EXE", ".BAT", ".CMD"]
    if any(name.lower().endswith(e.lower()) for e in extensions):
        return [name]
    return [name + e.lower() for e in extensions]


def python() -> Path:
    """This environment's Python: `python` (`python.exe` on Windows) in its scripts
    directory.

    It is the environment's own path, not the interpreter it resolves to, so it stays put
    when the environment is upgraded (`uv tool upgrade`); hooks and units write it. An
    interpreter whose scripts directory holds no `python` (a system Python with only
    `python3`) gets `sys.executable`.
    """
    path = _scripts() / ("python.exe" if _WINDOWS else "python")
    return path if path.is_file() else Path(sys.executable)


def _scripts() -> Path:
    import sysconfig

    return Path(sysconfig.get_path("scripts"))


# -- helpers ----------------------------------------------------------------------------

def _layout(module: str) -> Layout:
    """`core()` for the core's own name, else the module's layout."""
    return core() if module == names.HARNESS else Layout(module)


def _env(env: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if env is None else env


def _expanduser(path: str, env: Mapping[str, str]) -> str:
    """`path` with a leading `~` expanded from `environ` alone.

    A bare `~` or a `~/` start (also `~\\` on Windows) becomes `home(environ)`; the
    process's own environment is never read for it. `~user/...` is another user's home,
    found the way `os.path.expanduser` finds it. When nothing places the home (no `HOME`
    and no user-database entry), `path` is left as it is, as `os.path.expanduser` leaves
    it.
    """
    if _home_relative(path):
        found = _home(env)
        return path if found is None else found + path[1:]
    return os.path.expanduser(path)


def _home_relative(path: str) -> bool:
    """Whether `path` is a bare `~` or starts `~/` (also `~\\` on Windows)."""
    seps = ("/", "\\") if _WINDOWS else ("/",)
    return path == "~" or path.startswith(tuple("~" + sep for sep in seps))


def home(env: Mapping[str, str] | None = None) -> Path:
    """The home folder `env` places (`os.environ` without one), read from it alone.

    On Linux and macOS that is `HOME`, else this account's home in the user database. On
    Windows it is `USERPROFILE`, else `HOMEDRIVE` and `HOMEPATH`, else the profile folder
    the shell gives. An empty variable reads as unset. Raises `LookupError` when nothing
    places one: no variable, and no user-database entry or profile folder.
    """
    found = _home(_env(env))
    if found is None:
        raise LookupError("nothing places the home folder: no HOME is set and this "
                          "account has no home of its own")
    return Path(found)


def claude_home(env: Mapping[str, str] | None = None) -> Path:
    """Claude Code's folder, `$CLAUDE_CONFIG_DIR`, else `~/.claude`, placed by `env`
    (`os.environ` without one) alone: `_own_dir` over the `claude` row the core ships.

    An empty `CLAUDE_CONFIG_DIR` reads as unset. A value that is `~` or starts `~/` is
    under the home folder `env` places (`home(env)`), never this process's own; `~user`
    is that user's home, found as `os.path.expanduser` finds it; any other value is taken
    as given, a relative one too. A leading `~` is never read as a folder named `~` under
    this process's working directory: that folder is never the one the user meant, and
    the expanded one is what a shell gives for an unquoted `CLAUDE_CONFIG_DIR=~/x`.
    Raises `LookupError`, as `home` does, when the home is needed and nothing places one.
    """
    _arm()
    from ._harness_rows import ROWS

    row = next(row for row in ROWS if row["name"] == "claude")
    found = _own_dir(row["own_dir_env"], row["own_dir"], env)
    assert found is not None  # the row ships a default folder
    return found


def _own_dir(variable: str, default: str, env: Mapping[str, str] | None = None
             ) -> Path | None:
    """A harness's own folder in `env` (`os.environ` without one): `variable`'s value when
    `variable` is named and its value is set and not empty, else `default`; None when
    neither gives one.

    A value or default that is `~` or starts `~/` (also `~\\` on Windows) is placed under
    `home(env)`, never this process's home; `~user` is that user's home, as
    `os.path.expanduser` finds it; any other is taken as given, a relative one too.
    Raises `LookupError`, as `home` does, when the home is needed and nothing places one.
    """
    effective_env = _env(env)
    given = (effective_env.get(variable) if variable else None) or default
    if not given:
        return None
    if _home_relative(given):
        base = str(home(effective_env))
        if len(given) > 1 and base.endswith(("/", "\\")):
            base = base[:-1]
        return Path(base + given[1:])
    return Path(os.path.expanduser(given))


def pi_agent_dir(env: Mapping[str, str] | None = None) -> Path:
    """Pi's agent folder in `env` (`os.environ` without one), as Pi finds it: the
    variable the core's `pi` row names, `PI_CODING_AGENT_DIR`, when it is set and not
    empty, else the row's default, `~/.pi/agent`, each read by `pi_path`'s plain form.

    Raises `LookupError` when `pi_path` can't place the folder: a `file://` URL Pi can't
    make a path of (Pi doesn't start with one), or no home where one is needed. The
    message names the variable when it was set.
    """
    from ._harness_rows import ROWS

    row = next(row for row in ROWS if row["name"] == "pi")
    effective_env = _env(env)
    named = effective_env.get(row["own_dir_env"])
    try:
        return Path(pi_path(named or row["own_dir"], effective_env))
    except LookupError as exc:
        if not named:
            raise
        raise LookupError(f"Pi can't read {row['own_dir_env']}={named}: {exc}") from None


def pi_path(value: str, env: Mapping[str, str] | None = None, *, tool: bool = False,
            windows: bool | None = None) -> str:
    """`value` as Pi 1.9.0 reads a path before it joins it to its working directory
    (`normalizePath`), in `env` (`os.environ` without one), on Windows when `windows`
    (this system's rule when None). Each guard and reader that judges a path Pi opens
    reads it here.

    The plain form, which Pi's agent folder takes (`pi_agent_dir`), reads in this order:

    1. On Windows a Git Bash, MSYS, Cygwin or WSL drive path (`/c/x`, `/mnt/c/x`,
       `/cygdrive/c/x`: one `/` first and no `\\` in it) is that drive's (`C:\\x`).
    2. A bare `~` is the home Pi finds (Node's `os.homedir`): on Windows `USERPROFILE`,
       else the shell's profile folder, never `HOMEDRIVE` and `HOMEPATH`; elsewhere
       the home `home(env)` finds. `~/x` (also `~\\x` on Windows) is `x` joined
       under it and normalized as Node's `path.join` does: `.` and `..` taken, repeated
       separators made one, a trailing one kept.
    3. A `file://` URL is the path Node's URL parser and `fileURLToPath` make of it
       (`_file_url_path`).
    4. Any other value is taken as given: `~user/x` and a relative path too, which Pi
       reads under its working directory.

    The tool form (`tool`), which Pi's `read`, `write`, `edit`, `grep`, `find` and `ls`
    take, first makes each odd space (U+00A0, U+2000 to U+200A, U+202F, U+205F, U+3000) a
    plain one and drops one leading `@`.

    Raises `LookupError` for a path it can't place: no home where one is needed, a
    `file://` URL Node refuses (so Pi opens nothing), a `file://` URL whose path Nodes
    read differently (`C:a/..`, where Pi's path turns on its Node), and on Windows a URL
    whose host Node rewrites in a way not repeated here (an international, IPv6 or
    numeric host other than a plain dotted IPv4 address). A guard that judges a Pi path
    refuses a call whose path this raises for.
    """
    effective_env = _env(env)
    on_windows = _WINDOWS if windows is None else windows
    if tool:
        value = value.translate(_PI_SPACES)
        if value.startswith("@"):
            value = value[1:]
    if on_windows and value.startswith("/") and not value.startswith("//") \
            and "\\" not in value:
        found = re.fullmatch(_PI_SHELL_DRIVE, value)
        if found:
            value = found[1].upper() + ":\\" + (found[2] or "").replace("/", "\\")
    if value == "~":
        return _pi_home(effective_env, windows=on_windows)
    if value.startswith("~/") or (on_windows and value.startswith("~\\")):
        home_dir = _pi_home(effective_env, windows=on_windows)
        rest = value[2:]
        sep = "\\" if on_windows else "/"
        return _node_normalize(home_dir + sep + rest if rest else home_dir,
                               windows=on_windows)
    if value.startswith("file://"):
        try:
            return _file_url_path(value, windows=on_windows)
        except ValueError as exc:
            raise LookupError(f"Pi can't read {value!r}: {exc}") from None
    return value


def _pi_home(env: Mapping[str, str], *, windows: bool) -> str:
    """The home Pi finds (Node's `os.homedir`) in `env`: on Windows `USERPROFILE`, else
    the shell's profile folder (on a Windows system); elsewhere the home `home(env)` finds
    there. Raises `LookupError` when nothing places one."""
    found: str | None
    if windows:
        found = env.get("USERPROFILE")
        if not found and _WINDOWS:
            try:
                from . import _win

                found = _win.known_folder("profile")
            except OSError:
                found = None
    else:
        found = _home(env, windows=False)
    if not found:
        raise LookupError("nothing places the home folder Pi reads")
    return found


def _node_normalize(text: str, *, windows: bool) -> str:
    """`text` as Node's `path.normalize` makes it: `.` and `..` taken, repeated
    separators made one (on Windows `/` read as `\\`), a trailing separator kept."""
    if windows:
        normalized = ntpath.normpath(text)
        trailing = text.endswith(("/", "\\"))
        sep = "\\"
    else:
        normalized = re.sub(r"^//+", "/", posixpath.normpath(text))
        trailing = text.endswith("/")
        sep = "/"
    if trailing and not normalized.endswith(sep):
        normalized += sep
    return normalized


#: The spaces Pi's tools read in a path as a plain space.
_PI_SPACES = dict.fromkeys((0xA0, *range(0x2000, 0x200B), 0x202F, 0x205F, 0x3000), " ")
#: A Git Bash, MSYS, Cygwin or WSL drive path, which Pi reads on Windows as the drive's: Pi's
#: own pattern, whose `.` matches no line end, as JavaScript's doesn't.
_PI_SHELL_DRIVE = r"/(?:mnt/|cygdrive/)?([a-zA-Z])(?:/([^\n\r\u2028\u2029]*))?"


#: What a URL parser strips from a URL's ends: C0 controls and the space.
_URL_ENDS = "".join(map(chr, range(0x21)))
#: What a URL parser refuses in a host once it is percent-decoded.
_URL_HOST_REFUSED = frozenset("".join(map(chr, range(0x21))) + "#%/:<>?@[\\]^|\x7f")
#: A Windows drive letter as a URL writes it, `C:` or `C|`.
_URL_DRIVE = r"[a-zA-Z][:|]"
#: A first path segment led by a drive letter and `:` that runs on (`C:a`, which isn't a
#: drive): Node 22 never takes it away with `..`, Node 26 does, so which path Pi opens
#: turns on the Node it runs under, and the reader raises.
_URL_DRIVE_LED = r"[a-zA-Z]:"
_URL_DRIVE_LED_UP = ("a file URL's `..` after a first segment led by a drive letter"
                     " (`C:a/..`) reads differently under different Nodes")
#: A path segment a URL parser reads as `..`, and one it reads as `.`.
_URL_UP = frozenset(("..", ".%2e", "%2e.", "%2e%2e"))
_URL_HERE = frozenset((".", "%2e"))
#: A plain dotted IPv4 address, which a URL parser keeps as it is written.
_URL_IPV4 = r"(?:(?:25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])\.){3}" \
    r"(?:25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])"


def _file_url_path(url: str, *, windows: bool) -> str:
    """The path Node's `fileURLToPath` gives for the `file://` URL `url`, on Windows when
    `windows`.

    The URL is read as a URL parser reads it: its ends stripped of controls and spaces,
    tabs and newlines dropped, `\\` read as `/`, the query and fragment dropped, the host
    read by `_url_host` (a drive letter where the host goes taken as the path's first
    segment instead), and `.` and `..` segments, escaped ones too, resolved (never above
    a drive letter). Then, as Node does: percent escapes decoded as UTF-8; on Windows a
    host makes a share (`\\\\host\\path`) and no host needs a drive letter (`/C:/x` is
    `C:\\x`); elsewhere the path as it is. Raises `ValueError` where Node refuses: a host
    elsewhere than Windows, an escaped `/` (on Windows also `\\`), a bad escape or one
    that isn't UTF-8, a host a URL can't hold, and on Windows a path with no drive; where
    `_url_host` can't spell the host as Node does; and where Nodes differ: a `..` after a
    first segment led by a drive letter that runs on (`C:a/..`: Node 22 keeps `C:a`,
    Node 26 takes it away).
    """
    from urllib.parse import unquote

    text = url.strip(_URL_ENDS).replace("\t", "").replace("\n", "").replace("\r", "")
    rest = text[len("file://"):].replace("\\", "/")
    for mark in "?#":
        rest = rest.split(mark, 1)[0]
    host, slash, rest = rest.partition("/")
    if re.fullmatch(_URL_DRIVE, host):
        host, rest = "", host + slash + rest
    else:
        host = _url_host(host, windows=windows)
    segments: list[str] = []
    parts = rest.split("/")
    for position, part in enumerate(parts):
        at_end = position == len(parts) - 1
        if part.lower() in _URL_UP:
            if len(segments) == 1 and re.match(_URL_DRIVE_LED, segments[0]) \
                    and segments[0][2:]:
                raise ValueError(_URL_DRIVE_LED_UP)
            if segments and not (len(segments) == 1 and segments[0][1:] == ":"
                                 and re.fullmatch(_URL_DRIVE, segments[0])):
                segments.pop()
            if at_end:
                segments.append("")
        elif part.lower() in _URL_HERE:
            if at_end:
                segments.append("")
        else:
            if not segments and re.fullmatch(_URL_DRIVE, part):
                part = part[0] + ":"
            segments.append(part)
    path = "/" + "/".join(segments)
    escaped = ("%2f", "%5c") if windows else ("%2f",)
    if any(mark in path.lower() for mark in escaped):
        raise ValueError("a file URL's path must not hold an escaped separator")
    if windows:
        path = path.replace("/", "\\")
    if re.search(r"%(?![0-9a-fA-F]{2})", path):
        raise ValueError("a file URL's path holds a bad percent escape")
    try:
        path = unquote(path, errors="strict")
    except UnicodeDecodeError:
        raise ValueError("a file URL's path holds an escape that isn't UTF-8") from None
    if not windows:
        return path
    if host:
        return "\\\\" + host + path
    if not (len(path) > 2 and path[1].isascii() and path[1].isalpha() and path[2] == ":"):
        raise ValueError("a file URL's path must be absolute, with a drive")
    return path[1:]


def _url_host(given: str, *, windows: bool) -> str:
    """A `file:` URL's host as Node reads it, `""` for none: percent escapes decoded as
    UTF-8, an international name mapped as IDNA maps it (so `localhost` in fullwidth letters,
    or with a soft hyphen in it, is `localhost`), lower case, and `localhost` read as none.

    Raises `ValueError` where Node refuses the URL (a bad escape, a character a host
    can't hold, a name IDNA can't map, any host but `localhost` elsewhere than Windows),
    and on Windows where Node's spelling of the share's host isn't repeated here: an
    IPv6 address, an international name (`xn--` too) and a numeric host other than a
    plain dotted IPv4 address, which Node rewrites."""
    from urllib.parse import unquote_to_bytes

    if not given:
        return ""
    if given.startswith("["):
        raise ValueError("a file URL's IPv6 host isn't read here")
    try:
        decoded = unquote_to_bytes(given).decode("utf-8")
        international = not decoded.isascii()
        host = (decoded.encode("idna").decode("ascii") if international
                else decoded).lower()
    except UnicodeError:
        raise ValueError("a file URL's host isn't a name a URL can hold") from None
    if not host or not _URL_HOST_REFUSED.isdisjoint(host):
        raise ValueError("a file URL's host holds a character a URL can't")
    if host == "localhost":
        return ""
    if not windows:
        raise ValueError("a file URL's host must be localhost or empty here")
    labels = host.split(".")
    last = labels[-2] if len(labels) > 1 and not labels[-1] else labels[-1]
    numeric = last.isdigit() or bool(re.fullmatch(r"0x[0-9a-f]*", last))
    if international or any(label.startswith("xn--") for label in labels) \
            or (numeric and not re.fullmatch(_URL_IPV4, host)):
        raise ValueError("a file URL's host is one Node rewrites, which isn't read here")
    return host


def _home(env: Mapping[str, str], *, windows: bool | None = None) -> str | None:
    if _WINDOWS if windows is None else windows:
        if profile := env.get("USERPROFILE"):
            return profile
        if home_dir := env.get("HOMEPATH"):
            return (env.get("HOMEDRIVE") or "") + home_dir
        try:
            from . import _win

            return _win.known_folder("profile")
        except OSError:
            return None
    if given := env.get("HOME"):
        return given
    return None if _WINDOWS else _account_home()


def _account_home() -> str | None:
    """This account's home in the user database, or None when it has no entry there
    (an arbitrary uid in a container). POSIX only."""
    import pwd

    try:
        return pwd.getpwuid(os.getuid()).pw_dir or None
    except KeyError:
        return None


def windows_dirs(env: Mapping[str, str] | None = None) -> tuple[str, str]:
    """The user's roaming and local application data folders (Windows only), placed by
    `env` alone.

    Each is its override variable, `WIN_PD_OVERRIDE_APPDATA` or
    `WIN_PD_OVERRIDE_LOCAL_APPDATA`, when that is set and not blank (read as platformdirs
    reads it: stripped, a blank value unset), else the folder the shell gives for this
    user. `APPDATA` and `LOCALAPPDATA` are never read. Raises `OSError` when the shell
    gives none.
    """
    effective_env = _env(env)
    result_dirs = []
    for name, variable in (("roaming", "WIN_PD_OVERRIDE_APPDATA"),
                           ("local", "WIN_PD_OVERRIDE_LOCAL_APPDATA")):
        if override := (effective_env.get(variable) or "").strip():
            result_dirs.append(override)
        else:
            from . import _win

            result_dirs.append(_win.known_folder(name))
    return result_dirs[0], result_dirs[1]


def which(name: str, env: Mapping[str, str] | None = None) -> str | None:
    """Where `name` is found on the `PATH` that `env` gives (`os.environ` without one), or
    None: `shutil.which` with that mapping's `PATH`.

    On Linux and macOS a mapping without `PATH` searches the system's default path, as
    `shutil.which` does; an empty `PATH` finds nothing. On Windows the extensions tried are
    the mapping's `PATHEXT` (else Windows' default list), and only the folders on the
    mapping's `PATH` are searched: not the working directory, which is no part of an
    environment, and nothing when the mapping has no `PATH`.
    """
    effective_env = _env(env)
    search = effective_env.get("PATH")
    if _WINDOWS:
        return _which_windows(name, search or "", effective_env.get("PATHEXT"))
    import shutil

    if search is None:
        try:
            search = os.confstr("CS_PATH") or os.defpath
        except (AttributeError, ValueError):
            search = os.defpath
    return shutil.which(name, path=search)


#: The extensions Windows tries when `PATHEXT` is unset.
_WINDOWS_PATHEXT = ".COM;.EXE;.BAT;.CMD;.VBS;.JS;.WS;.MSC"


def _which_windows(name: str, search: str, pathext: str | None) -> str | None:
    extensions = [e for e in (pathext or _WINDOWS_PATHEXT).split(";") if e]
    if any(name.lower().endswith(e.lower()) for e in extensions):
        names = [name]
    else:
        names = [name + e for e in extensions]

    def found(path: str) -> bool:
        return os.path.isfile(path) and os.access(path, os.X_OK)

    if os.path.dirname(name):
        return next((n for n in names if found(n)), None)
    for search_dir in search.split(";"):
        search_dir = search_dir.strip().strip('"')
        if not search_dir:
            continue
        for candidate in names:
            path = os.path.join(search_dir, candidate)
            if found(path):
                return path
    return None


# -- the anchor ---------------------------------------------------------------------------

#: The variable only test kits set: it stands in for the account's own folder, so a test
#: reads and writes its own anchor and never the real account's.
ANCHOR_HOME_ENV = "MOXI_ANCHOR_HOME"

#: The core's record of the environment the user's terminal ran with, in the anchor.
TERMINAL_RECORD = "terminal.json"


class NoAnchor(LookupError):
    """The account's folder can't be placed, so there is no anchor.

    `cause` says why, in words for a line ("the account has no entry in the user database
    (uid 1234)"), and `step` the one step that would place it ("give uid 1234 an entry in
    the user database"). `uid` is the account's uid on POSIX, else None.
    """

    def __init__(self, cause: str, step: str, uid: int | None = None):
        super().__init__(cause)
        self.cause = cause
        self.step = step
        self.uid = uid


def anchor_dir(env: Mapping[str, str] | None = None) -> Path:
    """The core's anchor directory: where the account itself places the core's data
    directory, which no variable a user sets moves.

    On Linux and macOS it is `<home>/.local/share/moxi/moxi` with `<home>` the account's
    home in the user database, never `HOME`. On Windows it is `<Local>\\moxi\\data\\moxi`
    with `<Local>` the local application data folder the shell gives, never
    `LOCALAPPDATA` or `WIN_PD_OVERRIDE_LOCAL_APPDATA`. `MOXI_ANCHOR_HOME`, read from `env`
    (`os.environ` without one), stands in for `<home>` or `<Local>`; only test kits set it.

    Raises `NoAnchor` when the account's folder can't be placed: a uid with no entry in
    the user database, or no local folder from the shell. It never falls back to `HOME`.
    A `MOXI_ANCHOR_HOME` that isn't a full path raises `NoAnchor` too.
    """
    _arm()
    effective_env = _env(env)
    if given := effective_env.get(ANCHOR_HOME_ENV):
        if not os.path.isabs(given):
            raise NoAnchor(f"{ANCHOR_HOME_ENV} is {given!r}, not a full path",
                           f"take {ANCHOR_HOME_ENV} out of this environment")
        base = given
    elif _WINDOWS:
        from . import _win

        try:
            base = _win.known_folder("local")
        except OSError:
            raise NoAnchor("the shell gives no local application data folder",
                           "sign in as a user with a profile") from None
    else:
        uid = os.getuid()
        base = _account_home()
        if base is None:
            raise NoAnchor(f"the account has no entry in the user database (uid {uid})",
                           f"give uid {uid} an entry in the user database", uid)
    return _anchor_under(base)


def _anchor_under(base: str) -> Path:
    if _WINDOWS:
        return Path(base) / names.NAMESPACE / "data" / names.HARNESS
    return Path(base) / ".local" / "share" / names.NAMESPACE / names.HARNESS


def real_terminal_record() -> Path | None:
    """The account's own `terminal.json`, which no variable moves, `MOXI_ANCHOR_HOME`
    included, or None when the account's folder can't be placed. It asks the resolvers the
    write guard kept when it was armed, so a test that patches the account's folder has a
    stand-in here as it has for the guard."""
    _arm()
    from . import _guard

    try:
        base = _guard.SHELL_FN("local") if _WINDOWS else _guard.ACCOUNT_HOME_FN()
    except OSError:
        return None
    return None if base is None else _anchor_under(base) / TERMINAL_RECORD


def terminal_record(env: Mapping[str, str] | None = None) -> Path:
    """The file of the core's record of the terminal's environment, `terminal.json` in
    `anchor_dir(env)`. Raises `NoAnchor` as `anchor_dir` does."""
    return anchor_dir(env) / TERMINAL_RECORD


# -- the write guard ----------------------------------------------------------------------

#: The real places a process whose environment is the operator's hands down to every
#: process it starts: a JSON array of objects, each a resolved `path`, the place's `name`,
#: `why` it is real, its `group` (`moxi`, `harness` or `units`, or `own` for a place of
#: the run's own that no real place guards) and, for a Moxi root, its `kind`. The core
#: sets it; nothing else should.
REAL_PLACES_ENV = "MOXI_REAL_PLACES"

#: The variables pytest sets for a run, each a run signal while it is set.
_RUN_VARIABLES = ("PYTEST_CURRENT_TEST", "PYTEST_VERSION")


class UnfencedTest(RuntimeError):
    """A write the core's write guard refused: it would have landed in a real place while
    a pytest run is active (module doc, The write guard). Nothing was written.

    `call` and `path` are the call and the path it would have written, `place` names the
    real place, `why` says why it is real, and `signal` is the run signal, from
    `running_under_pytest`. A CLI that renders it exits 1."""

    def __init__(self, message: str, *, call: str = "", path: str = "", place: str = "",
                 why: str = "", signal: str = ""):
        super().__init__(message)
        self.call = call
        self.path = path
        self.place = place
        self.why = why
        self.signal = signal


def running_under_pytest(env: Mapping[str, str] | None = None) -> str | None:
    """Why a pytest run is active in this process, in words, or None when none is.

    A run is active when `PYTEST_CURRENT_TEST` or `PYTEST_VERSION` is set in `env`
    (`os.environ` without one), when `MOXI_TEST_RUN_PID` there names a live process whose
    command line is a pytest run (read as the core's agent test reads it), or when a frame
    of pytest's entry function or session wrapper is on any thread's stack. An imported
    pytest alone is no run.
    """
    effective_env = _env(env)
    for name in _RUN_VARIABLES:
        if name in effective_env:
            return f"{name} is set"
    if (value := effective_env.get(_mark.TEST_RUN_PID_ENV)) is not None:
        from . import _guard

        if (pid := _guard.pytest_run_named(value)) is not None:
            return f"{_mark.TEST_RUN_PID_ENV} names the pytest run {pid}"
    if _mark.pytest_frame():
        return "pytest's session is running"
    return None


def publish_real_places() -> str | None:
    """Publish this process's real set into its environment, at arm time.

    The test fence calls this when a fenced run arms, before any test, worker or
    child starts, so every process of the run inherits `MOXI_REAL_PLACES` from
    its start through any environment copy. It resolves the set from the clean
    original snapshot with the core's resolvers; a snapshot a test could have
    chosen retains the set it was handed and publishes nothing of its own.
    A later arm keeps the set the process first resolved.
    Plain `import moxi` never calls this: it only reads an inherited value, and
    a process outside a fenced run resolves its set lazily from its own
    first-import snapshot at the first judged write. Returns the published or
    handed value, or None when this process publishes nothing.
    """
    from . import _guard

    return _guard.publish_real_places()


def register_fence(is_active: Callable[[], object]) -> None:
    """Have the core's write guard stand aside while a test fence is active in this
    process: `is_active()`, called with no arguments, answers whether one is now.

    One function per process; registering again replaces it. A function that raises, or
    answers anything but `True`, counts as no fence, so the core judges the write itself.
    Only this process's guard reads it, and no child inherits it."""
    from . import _guard

    _guard.FENCE[:] = [is_active]


_ARMED = False


def _arm() -> None:
    """Install the dormant write guard once, so a later run signal is guarded at once."""
    global _ARMED
    if _ARMED:
        return
    _ARMED = True
    from . import _guard
    _guard.install()
    if _WINDOWS:
        from . import _win

        _guard.capture_account_resolvers(_account_home, _win.known_folder)
    else:
        _guard.capture_account_resolvers(_account_home)


__all__ = [
    # keep-sorted start
    "ANCHOR_HOME_ENV",
    "CONFIG_FILE",
    "DEVICE_ENV",
    "DEVICE_ID",
    "HOME_ENV",
    "LOCATORS",
    "Layout",
    "NoAnchor",
    "PYTEST_DEBUG_TEMPROOT_ENV",
    "REAL_PLACES_ENV",
    "SOCKET_MAX",
    "TERMINAL_RECORD",
    "TEST_TREE_MAX_BYTES",
    "UnfencedTest",
    "anchor_dir",
    "claude_home",
    "core",
    "core_lock",
    "device_id",
    "device_label",
    "home",
    "link_target",
    "pi_agent_dir",
    "pi_path",
    "publish_real_places",
    "python",
    "real_terminal_record",
    "register_fence",
    "running_under_pytest",
    "script",
    "socket_path",
    "terminal_record",
    "uname",
    "which",
    "windows_dirs",
    # keep-sorted end
]

_arm()
