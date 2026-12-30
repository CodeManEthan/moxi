"""Where browsers keeps its config, state and data: the account's own folders.

browsers works its folders out from the OS account alone, never from the environment,
the working folder or a flag, so every command of one account meets one registry and one
state whatever its environment says:

- On Linux and macOS the account's home is its entry in the user database
  (`moxi.paths.home` given an empty environment). The config file is
  `<home>/.config/moxi/browsers/config.toml`, the state folder
  `<home>/.local/state/moxi/browsers` and the data folder `<home>/.local/share/moxi/browsers`.
- On Windows the Roaming and Local AppData folders are the ones the shell gives for the
  account (`moxi.paths.windows_dirs` given an empty environment). The config file is
  `<Roaming>/moxi/config/browsers/config.toml`, the state folder
  `<Local>/moxi/state/browsers` and the data folder `<Local>/moxi/data/browsers`.

`account()` reads those facts and raises `NoAccount` when the system gives none.
`of_account(account)` builds `Places` from them: an environment made from the facts alone
(`Places.env`, handed to `moxi.config.load` and to the core's resolvers), and the three
folders the core's `Layout("browsers")` gives under it. The state folder is the state
root's `browsers` folder; an older folder under a host label is never read.

A moved folder. `moved(places, env)` works the three folders out a second time from a
command's own environment (`os.environ` without one), by the same `Layout` calls, and
returns each one that is not the account's. Folders compare as the system does
(`moxi.accounts.path_key`): links resolved, a path that doesn't exist yet resolved as far
as it does, case folded on Windows and macOS. Only the three results decide: a folder
variable that is set and moves none of them is no moved folder. `refuse_moved(places,
env)` raises `MovedFolders` when there is one; an act that needs the account's folders
calls `for_act()`, which does both steps. No variable hands browsers other places, the
test kits' anchor variable included; a test gives the account's facts in code.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

from moxi import accounts, paths

MODULE = "browsers"
#: The three folders `moved` compares, by the names a refusal gives them.
KINDS = ("config", "state", "data")
#: The variables besides a module's locators (`moxi.paths.Layout.locators`) that place
#: the three folders on Linux and macOS.
POSIX_DIR_VARIABLES = ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME")
#: The variables besides a module's locators that place the three folders on Windows: the
#: core's overrides of the Roaming and Local AppData folders.
WINDOWS_DIR_VARIABLES = ("WIN_PD_OVERRIDE_APPDATA", "WIN_PD_OVERRIDE_LOCAL_APPDATA")

_WINDOWS = sys.platform == "win32"


class PlacesError(Exception):
    """browsers can't use the account's folders. `reason` says why and `fix` what would
    let it; the message is the two on one line."""

    def __init__(self, reason: str, fix: str):
        super().__init__(f"{reason}; {fix}")
        self.reason = reason
        self.fix = fix


class NoAccount(PlacesError):
    """The system gives this account no folder for browsers to keep its files under."""


class MovedFolders(PlacesError):
    """A folder of the command's environment is not the account's. `moved` holds each
    one, and `variables` the names of the folder variables that are set."""

    def __init__(self, moved: tuple[Moved, ...], variables: tuple[str, ...]):
        self.moved = moved
        self.variables = variables
        parts = [f"its {one.kind} folder is {one.now}, not the account's {one.must}"
                 for one in moved]
        named = ", ".join(variables) if variables else "none"
        super().__init__(
            f"browsers uses only the account's own folders, and {'; '.join(parts)} "
            f"(the folder variables set: {named})",
            "unset the variables that move it; browsers in this version can't use a "
            "moved folder")


@dataclass(frozen=True)
class Account:
    """The account's own facts the folders are worked out from: its home folder and,
    on Windows, its Roaming and Local AppData folders ("" elsewhere)."""

    home: str
    roaming: str = ""
    local: str = ""


@dataclass(frozen=True)
class Places:
    """browsers' folders for one account."""

    #: The account's home folder, which a `~` in a config path stands for.
    home: Path
    config_file: Path
    state_dir: Path
    data_dir: Path
    #: The environment made from the account's facts alone, for `moxi.config.load` and
    #: the core's resolvers.
    env: Mapping[str, str] = field(repr=False)


@dataclass(frozen=True)
class Moved:
    """One of the three folders that a command's environment places elsewhere."""

    #: One of `KINDS`.
    kind: str
    #: Where the command's environment places it.
    now: Path
    #: Where the account's folder is.
    must: Path


