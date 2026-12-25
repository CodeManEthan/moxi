"""The lazy half of the core's write guard: resolve real places and judge writes."""

from __future__ import annotations

import json
import os
import re
import sys
import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from . import _guard, _mark, paths, writes

#: The groups a place belongs to: Moxi's own places refuse any writer; a harness home or
#: a unit folder refuses only a write made with Moxi code on the thread's stack. A place
#: of the run's own (its checkout and that checkout's environment) refuses nothing: a
#: real place that holds it guards nothing inside it.
MOXI, HARNESS, UNITS, OWN = "moxi", "harness", "units", "own"
GROUPS = (MOXI, HARNESS, UNITS, OWN)

#: The entry that makes a folder a checkout: git's folder, or the file a linked worktree
#: keeps in its place.
CHECKOUT_MARK = ".git"

#: The root kinds of a Moxi layout.
KINDS = ("data", "state", "cache", "config", "runtime")

#: Where logind keeps an account's runtime folder on Linux, by uid.
LOGIND_RUNTIME = "/run/user/{uid}"

# A module's locator variable: `MOXI_<M>_<suffix>` for each suffix in `paths.LOCATORS`.
_LOCATOR = re.compile(r"MOXI_([A-Z0-9]+)_(" + "|".join(paths.LOCATORS) + r")")
# Locator-shaped names that are not a module's.
_NOT_MODULES = frozenset({"ANCHOR", "TEST"})
# Calls on a folder the guard lets through: making one, and its mode, owner and times.
_DIR_CALLS = frozenset({"os.mkdir", "tempfile.mkdtemp"})
_DIR_ATTRS = frozenset({"os.chmod", "os.chown", "os.utime"})
# Module names that are Moxi code on a stack.
_MOXI_CODE = ("moxi.", "moxi_")
_CASELESS = paths._WINDOWS or sys.platform == "darwin"


@dataclass(frozen=True)
class Place:
    """One real place: its resolved `path`, its `name` for a line, `why` it is real, its
    `group`, and for a Moxi root its `kind`. `variable` is the variable in a clean
    snapshot that placed it, or None; it is not handed down."""

    path: str
    name: str
    why: str
    group: str = MOXI
    kind: str = ""
    variable: str | None = None

    def as_dict(self) -> dict[str, str]:
        found = {"path": self.path, "name": self.name, "why": self.why,
                 "group": self.group}
        if self.kind:
            found["kind"] = self.kind
        return found


# -- the inputs ----------------------------------------------------------------------------

def account_env() -> dict[str, str] | None:
    """The account's inputs as a mapping the resolvers read: on Linux and macOS `HOME` at
    the account's home in the user database and, on Linux, `XDG_RUNTIME_DIR` at logind's
    folder when there is one; on Windows no variable, so each resolver takes the shell's
    folders. None when the account has no home in the user database."""
    if paths._WINDOWS:
        return {}
    home = paths._account_home()
    if home is None:
        return None
    env = {"HOME": home}
    if sys.platform.startswith("linux"):
        runtime = LOGIND_RUNTIME.format(uid=os.getuid())
        if os.path.isdir(runtime):
            env["XDG_RUNTIME_DIR"] = runtime
    return env


def pytest_run_named(value: str | None) -> int | None:
    """The pid `value` names when it is a live pytest run (`moxi.terminal._walk`), else
    None; a reader that fails reads as None."""
    if value is None:
        return None
    try:
        from .terminal import _walk

        return _walk.pytest_run_named(value)
    except Exception:  # noqa: BLE001 -- no process reader here (an unknown system)
        return None


