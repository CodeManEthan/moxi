"""The pane cap, and `moxi-slots-shell`, the command a pane tmux makes with no command runs.

Every pane slots makes runs in a job scope of its own when slots' pane figures are on
(`memory.pane_swap_mib` above 0, and `memory.pane_max_mib` its MemoryMax): one agent or
shell and what it starts in place, in the `sessions` group, with no waiter, since tmux
holds the pane. The cap is the core's (`moxi.proc.cap_plan`, `capped_argv`), started by
exec: the pane's command line is `systemd-run --user --scope ... -- <binder> -- argv`,
and each step execs the next, so the pane's pid is the command's own.

- `start`, `respawn` and `run_job` write `launch_argv(...)` into the launch file, so the
  trampoline stays standard-library only and execs `systemd-run`.
- A pane tmux makes with no command (a slot's shell window, a window or pane made by a
  key binding) runs tmux's `default-command`, which `server.conf` sets to
  `moxi-slots-shell`. It runs the command the user's own tmux config set as
  `default-command` (kept as `@moxi_user_command` before slots sets its own), else the
  pane's shell as a login shell, under the same cap; with the pane figures at 0 it execs
  it plainly.

The rule for a cap that can't be made: nothing starts, and the reason is said. A launch is
refused before its pane is made (`PaneCapError`); `moxi-slots-shell` prints why in its
pane and exits 1. That covers a cap that is on where no job scope can be made (macOS,
Linux without a user manager), and, with the core's `memory_cap.required` on, a pane
whose figures are 0 with no cap above where it runs, or a pane scope with no MemoryMax.
A `systemd-run` that fails in the pane prints its own words there and starts nothing.

The figures ship at 0: a pane starts as it always has until the user's config sets them.
"""

from __future__ import annotations

import os
import shlex
import shutil
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from moxi.proc import Cap, CapPlan

from .errors import PaneCapError
from .places import MODULE

#: The console script a pane with no command runs.
SCRIPT = "moxi-slots-shell"
#: The tmux option `server.conf` keeps the user's own `default-command` in.
USER_COMMAND = "@moxi_user_command"
#: The setting whose figure above 0 turns the pane cap on: the scope's MemorySwapMax.
SWAP_KEY = "memory.pane_swap_mib"
#: The pane scope's MemoryMax or the Windows slot job's limit; 0 leaves it out.
MAX_KEY = "memory.pane_max_mib"
#: The core's setting that refuses a pane no cap can end.
REQUIRED_KEY = "memory_cap.required"
REQUIRED = f"this machine requires a memory cap ({REQUIRED_KEY})"
#: The variable, besides the module's own locators, that places a config file; the pane
#: has the server's home folder already.
CONFIG_NAMES = ("XDG_CONFIG_HOME",)
PROG = SCRIPT


# -- the cap ---------------------------------------------------------------------------

def _read(module: str, schema, keys: Sequence[str], env: Mapping[str, str] | None,
          config_file: Path) -> dict:
    """The values of `keys` (each a string, int or bool key with no environment override)
    in `module`'s config file `config_file`, against `schema`. A key outside `keys` that
    the file gets wrong is left to that module's own reader to name: `keys` are then read
    from the file alone. Raises `moxi.config.ConfigError` when the file can't be read or
    one of `keys` (or a table holding one) is wrong."""
    import tomllib

    from moxi.config import ConfigError, load

    try:
        settings = load(module, schema, env=env)
    except ConfigError as exc:
        if exc.key is None or any(key == exc.key or key.startswith(f"{exc.key}.")
                                  for key in keys):
            raise
    else:
        return {key: settings[key] for key in keys}
    try:
        with open(config_file, "rb") as fh:
            data = tomllib.load(fh)
    except FileNotFoundError:
        data = {}
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(config_file, None, f"cannot be read ({exc})",
                          "make the file a readable TOML file") from None
    kinds = {"bool": (bool, "a bool"), "int": (int, "an int"), "string": (str, "a string")}
    out = {}
    for key in keys:
        declared = schema.keys[key]
        value = data
        for part in key.split("."):
            value = value.get(part, _UNSET) if isinstance(value, dict) else _UNSET
        if value is _UNSET:
            out[key] = declared.default
            continue
        kind, name = kinds[declared.type]
        if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
            raise ConfigError(config_file, key, f"is not {name}", f"set it to {name}")
        out[key] = value
    return out