def account() -> Account:
    """This account's facts, read from the system alone. Raises `NoAccount` when it gives
    none, or a folder it names is not a folder."""
    try:
        home = os.fspath(paths.home(env={}))
    except LookupError:
        raise NoAccount(_no_home(), _no_home_fix()) from None
    if not _WINDOWS:
        _require_dir("home", home)
        return Account(home=home)
    try:
        roaming, local = paths.windows_dirs(env={})
    except OSError as exc:
        raise NoAccount(f"Windows gives this account no AppData folders ({exc})",
                        "sign in to an account with a profile of its own") from None
    for what, found in (("home", home), ("Roaming AppData", roaming),
                        ("Local AppData", local)):
        _require_dir(what, found)
    return Account(home=home, roaming=roaming, local=local)


def account_env(facts: Account) -> dict[str, str]:
    """The environment that places the account's folders and nothing else: built from
    `facts` alone."""
    if _WINDOWS:
        return {"USERPROFILE": facts.home, "WIN_PD_OVERRIDE_APPDATA": facts.roaming,
                "WIN_PD_OVERRIDE_LOCAL_APPDATA": facts.local}
    return {"HOME": facts.home}


def of_account(facts: Account | None = None) -> Places:
    """browsers' folders for the account `facts` describes (`account()` without them).
    Raises `NoAccount` as `account` does."""
    facts = account() if facts is None else facts
    env = MappingProxyType(account_env(facts))
    config_file, state_dir, data_dir = _dirs(env)
    return Places(home=Path(facts.home), config_file=config_file, state_dir=state_dir,
                  data_dir=data_dir, env=env)


def moved(places: Places, env: Mapping[str, str] | None = None) -> tuple[Moved, ...]:
    """Each of the three folders that `env` (`os.environ` without one) places elsewhere
    than `places` does, in `KINDS` order; empty when none is moved."""
    effective_env = os.environ if env is None else env
    given = _dirs(effective_env)
    own = (places.config_file.parent, places.state_dir, places.data_dir)
    given_dirs = (given[0].parent, given[1], given[2])
    return tuple(Moved(kind, now, must)
                 for kind, now, must in zip(KINDS, given_dirs, own, strict=True)
                 if _key(now, places) != _key(must, places))


def dir_variables(env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """The names of the folder variables `env` (`os.environ` without one) sets, not
    empty, in sorted order: browsers' locators, `MOXI_HOME`, and this system's own
    (`POSIX_DIR_VARIABLES` or `WINDOWS_DIR_VARIABLES`)."""
    effective_env = os.environ if env is None else env
    own = WINDOWS_DIR_VARIABLES if _WINDOWS else POSIX_DIR_VARIABLES
    names = {*paths.Layout(MODULE).locators(), *own}
    return tuple(sorted(name for name in names if effective_env.get(name)))


def refuse_moved(places: Places, env: Mapping[str, str] | None = None) -> None:
    """Raises `MovedFolders` when `env` (`os.environ` without one) moves one of the
    three folders `places` names."""
    found = moved(places, env)
    if found:
        raise MovedFolders(found, dir_variables(env))


def for_act(env: Mapping[str, str] | None = None, *,
            facts: Account | None = None) -> Places:
    """The account's places (from `facts`, else `account()`), once `env` (`os.environ`
    without one) is found to move none of them. Raises `NoAccount` or `MovedFolders`."""
    places = of_account(facts)
    refuse_moved(places, env)
    return places


def _dirs(env: Mapping[str, str]) -> tuple[Path, Path, Path]:
    """The config file, state folder and data folder `env` places, by the core's
    `Layout` calls; the state folder never one under a host label."""
    layout = paths.Layout(MODULE)
    return (layout.config_file(env), layout.state_root(env) / MODULE,
            layout.data_dir(env))


def _key(path: Path, places: Places) -> str:
    return accounts.path_key(path, env=places.env)


def _require_dir(what: str, found: str) -> None:
    if not os.path.isdir(found):
        raise NoAccount(f"this account's {what} folder, {found}, is not a folder",
                        "make it, or give the account a folder that exists")


def _no_home() -> str:
    if _WINDOWS:
        return "Windows gives this account no profile folder"
    return (f"this account (uid {os.getuid()}) has no home folder in the system's user "
            "database")


def _no_home_fix() -> str:
    if _WINDOWS:
        return "sign in to an account with a profile of its own"
    return "give the account an entry with its home folder there"


__all__ = [
    "KINDS",
    "MODULE",
    "POSIX_DIR_VARIABLES",
    "WINDOWS_DIR_VARIABLES",
    "Account",
    "Moved",
    "MovedFolders",
    "NoAccount",
    "Places",
    "PlacesError",
    "account",
    "account_env",
    "dir_variables",
    "for_act",
    "moved",
    "of_account",
    "refuse_moved",
]