def chosen_by_test(snapshot: Mapping[str, str], *, frame_at_start: bool,
                   own_pid: int | None = None) -> str | None:
    """Why a test could have chosen the environment `snapshot`, kept at the core's first
    import, or None when it is the operator's (clean). `frame_at_start` says whether a
    pytest entry or session frame was on the stack then."""
    if "PYTEST_CURRENT_TEST" in snapshot:
        return "PYTEST_CURRENT_TEST was set"
    own_pid = os.getpid() if own_pid is None else own_pid
    pid = pytest_run_named(snapshot.get(_mark.TEST_RUN_PID_ENV))
    if pid is not None and pid != own_pid:
        return f"{_mark.TEST_RUN_PID_ENV} named the pytest run {pid}"
    if "PYTEST_VERSION" in snapshot and not frame_at_start:
        return "PYTEST_VERSION was set by a run this process isn't running"
    return None


# -- the resolvers ---------------------------------------------------------------------

_ACCOUNT_WHY = ("the folder the shell gives this account" if paths._WINDOWS
                else "the account's home in the user database")
_LOGIND_WHY = "logind's runtime folder for this account"


def _seen(variable: str) -> str:
    return f"{variable} as this run's first process saw it"


def _home_variable(env: Mapping[str, str]) -> str | None:
    """The variable that places the home in `env`, or None (the account's own)."""
    if paths._WINDOWS:
        if env.get("USERPROFILE"):
            return "USERPROFILE"
        return "HOMEDRIVE and HOMEPATH" if env.get("HOMEPATH") else None
    return "HOME" if env.get("HOME") else None


def _root_variable(layout: paths.Layout, kind: str, env: Mapping[str, str]) -> str | None:
    """The variable that decides root `kind` of `layout` in `env`, in `Layout._root`'s
    order, or None when the account's own default does."""
    prefix = layout.prefix
    if prefix:
        own = f"{prefix}{'RUNTIME_DIR' if kind == 'runtime' else kind.upper() + '_HOME'}"
        if env.get(own):
            return own
        if env.get(f"{prefix}HOME"):
            return f"{prefix}HOME"
    if env.get(paths.HOME_ENV):
        return paths.HOME_ENV
    if paths._WINDOWS:
        variable = ("WIN_PD_OVERRIDE_APPDATA" if kind == "config"
                    else "WIN_PD_OVERRIDE_LOCAL_APPDATA")
        return variable if (env.get(variable) or "").strip() else None
    if kind == "runtime":
        if env.get("XDG_RUNTIME_DIR"):
            return "XDG_RUNTIME_DIR"
        return _root_variable(layout, "state", env)
    variable = paths._XDG[kind][0]
    return variable if env.get(variable) else _home_variable(env)


def _layouts(env: Mapping[str, str]) -> list[paths.Layout]:
    """The core's layout, and each module's that a locator variable in `env` names."""
    found = [paths.core()]
    for name in sorted(env):
        match = _LOCATOR.fullmatch(name)
        if match is None or match.group(1) in _NOT_MODULES or not env.get(name):
            continue
        try:
            layout = paths.Layout(match.group(1).lower())
        except ValueError:
            continue
        if layout not in found:
            found.append(layout)
    return found


def _under_home(env: Mapping[str, str], *parts: str) -> str:
    return os.path.join(str(paths.home(env)), *parts)


def _config_home(env: Mapping[str, str]) -> str:
    return env.get("XDG_CONFIG_HOME") or _under_home(env, ".config")


def _shipped_row(name: str) -> dict:
    """The core's shipped harness row `name`, which reads no config."""
    from ._harness_rows import ROWS

    return next(row for row in ROWS if row["name"] == name)