_UNSET = object()


def _slots_read(keys: Sequence[str], env: Mapping[str, str] | None) -> dict:
    """`_read` of slots' own config."""
    from moxi.paths import Layout

    from .settings import schema

    return _read(MODULE, schema(), keys, env, Layout(MODULE).config_file(env))


def pane_cap(env: Mapping[str, str] | None = None, *, windows_job: bool = False) -> Cap | None:
    """Read the pane cap from slots' settings. The swap figure turns on a scope.
    With `windows_job`, the memory figure turns on a Windows job limit.
    `env` places the config file (None: this process's).
    Only the two pane figures are read: another key the file gets wrong is the doctor's
    to name. Raises `PaneCapError` on a figure below 0, or a figure or config file that
    can't be read."""
    max_mib, swap_mib = _pane_figures(env)
    return _pane_cap(max_mib, swap_mib, windows_job=windows_job)


def _pane_figures(env: Mapping[str, str] | None) -> tuple[int, int]:
    """Read and validate the configured memory and swap figures, in that order."""
    from moxi.config import ConfigError

    try:
        figures = _slots_read((MAX_KEY, SWAP_KEY), env)
    except ConfigError as exc:
        raise PaneCapError(f"slots' config can't be read, so its pane cap isn't known: "
                           f"{exc}") from None
    for key in (MAX_KEY, SWAP_KEY):
        value = figures[key]
        if value < 0:
            raise PaneCapError(f"{key} is {value}, below 0: set it to 0 or more MiB "
                               f"(moxi config set {MODULE} {key} 0)")
    return figures[MAX_KEY], figures[SWAP_KEY]


def _pane_cap(max_mib: int, swap_mib: int, *, windows_job: bool) -> Cap | None:
    from moxi.proc import Cap

    if (max_mib if windows_job else swap_mib) == 0:
        return None
    return Cap(max_mib or None, swap_mib, group="sessions", kind="job", name="pane", waiter=False)


def _required(env: Mapping[str, str] | None) -> bool:
    """The core's `memory_cap.required`, read alone: another key the core's file gets
    wrong is the core doctor's to name."""
    from moxi.config import ConfigError, Schema
    from moxi.paths import core

    try:
        return _read("moxi", Schema.from_resource("moxi", "settings.toml"), (REQUIRED_KEY,),
                     env, core().config_file(env))[REQUIRED_KEY]
    except ConfigError as exc:
        raise PaneCapError(f"the core's memory cap settings can't be read: {exc}") from None


def windows_pane_cap() -> tuple[Cap | None, bool, int]:
    """The worker's job cap, whether it is required, and the configured swap in MiB."""
    max_mib, swap_mib = _pane_figures(None)
    cap = _pane_cap(max_mib, swap_mib, windows_job=True)
    required = _required(None)
    if cap is None and required:
        raise PaneCapError(f"{REQUIRED}, and slots' pane cap is off with no cap above "
                           f"where the pane runs: set {MAX_KEY} "
                           f"(moxi config set {MODULE} {MAX_KEY} <MiB>)")
    return cap, required, swap_mib


def pane_argv(argv: Sequence[str], env: Mapping[str, str], *,
              above: Callable[[], object], read_env: Mapping[str, str] | None = None
              ) -> list[str]:
    """The command line a pane runs `argv` with: `argv` under the pane cap's capped argv
    while the cap is on, else `argv` itself.

    `env` is the environment the pane's command gets, which `systemd-run` reaches the user
    manager with, so the backend is judged with it; `read_env` places the config files
    (None: this process's). `above` gives the cap that already holds where the pane runs,
    or None; it is asked only when the core's `memory_cap.required` is on and the pane
    figures are 0. Raises `PaneCapError`, naming why and the setting that fixes it, where
    the cap is on and can't be made, or is required and absent."""
    return _pane_command(argv, env, above=above, read_env=read_env)[0]


