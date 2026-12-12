"""The accounts of each harness: the core setting `accounts`, checked, and its readers.

    listed(harness=None, env=None)            every account in force, configured or
                                              implicit, in order
    default(harness, env=None)                a harness's default account
    by_id(account_id, env=None)               the account with that id
    account_for_path(harness, path, env=None) the account whose home holds `path`
    env_for(account)                          the variable a child process needs to run
                                              as that account
    configured(env=None, settings=None)       the setting's rows, checked
    path_key(path, env=None)                  a path as accounts are compared by

An account is one sign-in of a harness, kept in a folder of its own: its home. The core
setting `accounts` (`moxi config moxi`) lists them, one row each:

    id        stable and unique across the list, `^[A-Za-z0-9][A-Za-z0-9_-]*$`; what
              history is keyed by, so it never changes. The implicit accounts are in
              the list too, so an id may not be the name of a harness with no row
    harness   a harness whose shipped row has the `accounts` fact
              (`moxi.harnesses.Facts.accounts`): one variable moves both its transcripts
              and its sign-in
    name      the name a person sees
    home      "default", the harness's own folder with no override of its variable, or a
              folder: `~` is placed under the home (`moxi.paths.home`) and a relative
              folder joins the home
    default   true on at most one row of a harness; a harness's only row is its
              default, and a harness with several rows and none is refused

Two rows of one harness may not have the same home, nor one inside the other. A row that
breaks any of these refuses the whole setting with `moxi.config.ConfigError`, naming the
row and the fix.

A harness with no row has one implicit account: its id the harness's name, its home the
folder this reading process's own variable gives (`moxi.harnesses.own_dir`), and it is
the default. So with no rows each harness has the one folder it always had, and every
harness always has a default account.

The core knows homes, not where a harness keeps its transcripts inside one:
`account_for_path` maps a path to the account whose home holds it, nothing finer.

Paths are compared by one rule (`path_key`): `~` placed, made absolute, symlinks
resolved, and case folded on Windows and macOS.

This "account" is a harness's sign-in. The operating system's user account, whose home
`moxi.paths.home` places, is another thing.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import harnesses, paths

KEY = "accounts"
#: The value of `home` that means the harness's own folder with no override.
DEFAULT_HOME = "default"
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_FIELDS = ("default", "harness", "home", "id", "name")
_CASELESS = paths._WINDOWS or sys.platform == "darwin"


@dataclass(frozen=True)
class Account:
    """One account: its `id`, `harness`, the `name` a person sees, its `home` as written
    ("default" or a folder) and `home_dir`, that folder placed and made absolute (None
    when the harness has no folder of its own, or nothing places the home). `default`
    says it is its harness's default; `configured` that a row of the setting gives it,
    not the implicit one."""

    id: str  # noqa: A003 -- the setting's own key
    harness: str
    name: str
    home: str
    home_dir: Path | None
    default: bool = field(default=False, kw_only=True)
    configured: bool = field(default=True, kw_only=True)


# -- the path rule ---------------------------------------------------------------------------

def path_key(path: str | os.PathLike, env: Mapping[str, str] | None = None) -> str:
    """`path` as accounts are compared by: a leading `~` placed under `env`'s home
    (`os.environ` without one), made absolute, symlinks resolved (`os.path.realpath`,
    which resolves a path that doesn't exist yet as far as it does), and case folded on
    Windows and macOS. Two paths are the same place when their keys are equal."""
    effective_env = os.environ if env is None else env
    text = paths._expanduser(os.fspath(path), effective_env)
    found = os.path.realpath(os.path.abspath(text))
    return found.casefold() if _CASELESS else found


def _holds(root_key: str, key: str) -> bool:
    """Whether the place keyed `root_key` is, or holds, the place keyed `key`."""
    if key == root_key:
        return True
    sep = "\\" if paths._WINDOWS else "/"
    return key.startswith(root_key.rstrip("/\\") + sep)


# -- the readers -----------------------------------------------------------------------------

def configured(env: Mapping[str, str] | None = None, *, settings=None) -> list[Account]:
    """The setting's rows, checked, in order: each harness's only row made its default.
    `settings` are the core settings (`moxi.place._core_settings`); without them they are
    read from `env`'s config file. Raises `moxi.config.ConfigError` for a row that breaks
    a check (module doc), or when the settings can't be read."""
    from . import config, place

    if settings is None:
        settings = place._core_settings(env)
    rows = settings[KEY]
    where = settings.file
    shipped = harnesses.built_in()
    found: list[Account] = []
    defaults: set[str] = set()
    for number, row in enumerate(rows, 1):
        account = _account(row, number, where, shipped, env)
        for other in found:
            if other.id == account.id:
                raise _refuse(where, number, f"repeats the id {account.id!r}",
                              "give every account a unique id that never changes")
        if account.default:
            if account.harness in defaults:
                raise _refuse(where, number,
                              f"sets a second default for {account.harness}",
                              "set default on at most one account of each harness")
            defaults.add(account.harness)
        for other in found:
            if other.harness != account.harness:
                continue
            if _overlap(account, other, env):
                raise _refuse(where, number,
                              f"has home {account.home!r}, the same folder as account "
                              f"{other.id!r}'s or one inside the other",
                              "give each account of a harness a folder of its own, "
                              "neither inside another")
        found.append(account)
    counts: dict[str, int] = {}
    for account in found:
        counts[account.harness] = counts.get(account.harness, 0) + 1
    table = _table(env, settings)
    for number, account in enumerate(found, 1):
        if account.id in table and account.id not in counts:
            raise _refuse(where, number,
                          f"has id {account.id!r}, the id {account.id} keeps for its one "
                          "account while it has no row",
                          f"give it another id, or list {account.id}'s accounts too")
    for harness, count in counts.items():
        if count > 1 and harness not in defaults:
            ids = ", ".join(a.id for a in found if a.harness == harness)
            raise config.ConfigError(
                where, KEY, f"{harness} has several accounts ({ids}) and none is the "
                "default", "set default = true on one of them")
    return [replace(a, default=True) if counts[a.harness] == 1 else a for a in found]


def listed(harness: str | None = None, env: Mapping[str, str] | None = None, *,
           settings=None) -> list[Account]:
    """Every account in force: the configured ones (`configured`), then one implicit
    account for each harness the table knows (`moxi.harnesses.known`) that has no row,
    in the table's order. With `harness`, only that harness's. Raises what `configured`
    raises."""
    if settings is None:
        from . import place

        settings = place._core_settings(env)
    found = configured(env, settings=settings)
    have = {account.harness for account in found}
    for name in _table(env, settings):
        if name not in have:
            found.append(_implicit(name, env))
    if harness is not None:
        found = [account for account in found if account.harness == harness]
    return found


def default(harness: str, env: Mapping[str, str] | None = None, *,
            settings=None) -> Account | None:
    """Harness `harness`'s default account, or None when the table has no such
    harness. Raises what `configured` raises."""
    return next((account for account in listed(harness, env, settings=settings)
                 if account.default), None)


def by_id(account_id: str, env: Mapping[str, str] | None = None, *,
          settings=None) -> Account | None:
    """The account whose id is `account_id`, configured or implicit, or None. Raises
    what `configured` raises."""
    return next((account for account in listed(None, env, settings=settings)
                 if account.id == account_id), None)


def account_for_path(harness: str, path: str | os.PathLike,
                     env: Mapping[str, str] | None = None, *,
                     settings=None) -> Account | None:
    """The account of `harness` whose home holds `path` (or is it), by the path rule
    (`path_key`), or None. It knows homes only, never where a harness keeps anything
    inside one. Raises what `configured` raises."""
    key = path_key(path, env)
    best: tuple[int, Account] | None = None
    for account in listed(harness, env, settings=settings):
        if account.home_dir is None:
            continue
        home_key = path_key(account.home_dir, env)
        if _holds(home_key, key) and (best is None or len(home_key) > best[0]):
            best = (len(home_key), account)
    return None if best is None else best[1]


def env_for(account: Account) -> dict[str, str | None]:
    """The variable a child process needs to run as `account`: its harness's home
    variable (`own_dir_env`) set to the account's folder, or None, meaning removed, for
    `home = "default"`. Empty for a harness with no home variable."""
    facts = harnesses.built_in().get(account.harness) \
        or harnesses.known().get(account.harness)
    if facts is None or not facts.own_dir_env:
        return {}
    if account.home == DEFAULT_HOME or account.home_dir is None:
        return {facts.own_dir_env: None}
    return {facts.own_dir_env: str(account.home_dir)}


def _table(env, settings) -> dict[str, harnesses.Facts]:
    """The harness table the implicit accounts come from, or the shipped rows when the
    table can't be read."""
    from . import config

    try:
        return harnesses.table(env, settings=settings)[0]
    except (config.ConfigError, LookupError, OSError):
        return harnesses.built_in()


# -- one row ---------------------------------------------------------------------------------

def _account(row, number: int, where, shipped: dict, env) -> Account:
    if not isinstance(row, dict):
        raise _refuse(where, number, "is not a table",
                      "write each row as an [[accounts]] table")
    unknown = sorted(set(row) - set(_FIELDS))
    if unknown:
        raise _refuse(where, number, f"has unknown keys: {', '.join(unknown)}",
                      f"use only {', '.join(_FIELDS)}")
    account_id = _text(row.get("id"), "id", number, where)
    if not _ID.fullmatch(account_id):
        raise _refuse(where, number, f"has id {account_id!r}",
                      "use letters, digits, _ or -, starting with a letter or digit")
    name = _text(row.get("name"), "name", number, where)
    harness = _text(row.get("harness"), "harness", number, where)
    able = ", ".join(n for n, facts in shipped.items() if facts.accounts)
    facts = shipped.get(harness)
    if facts is None:
        raise _refuse(where, number, f"has harness {harness!r}, which Moxi does not ship",
                      f"use one of {able}")
    if not facts.accounts:
        raise _refuse(where, number,
                      f"has harness {harness}: its home variable does not separate "
                      "transcripts and sign-in", f"use one of {able}")
    home = _text(row.get("home"), "home", number, where)
    is_default = row.get("default", False)
    if not isinstance(is_default, bool):
        raise _refuse(where, number, f"has default {is_default!r}",
                      "set default to true or false")
    return Account(account_id, harness, name, home, _home_dir(facts, home, env),
                   default=is_default, configured=True)


def _home_dir(facts: harnesses.Facts, home: str, env) -> Path | None:
    """The folder `home` names for a harness: its own folder with its variable removed
    for "default", else `home` with `~` placed, a relative one under the home, made
    absolute. None when nothing places the home it needs."""
    effective_env = os.environ if env is None else env
    try:
        if home == DEFAULT_HOME:
            bare = {k: v for k, v in effective_env.items() if k != facts.own_dir_env}
            return paths._own_dir("", facts.own_dir, bare)
        if paths._home_relative(home):
            return paths._own_dir("", home, effective_env)
        if not os.path.isabs(home):
            return paths.home(effective_env) / home
    except LookupError:
        return None
    return Path(os.path.abspath(home))


def _implicit(name: str, env) -> Account:
    """Harness `name`'s implicit account: its home the folder its variable gives `env`,
    written as that value, or "default" when the variable is unset or empty."""
    facts = harnesses.built_in().get(name) or harnesses.known(env).get(name)
    effective_env = os.environ if env is None else env
    given = (effective_env.get(facts.own_dir_env) if facts and facts.own_dir_env
             else None)
    try:
        home_dir = harnesses.own_dir(name, env)
    except LookupError:
        home_dir = None
    if home_dir is not None:
        home_dir = Path(os.path.abspath(home_dir))
    display = facts.display_name if facts is not None else name
    return Account(name, name, display, given or DEFAULT_HOME, home_dir, default=True,
                   configured=False)


def _overlap(one: Account, two: Account, env) -> bool:
    if one.home_dir is None or two.home_dir is None:
        return one.home == two.home
    first, second = path_key(one.home_dir, env), path_key(two.home_dir, env)
    return _holds(first, second) or _holds(second, first)


def _text(value, what: str, number: int, where) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _refuse(where, number, f"has no {what}", f"give {what} as text")
    return value.strip()


def _refuse(where, number: int, problem: str, fix: str):
    from . import config

    return config.ConfigError(where, KEY, f"row {number} {problem}", fix)


__all__ = [
    # keep-sorted start
    "Account",
    "DEFAULT_HOME",
    "KEY",
    "account_for_path",
    "by_id",
    "configured",
    "default",
    "env_for",
    "listed",
    "path_key",
    # keep-sorted end
]