def _resolvers(env: Mapping[str, str]) -> Iterable[tuple[Callable[[], object], str, str,
                                                         Callable[[], str | None]]]:
    """Each harness home and unit folder resolver for `env`: the call that gives its
    path, its name, its group, and the variable that places it."""
    home_variable = _home_variable(env)
    yield (lambda: paths.claude_home(env), "Claude Code's folder", HARNESS,
           lambda: "CLAUDE_CONFIG_DIR" if env.get("CLAUDE_CONFIG_DIR") else home_variable)
    yield (lambda: _under_home(env, ".claude.json"), "Claude Code's .claude.json",
           HARNESS, lambda: home_variable)
    yield (lambda: paths._expanduser(env["CODEX_HOME"], env) if env.get("CODEX_HOME")
           else _under_home(env, ".codex"), "Codex's home", HARNESS,
           lambda: "CODEX_HOME" if env.get("CODEX_HOME") else home_variable)
    if env.get("OPENCODE_CONFIG_DIR"):
        yield (lambda: paths._expanduser(env["OPENCODE_CONFIG_DIR"], env),
               "OpenCode's config folder", HARNESS, lambda: "OPENCODE_CONFIG_DIR")
    yield (lambda: os.path.join(_config_home(env), "opencode"), "OpenCode's config folder",
           HARNESS, lambda: "XDG_CONFIG_HOME" if env.get("XDG_CONFIG_HOME")
           else home_variable)
    pi = _shipped_row("pi")
    yield (lambda: paths.pi_agent_dir(env), "Pi's agent folder", HARNESS,
           lambda: pi["own_dir_env"] if env.get(pi["own_dir_env"]) else home_variable)
    yield (lambda: os.path.join(_config_home(env), "muse"), "Muse's config folder",
           HARNESS, lambda: "XDG_CONFIG_HOME" if env.get("XDG_CONFIG_HOME")
           else home_variable)
    yield (lambda: _under_home(env, ".gemini", "config"), "Antigravity's config folder",
           HARNESS, lambda: home_variable)
    if not paths._WINDOWS:
        yield (lambda: os.path.join(_config_home(env), "systemd", "user"),
               "the systemd user unit folder", UNITS,
               lambda: "XDG_CONFIG_HOME" if env.get("XDG_CONFIG_HOME") else home_variable)
        yield (lambda: _under_home(env, "Library", "LaunchAgents"),
               "the launchd agents folder", UNITS, lambda: home_variable)


def resolved(path: object) -> str | None:
    """`path` as a place keeps it: its real path, a place that doesn't exist yet resolved
    through its nearest existing parent; None when it is relative, which depends on the
    working directory and names no place."""
    text = os.fspath(path)  # type: ignore[arg-type]
    if not text or not os.path.isabs(text):
        return None
    return writes.plain(os.path.realpath(text))


def places_of(env: Mapping[str, str], *, account: bool) -> list[Place]:
    """What Moxi's resolvers give from the mapping `env`: Moxi's roots, the anchor, the
    harness homes, the home of each account the core setting `accounts` in `env`'s config
    lists, and the unit folders. `account` says `env` holds the account's inputs;
    else it is a clean snapshot, whose places say the variable that placed them. Never
    raises: a resolver that can't place its folder gives no place."""
    found: list[Place] = []

    def add(get: Callable[[], object], name: str, group: str, kind: str,
            variable: Callable[[], str | None]) -> None:
        try:
            path = resolved(get())
            placed_by = None if account else variable()
        except (LookupError, OSError, ValueError, TypeError):
            return
        if path is None:
            return
        if account:
            why = (_LOGIND_WHY if kind == "runtime" and env.get("XDG_RUNTIME_DIR")
                   else _ACCOUNT_WHY)
        else:
            why = _seen(placed_by) if placed_by else _ACCOUNT_WHY
        found.append(Place(path, name, why, group, kind, placed_by))

    for layout in _layouts(env):
        for kind in KINDS:
            add(lambda layout=layout, kind=kind: layout._root(kind, env),
                f"Moxi's {kind} folder", MOXI, kind,
                lambda layout=layout, kind=kind: _root_variable(layout, kind, env))
    if account or env.get(paths.ANCHOR_HOME_ENV):
        anchor_env = {} if account else env
        add(lambda: paths.anchor_dir(anchor_env), "the core's anchor", MOXI, "",
            lambda: paths.ANCHOR_HOME_ENV)
    for get, name, group, variable in _resolvers(env):
        add(get, name, group, "", variable)
    for path, name in _listed_homes(env):
        found.append(Place(path, name, _LISTED_WHY, HARNESS))
    return found