def _pane_command(argv: Sequence[str], env: Mapping[str, str], *,
                  above: Callable[[], object], read_env: Mapping[str, str] | None = None
                  ) -> tuple[list[str], CapPlan | None]:
    """The pane command and the cap plan it uses, if any."""
    from moxi.proc import cap_plan, capped_argv

    cap = pane_cap(read_env)
    required = _required(read_env)
    if cap is None:
        if required and above() is None:
            raise PaneCapError(f"{REQUIRED}, and slots' pane cap is off with no cap above "
                               f"where the pane runs: set {SWAP_KEY} and {MAX_KEY} "
                               f"(moxi config set {MODULE} {SWAP_KEY} <MiB>)")
        return list(argv), None
    if required and cap.max_mib is None:
        raise PaneCapError(f"{REQUIRED}, and a pane scope with no MemoryMax can't end what "
                           f"runs in it: set {MAX_KEY} (moxi config set {MODULE} {MAX_KEY} "
                           "<MiB>)")
    plan = cap_plan(cap, env=env)
    if plan.backend != "scope":
        why = plan.why if plan.backend is None else (
            f"its {plan.backend} backend makes no pane cap: {plan.why}")
        lead = (f"{REQUIRED} and has" if required
                else f"slots' pane cap is on ({SWAP_KEY}), and this machine has")
        raise PaneCapError(f"{lead} {why}")
    out = capped_argv(plan, argv)
    # Named by its path, as the plan found it, so the trampoline needs no PATH for it.
    found = shutil.which(out[0], path=env.get("PATH"))
    if found is not None:
        out[0] = found
    return out, plan


#: Where the kernel's cgroup tree is mounted, and a process's own cgroup file; tests
#: replace them.
CGROUP_ROOT = Path("/sys/fs/cgroup")
PROC = Path("/proc")


def server_cap(pid: int | None) -> str | None:
    """The cgroup whose `memory.max` holds the panes of the tmux server `pid`: the nearest
    of its cgroup's ancestors with a figure, its own cgroup left out (tmux puts each pane
    in a scope of its own beside it, in its slice); None where none has one, or the tree
    can't be read (every system but Linux)."""
    if pid is None:
        return None
    try:
        lines = (PROC / str(pid) / "cgroup").read_text().splitlines()
    except OSError:
        return None
    own = next((line[3:].strip() for line in lines if line.startswith("0::")), None)
    if not own:
        return None
    here = (CGROUP_ROOT / own.lstrip("/")).parent
    while here != CGROUP_ROOT and CGROUP_ROOT in here.parents:
        try:
            figure = (here / "memory.max").read_text().strip()
        except OSError:
            figure = "max"
        if figure.isdigit():
            return "/" + here.relative_to(CGROUP_ROOT).as_posix()
        here = here.parent
    return None


def launch_argv(argv: Sequence[str], env: Mapping[str, str], cwd: str, *,
                server_pid: int | None) -> list[str]:
    """The argv a launch's file holds: `pane_argv` for a pane of the tmux server
    `server_pid` (`server_cap` says what caps its panes). An `argv[0]` that names no
    program on the launch's PATH (or, holding a `/`, from `cwd`) is left alone: nothing
    runs either way, and the trampoline says why. Raises `PaneCapError`."""
    return launch_command(argv, env, cwd, server_pid=server_pid)[0]


def launch_command(argv: Sequence[str], env: Mapping[str, str], cwd: str, *,
                   server_pid: int | None) -> tuple[list[str], CapPlan | None]:
    """The launch's argv and the plan for its pane scope, if any."""
    from .trampoline import resolve

    program = argv[0]
    if resolve(os.path.join(cwd, program) if "/" in program else program, env) is None:
        return list(argv), None
    return _pane_command(argv, env, above=lambda: server_cap(server_pid))


