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
whatever `%APPDATA%` and `%LOCALAPPDATA%` say. Only config roams: data holds machine paths
and SQLite files that must not follow a profile to another machine.

`~` in a default is the home folder the environment gives (`home(env)`): `HOME` on Linux
and macOS, else the user database's entry for this account; on Windows `USERPROFILE`, else
`HOMEDRIVE` and `HOMEPATH`, else the shell's profile folder. An empty variable reads as
unset here too.

`claude_home(env)` is Claude Code's own folder, `$CLAUDE_CONFIG_DIR` else `~/.claude`,
with a leading `~` in the variable read as that same home folder.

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
machine and the host name through it.

`link_target(path)` is the target a link or junction holds, spelled as this system spells
a path (on Windows without the `\\\\?\\` prefix and with `\\` for `/`). Moxi's code reads
a link's target through it wherever it compares one.

This module is imported on hook paths, so it imports nothing heavy at module level.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

from . import names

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

# Where a socket path too long for its runtime directory goes instead, as
# `<_SHORT_ROOT>/moxi-<uid>/`: `/tmp`, not `$TMPDIR`, which on macOS is long itself.
_SHORT_ROOT = "/tmp"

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
        effective_env = _env(env)
        if per_root := self._own(effective_env, "RUNTIME_DIR" if kind == "runtime"
                                 else f"{kind.upper()}_HOME"):
            return Path(per_root)
        if home := self._own(effective_env, "HOME") or effective_env.get(HOME_ENV):
            return Path(home) / kind
        if _WINDOWS:
            roaming, local = _windows_dirs(effective_env)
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
    `OSError`.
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
    try:
        text = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    return text or None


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
    then make no query. `platform.win32_ver()` and `platform.platform()` still do. Moxi's
    own code reads those six through this first.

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
                env: Mapping[str, str] | None = None) -> str:
    """The path of module `module`'s Unix socket `name`, under `SOCKET_MAX` bytes.

    `<runtime_dir>/<name>.sock` when that is short enough, else `/tmp/moxi-<uid>/<h>.sock`
    with `h` the first 16 hex digits of the long path's SHA-256; `/tmp/moxi-<uid>` is made
    private and refused when another user owns it. The hash is of the long path resolved
    from `env`. Not `$TMPDIR`, which on macOS is long itself. The runtime directory is not
    created here. `socket_path(module, "page")` is a page server's socket. Windows has no
    such sockets (its endpoints are named pipes), so there it raises
    `NotImplementedError`.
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

    from . import files

    short = files.private_dir(os.path.join(_SHORT_ROOT, f"moxi-{os.getuid()}"))
    return os.path.join(short, f"{hashlib.sha256(encoded).hexdigest()[:16]}.sock")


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


def _home(env: Mapping[str, str]) -> str | None:
    if _WINDOWS:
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
    return _account_home()


def _account_home() -> str | None:
    """This account's home in the user database, or None when it has no entry there
    (an arbitrary uid in a container). POSIX only."""
    import pwd

    try:
        return pwd.getpwuid(os.getuid()).pw_dir or None
    except KeyError:
        return None


def _windows_dirs(env: Mapping[str, str] | None = None) -> tuple[str, str]:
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
    if _WINDOWS:
        return Path(base) / names.NAMESPACE / "data" / names.HARNESS
    return Path(base) / ".local" / "share" / names.NAMESPACE / names.HARNESS


def terminal_record(env: Mapping[str, str] | None = None) -> Path:
    """The file of the core's record of the terminal's environment, `terminal.json` in
    `anchor_dir(env)`. Raises `NoAnchor` as `anchor_dir` does."""
    return anchor_dir(env) / TERMINAL_RECORD


__all__ = ["CONFIG_FILE", "LOCATORS", "HOME_ENV", "DEVICE_ENV", "DEVICE_ID", "SOCKET_MAX",
           "ANCHOR_HOME_ENV", "TERMINAL_RECORD", "Layout", "NoAnchor", "core", "core_lock",
           "device_id", "device_label", "socket_path", "script", "python", "home",
           "claude_home", "which", "anchor_dir", "terminal_record", "uname", "link_target"]