_LISTED_WHY = "an account the core setting accounts lists"


def _listed_homes(env: Mapping[str, str]) -> list[tuple[str, str]]:
    """Each configured account's home (`moxi.accounts.configured`) read from `env`'s core
    config, resolved, with its name for a line. None when the config can't be read or
    the setting is refused: never raises."""
    try:
        from . import accounts, harnesses

        listed = accounts.configured(env)
        names = harnesses.built_in()
    except Exception:  # noqa: BLE001 -- building the set never raises
        return []
    found = []
    for account in listed:
        if account.home_dir is None:
            continue
        path = resolved(account.home_dir)
        facts = names.get(account.harness)
        shown = facts.display_name if facts is not None else account.harness
        if path is not None:
            found.append((path, f"{shown}'s account {account.id}"))
    return found


def checkout_of(start: str | None) -> str | None:
    """The checkout that holds the folder `start`: the nearest folder at or above it,
    resolved, that holds a `.git` entry (`CHECKOUT_MARK`). None when `start` is None or
    relative, or no folder above it is one."""
    looked_dir = resolved(start) if start else None
    while looked_dir is not None:
        if os.path.lexists(os.path.join(looked_dir, CHECKOUT_MARK)):
            return looked_dir
        parent = os.path.dirname(looked_dir)
        looked_dir = parent if parent != looked_dir else None
    return None


def own_places(start: str | None, prefix: str | None) -> list[Place]:
    """The run's own places: the checkout that holds the folder it started in, `start`,
    and its environment `prefix` when that is inside the checkout. None of them when no
    checkout holds `start`."""
    checkout = checkout_of(start)
    if checkout is None:
        return []
    found = [Place(checkout, "the run's checkout", "the checkout this run started in",
                   OWN)]
    env_dir = resolved(prefix) if prefix else None
    if env_dir is not None and env_dir != checkout and _within(env_dir, checkout):
        found.append(Place(env_dir, "the run's environment",
                           "the environment of the checkout this run started in", OWN))
    return found


def read_handed(value: str | None) -> list[Place] | None:
    """The places a `MOXI_REAL_PLACES` value holds, or None when there is none or it
    can't be read."""
    if not value:
        return None
    try:
        data = json.loads(value)
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    found = []
    for item in data:
        if not isinstance(item, dict):
            return None
        path, name, why = item.get("path"), item.get("name"), item.get("why")
        group, kind = item.get("group", MOXI), item.get("kind", "")
        if not all(isinstance(v, str) for v in (path, name, why, group, kind)) \
                or group not in GROUPS or not os.path.isabs(path):
            return None
        found.append(Place(path, name, why, group, kind))
    return found


def real_places(snapshot: Mapping[str, str], *, clean: bool,
                account: Mapping[str, str] | None,
                handed: str | None = None) -> list[Place]:
    """The real set of a process: the account's places (from `account`, None for an
    account with none) and, for a `clean` snapshot, the places its own variables give;
    for a snapshot a test could have chosen, the places the `handed` value names
    instead. A place two give is kept once, as the first gives it."""
    found = places_of(account, account=True) if account is not None else []
    if clean:
        found += places_of(snapshot, account=False)
    else:
        found += read_handed(handed) or []
    kept: dict[tuple[str, str, str, str], Place] = {}
    for place in found:
        # Two resolvers may name the same path with different protection. Keep every
        # policy: an overlapping harness or unit place cannot replace a Moxi place.
        kept.setdefault((_key(place.path), place.group, place.kind, place.name), place)
    return list(kept.values())


def _key(path: str) -> str:
    return path.casefold() if _CASELESS else path


def _within(path: str, root: str) -> bool:
    """Whether the resolved `path` is `root` or inside it, compared by whole components
    (without case on Windows and macOS)."""
    key, root_key = _key(path), _key(root)
    sep = "\\" if paths._WINDOWS else os.sep
    return key == root_key or key.startswith(root_key.rstrip(sep) + sep)