# -- server.conf's default-command -----------------------------------------------------

def read_names() -> tuple[str, ...]:
    """The variables that place slots' and the core's config files, which the server
    gives `moxi-slots-shell` on its command line: a pane's environment holds only what
    the server keeps (`server.KEEP`), and nothing of these reaches the user's shell."""
    from moxi.paths import Layout

    return tuple(sorted({*Layout(MODULE).locators(), *CONFIG_NAMES}))


def command(script: str, env: Mapping[str, str]) -> str:
    """tmux's `default-command`: exec `script` with `NAME=VALUE` for each of `read_names`
    that `env` (the server's) sets, quoted for the shell tmux runs it with."""
    pairs = [f"{name}={env[name]}" for name in read_names() if env.get(name)]
    return " ".join(["exec", *(shlex.quote(word) for word in [script, *pairs])])


def is_command(value: str, script: str) -> bool:
    """Whether a `default-command` is `command`'s, execing `script`."""
    try:
        words = shlex.split(value)
    except ValueError:
        return False
    return words[:2] == ["exec", script]


def user_command(read_env: Mapping[str, str], pane_env: Mapping[str, str]) -> str:
    """The user's own `default-command`, which `server.conf` kept as `@moxi_user_command`
    on the server this pane is on (`TMUX`); empty when none was set, it can't be read, or
    it is slots' own."""
    from moxi.config import ConfigError

    from . import tmux
    from .errors import SlotsError

    socket = pane_env.get("TMUX", "").split(",")[0]
    try:
        path = _slots_read(("tmux",), read_env)["tmux"]
    except ConfigError:
        return ""
    if not (socket and os.path.isabs(path)):
        return ""
    try:
        result = tmux.attempt("show-options", "-gqv", USER_COMMAND, path=path,
                              socket=socket)
    except SlotsError:
        return ""
    value = result.out.strip() if result.ok else ""
    return "" if SCRIPT in value else value


# -- moxi-slots-shell ------------------------------------------------------------------

def _say(words: str) -> None:
    try:
        print(f"{PROG}: {words}", file=sys.stderr, flush=True)
    except OSError:
        pass


def shell_argv(user: str, pane_env: Mapping[str, str]) -> list[str]:
    """What the pane runs, as tmux would run it: the user's `default-command` through the
    pane's shell, else that shell as a login shell. tmux sets `SHELL` in a pane to its
    `default-shell`."""
    shell = pane_env.get("SHELL") or "/bin/sh"
    return [shell, "-c", user] if user else [shell, "-l"]


def main(argv: list[str] | None = None) -> int:
    """`moxi-slots-shell [NAME=VALUE ...]`: exec the pane's shell, under the pane cap when
    it is on. Each `NAME=VALUE` places a config file; none reaches the shell."""
    from moxi.proc import capped_here

    args = sys.argv[1:] if argv is None else argv
    pairs = dict(arg.partition("=")[::2] for arg in args)
    if any("=" not in arg or not arg.partition("=")[0] for arg in args):
        _say("usage: moxi-slots-shell [NAME=VALUE ...] (tmux runs it; it is not run by "
             "hand)")
        return 2
    pane_env = dict(os.environ)
    read_env = {**pane_env, **pairs}
    target = shell_argv(user_command(read_env, pane_env), pane_env)
    try:
        run = pane_argv(target, pane_env, above=capped_here, read_env=read_env)
    except PaneCapError as exc:
        _say(f"nothing started: {exc}")
        return 1
    try:
        os.execvp(run[0], run)
    except OSError as exc:
        _say(f"nothing started: {run[0]}: {exc.strerror}")
        return 127
    return 127  # not reached


if __name__ == "__main__":
    sys.exit(main())


__all__ = ["SCRIPT", "USER_COMMAND", "SWAP_KEY", "MAX_KEY", "REQUIRED_KEY", "pane_cap",
           "pane_argv", "server_cap", "launch_argv", "read_names", "command", "is_command",
           "user_command", "shell_argv", "main"]