def place_of(path: str, places: Iterable[Place]) -> Place | None:
    """The innermost of `places` that holds the resolved `path`, compared by whole
    components (without case on Windows and macOS), or None."""
    best: Place | None = None
    for place in places:
        if _within(path, place.path):
            if best is None or len(place.path) > len(best.path):
                best = place
    return best


def places_for(path: str, places: Iterable[Place]) -> tuple[Place, ...]:
    """Every place that encloses `path`, innermost first."""
    found = [place for place in places if _within(path, place.path)]
    return tuple(sorted(found, key=lambda place: len(place.path), reverse=True))


def guarding(path: str, places: Iterable[Place]) -> tuple[Place, ...]:
    """The real places that guard `path`, innermost first: each that encloses it, but one
    that holds a place of the run's own (`OWN`) holding `path` from outside it. A real
    place inside the run's own place, or at the same path, still guards."""
    enclosing = places_for(path, places)
    own = [place.path for place in enclosing if place.group == OWN]
    return tuple(place for place in enclosing if place.group != OWN
                 and not any(_within(inner, place.path) and _key(inner) != _key(place.path)
                             for inner in own))


# -- the guard ---------------------------------------------------------------------------

@dataclass
class _State:
    places: tuple[Place, ...] = ()
    clean: bool = False
    chosen: str | None = None
    short_dir: str | None = None


STATE = _State()
_LOCAL = threading.local()
_PUBLISHED_KEY: tuple[tuple[str, str], ...] | None = None
_PUBLISHED_VALUE: str | None = None


def _published_key(snapshot: Mapping[str, str]) -> tuple[tuple[str, str], ...]:
    return tuple(sorted(snapshot.items()))


def _published_value(places: Iterable[Place]) -> str:
    return json.dumps([place.as_dict() for place in places])


def _real_places(snapshot: Mapping[str, str], *, clean: bool,
                 handed: str | None = None) -> list[Place]:
    """The real set of a process, resolved through the account resolvers the guard
    was first armed with, so a later patch of them moves no real place. A `clean`
    process adds the places of its own run (`own_places`); a test's process has those
    it was handed."""
    found = _resolved_places(snapshot, clean=clean, handed=handed)
    if clean:
        found += own_places(_mark.start_dir, sys.prefix)
    return found


def _resolved_places(snapshot: Mapping[str, str], *, clean: bool,
                     handed: str | None) -> list[Place]:
    account_home_fn = _guard.ACCOUNT_HOME_FN
    shell_fn = _guard.SHELL_FN
    if account_home_fn is None and shell_fn is None:
        return real_places(snapshot, clean=clean, account=account_env(), handed=handed)
    original_home = paths._account_home
    win_module = None
    original_fn = None
    if shell_fn is not None:
        from . import _win as win_module

        original_fn = win_module.known_folder  # noqa: MX3 -- Windows names these Known Folders
    try:
        if account_home_fn is not None:
            paths._account_home = account_home_fn
        if shell_fn is not None and win_module is not None:
            win_module.known_folder = shell_fn  # noqa: MX3 -- Windows names these Known Folders
        return real_places(snapshot, clean=clean, account=account_env(), handed=handed)
    finally:
        paths._account_home = original_home
        if win_module is not None:
            win_module.known_folder = original_fn  # noqa: MX3 -- Windows names these Known Folders


def initialize(snapshot: Mapping[str, str] | None, *, frame_at_start: bool) -> None:
    """Fix this process's real set from the snapshot taken before the hook was armed."""
    global _PUBLISHED_KEY, _PUBLISHED_VALUE
    snapshot = snapshot if snapshot is not None else dict(os.environ)
    try:
        chosen = chosen_by_test(snapshot, frame_at_start=frame_at_start)
    except Exception:  # noqa: BLE001 -- judged a test's, which hands down nothing
        chosen = "the start environment couldn't be judged"
    try:
        places = _real_places(snapshot, clean=chosen is None,
                              handed=snapshot.get(paths.REAL_PLACES_ENV))
    except Exception:  # noqa: BLE001 -- building the set never raises
        places = []
    STATE.places, STATE.clean, STATE.chosen = tuple(places), chosen is None, chosen
    if not paths._WINDOWS:
        try:
            STATE.short_dir = os.path.realpath(
                os.path.join(paths._SHORT_ROOT, f"moxi-{os.getuid()}"))
        except OSError:
            STATE.short_dir = None
    if STATE.clean:
        _PUBLISHED_KEY, _PUBLISHED_VALUE = _published_key(snapshot), _published_value(places)
        os.environ[paths.REAL_PLACES_ENV] = _PUBLISHED_VALUE


def publish_real_places(snapshot: Mapping[str, str] | None = None, *,
                        frame_at_start: bool | None = None) -> str | None:
    """Publish this process's real set into its environment at arm time.

    Resolves the set from the clean original `snapshot` (the core's first-import
    environment by default) with the canonical resolvers and writes it as
    `MOXI_REAL_PLACES`. The process fixes that set once: a later arm keeps the
    same set and does not resolve the snapshot's path strings against a new
    filesystem. A clean process replaces a stale inherited value from its own
    snapshot when it first resolves the set; a later value in the environment
    alone is no proof that it already published. A snapshot a test could have
    chosen never resolves its own environment into the set and never
    republishes: it retains the set it was handed, and this returns that
    handed value (or None when none was handed). Returns the published or handed
    value, or None when this process publishes nothing.
    """
    global _PUBLISHED_KEY, _PUBLISHED_VALUE
    snapshot = _mark.start_env if snapshot is None else snapshot
    if snapshot is None:
        snapshot = dict(os.environ)
    frame = _mark.pytest_frame_at_start if frame_at_start is None else frame_at_start
    try:
        chosen = chosen_by_test(snapshot, frame_at_start=frame)
    except Exception:  # noqa: BLE001 -- judged a test's, which hands down nothing
        chosen = "the start environment couldn't be judged"
    if chosen is not None:
        return os.environ.get("MOXI_REAL_PLACES",  # noqa: MX2 -- core plumbing name
                              snapshot.get(paths.REAL_PLACES_ENV))
    key = _published_key(snapshot)
    if _PUBLISHED_VALUE is not None and _PUBLISHED_KEY == key:
        if os.environ.get("MOXI_REAL_PLACES") != _PUBLISHED_VALUE:  # noqa: MX2 -- core plumbing name
            os.environ[paths.REAL_PLACES_ENV] = _PUBLISHED_VALUE
        return _PUBLISHED_VALUE
    try:
        places = _real_places(snapshot, clean=True)
    except Exception:  # noqa: BLE001 -- building the set never raises
        return os.environ.get("MOXI_REAL_PLACES")  # noqa: MX2 -- core plumbing name
    value = _published_value(places)
    _PUBLISHED_KEY, _PUBLISHED_VALUE = key, value
    if os.environ.get("MOXI_REAL_PLACES") != value:  # noqa: MX2 -- core plumbing name
        os.environ[paths.REAL_PLACES_ENV] = value
    return value


def audit(event: str, args: tuple, caller) -> None:
    """Judge one event selected by the light hook, without recursive judging."""
    if event not in writes.EVENTS or getattr(_LOCAL, "busy", False):
        return
    _LOCAL.busy = True
    try:
        _judge(event, args, caller)
    finally:
        _LOCAL.busy = False


def handoff(args: tuple) -> None:
    """Give an explicit inherited environment the clean process's published set."""
    if not STATE.clean or len(args) < 4:
        return
    env = args[3]
    if not isinstance(env, dict) or _mark.STARTED_BY_ENV not in env:
        return
    value = os.environ.get("MOXI_REAL_PLACES")  # noqa: MX2 -- core plumbing name
    if value is not None:
        env.setdefault(paths.REAL_PLACES_ENV, value)


def fence_active() -> bool:
    """Whether the registered fence answers that it is active now; a function that raises
    or answers anything but `True` is no fence."""
    if not _guard.FENCE:
        return False
    try:
        return _guard.FENCE[0]() is True
    except Exception:  # noqa: BLE001 -- a raising fence counts as none
        return False


def _judge(event: str, args: tuple, caller) -> None:
    if fence_active():
        return
    found = writes.from_event(event, args)
    if found is None or found.call in _DIR_CALLS:
        return
    for path in found.paths:
        judged = _long_path(path)
        if judged is None:
            continue
        enclosing = guarding(judged, STATE.places)
        if not enclosing:
            continue
        if found.call in _DIR_ATTRS and os.path.isdir(path):
            continue
        signal = paths.running_under_pytest()
        if signal is None:
            return
        moxi_code = moxi_code_on_stack(caller)
        place = next((candidate for candidate in enclosing
                      if candidate.group == MOXI
                      or (moxi_code and not (candidate.group == UNITS and _lifted()))),
                     None)
        if place is None:
            continue
        raise paths.UnfencedTest(refusal(found.call, path, place, signal,
                                         clean=STATE.clean),
                                 call=found.call, path=path, place=place.name,
                                 why=place.why, signal=signal)


def _long_path(path: str) -> str | None:
    """The path a write at `path` is judged at: the long path a short socket path this
    process resolved stands for, None for the short folder or an entry this process
    never resolved, else `path` itself."""
    short = STATE.short_dir
    if short is None:
        return path
    if path == short:
        return None
    if os.path.dirname(path) == short:
        return paths._SHORT_SOCKETS.get(path)
    return path


def _lifted() -> bool:
    return _guard.real_supervisor_lifted()


def moxi_code_on_stack(frame) -> bool:
    """Whether a frame of Moxi's code (a module named `moxi`, `moxi.*` or `moxi_*`) is on
    the stack from `frame` down."""
    while frame is not None:
        name = frame.f_globals.get("__name__") or ""
        if name == "moxi" or name.startswith(_MOXI_CODE):
            return True
        frame = frame.f_back
    return False


def _place_name(path: str, place: Place) -> str:
    """The place's name for a refusal: a Moxi root's module folder by its module."""
    if place.group != MOXI or not place.kind:
        return place.name
    rest = path[len(place.path):].lstrip("/\\")
    module = re.split(r"[/\\]", rest, maxsplit=1)[0] if rest else ""
    return f"{module}'s {place.kind}" if module else place.name


def refusal(call: str, path: str, place: Place, signal: str, *, clean: bool) -> str:
    """The refusal's words: the call and path, the place and why it is real, the run
    signal, that nothing was written, and the fix for where it was refused."""
    lines = [f"the core refused {call} {path} while a pytest run is active: that is "
             f"{_place_name(path, place)} ({place.path}), real by {place.why}.",
             f"The run: {signal}.",
             "Nothing was written."]
    if clean:
        fix = ("Run the tests with moxi-dev installed, so its fence arms every test, from "
               "the package's own checkout; or place the module in a folder of the "
               "test's own (MOXI_HOME or MOXI_<MODULE>_HOME under tmp_path).")
        if place.variable:
            fix += (f" If a conftest, an ini setting or a plugin set {place.variable} for "
                    "the tests before Moxi was first imported, set it in a fixture "
                    "instead, or install moxi-dev, whose plugin imports the core before "
                    "any of them.")
    else:
        fix = ("This process was started by a test: place it in folders of the test's "
               "own when the test starts it. MOXI_HOME under the test's tmp moves every "
               "Moxi root (HOME alone leaves a root that an inherited XDG_* variable "
               "places)")
        if place.group == HARNESS:
            fix += ("; for a harness home, its own variable (CLAUDE_CONFIG_DIR, CODEX_HOME, "
                    "PI_CODING_AGENT_DIR) or HOME")
        elif place.group == UNITS:
            fix += "; for a unit folder, HOME and XDG_CONFIG_HOME"
        fix += "."
    lines.append(fix)
    return "\n".join(lines)
