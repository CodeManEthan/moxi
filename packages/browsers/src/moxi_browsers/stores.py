"""A browser store read from its files, and the checks that it is no copy of a signed-in one.

A store is the folder an engine keeps its profiles in. `read(store_dir)` reads it without
opening its cookie or login databases: `Local State`'s `profile.info_cache` and each user
folder's `Preferences`. Its user folders are the union of the folders `info_cache` names
that exist and the folders that hold a `Preferences` file, the browser's service folders
(`SERVICE_DIRS`) left out of both, compared as the system compares paths. A
profile's own folder is `Default` (`REGISTERED_DIR`), and its accounts are the ones
`Default/Preferences` lists in `account_info`, by their gaia ids. The read is `new` for a
store folder that is missing or empty, `unreadable` for one whose metadata is missing or
not whole, naming the file, and `readable` otherwise.

`copy_check` gives the signals that a store is a copy of a signed-in one:

1. `whole-store`: more than one user folder, or one that isn't `Default`.
2. `shared-account`: an account of the store is also signed in to one of the person's own
   stores (`engines.own_stores`), unless the person accepted it as signed in by hand.
3. `registered-account`: an account of the store is also signed in to another registered
   profile's store.

and `unreadable` for the store's own metadata, which is never taken as no copy. A store
of the person's or another profile's that can't be read is named in `unchecked`; that
store's accounts are then not compared.

`accepted(places, name)` reads the accounts the person accepted as signed in to profile
`name` by hand (`clear NAME --signed-in-by-hand`), from `accounts/<name>.json` in
browsers' state; `accept` adds to them, under the profile's mutex its caller holds.

The pins: an agent's first open of a profile whose store is signed in pins the accounts
of its `Default` folder, by gaia id, in `pins/<name>.json` in browsers' state. Each later
agent open, and turns' `stop` of a session with the profile open, compares the store's
accounts with them (`account_change`): an account the pins don't name, added or put in
place of one, holds the profile (`ACCOUNT_REASON`). An account signed out holds nothing.
A clear of that hold pins the accounts it showed the person before their yes (`pin`),
none for a `new` store, once the store, read again under the profile's mutex, still
holds those alone; a store that can't be read pins nothing and keeps the hold. The pins are kept
apart from the accepted accounts, which answer the copy check alone.

On Windows a read of the accepted accounts or the pins that is refused while another
process replaces the file is tried again for a moment (`moxi.files.windows_retry`); one
still refused then raises `StoreUnreadable`, as before.

Misses: a copy made by hand of a store signed in to no account browsers can see, an
account with no gaia id, and an account switched and switched back between two checks.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from moxi import files

from .records import stamp

if TYPE_CHECKING:
    from .places import Places

#: The browser's own folders in a store, which are no user's profile.
SERVICE_DIRS = ("System Profile", "Guest Profile")
#: The user folder a registered store keeps its profile in.
REGISTERED_DIR = "Default"
LOCAL_STATE = "Local State"
PREFERENCES = "Preferences"
ACCOUNTS_DIR = "accounts"
PINS_DIR = "pins"
#: How the reason of a hold for an account change starts.
ACCOUNT_REASON = "an account was added or changed"
#: A read's states.
NEW = "new"
READABLE = "readable"
UNREADABLE = "unreadable"
#: The signals of a copy.
WHOLE_STORE = "whole-store"
SHARED_ACCOUNT = "shared-account"
REGISTERED_ACCOUNT = "registered-account"


@dataclass(frozen=True)
class Account:
    """An account signed in to a store: its gaia id and the email beside it, if any."""

    gaia: str
    email: str = ""

    def shown(self) -> str:
        return f"{self.email} ({self.gaia})" if self.email else self.gaia


@dataclass(frozen=True)
class StoreRead:
    """A store as read: its state, its user folders, the accounts of its `Default`
    folder, and what can't be read ("")."""

    store: Path
    state: str
    profile_dirs: tuple[str, ...] = ()
    accounts: tuple[Account, ...] = ()
    problem: str = ""


@dataclass(frozen=True)
class Signal:
    """One signal of a copy, or that the store can't be read: its kind and what it
    found."""

    kind: str
    detail: str
    #: The account a signal of a shared account names.
    account: Account | None = None


@dataclass(frozen=True)
class Check:
    """The copy checks of one store: its read, the signals, and the stores that couldn't
    be compared."""

    read: StoreRead
    signals: tuple[Signal, ...]
    unchecked: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return not self.signals

    def shared(self) -> tuple[Account, ...]:
        """The accounts a `shared-account` signal names, once each."""
        out = {one.account.gaia: one.account for one in self.signals
               if one.kind == SHARED_ACCOUNT and one.account is not None}
        return tuple(out.values())


class StoreUnreadable(Exception):
    """A store file that is missing or isn't whole."""


def read(store_dir: str | os.PathLike) -> StoreRead:
    """The store at `store_dir`, as the module doc reads it."""
    store = Path(store_dir)
    try:
        if not store.exists() or (store.is_dir() and not any(store.iterdir())):
            return StoreRead(store, NEW)
        if not store.is_dir():
            return StoreRead(store, UNREADABLE, problem=f"{store} is not a folder")
        found_dirs = profile_dirs(store)
        accounts = (accounts_in(store / REGISTERED_DIR)
                    if REGISTERED_DIR in found_dirs else ())
    except StoreUnreadable as exc:
        return StoreRead(store, UNREADABLE, problem=str(exc))
    except OSError as exc:
        return StoreRead(store, UNREADABLE,
                         problem=f"{store} can't be read ({exc.strerror or exc})")
    return StoreRead(store, READABLE, found_dirs, accounts)


def profile_dirs(store: Path) -> tuple[str, ...]:
    """The store's user folders, by name, sorted. Raises `StoreUnreadable` and
    `OSError`."""
    state = _json(store / LOCAL_STATE)
    cache = state.get("profile", {}).get("info_cache") if isinstance(
        state.get("profile"), Mapping) else None
    if not isinstance(cache, Mapping):
        raise StoreUnreadable(f"{store / LOCAL_STATE} holds no profile.info_cache")
    service = {_key(name) for name in SERVICE_DIRS}
    found: dict[str, str] = {}
    for name in cache:
        user_dir = store / str(name)
        if user_dir.is_dir() and _inside(user_dir, store):
            found.setdefault(_key(os.path.relpath(user_dir, store)),
                             os.path.normpath(os.path.relpath(user_dir, store)))
    for user_dir in store.iterdir():
        if user_dir.is_dir() and (user_dir / PREFERENCES).is_file():
            found.setdefault(_key(user_dir.name), user_dir.name)
    return tuple(sorted(name for key, name in found.items() if key not in service))


def accounts_in(user_dir: Path) -> tuple[Account, ...]:
    """The accounts a user folder's `Preferences` lists with a gaia id. Raises
    `StoreUnreadable` and `OSError`."""
    prefs = _json(user_dir / PREFERENCES)
    listed = prefs.get("account_info", [])
    if not isinstance(listed, list):
        raise StoreUnreadable(f"{user_dir / PREFERENCES}'s account_info is not a list")
    out = {}
    for entry in listed:
        if isinstance(entry, Mapping) and isinstance(entry.get("gaia"), str) and entry["gaia"]:
            email = entry.get("email")
            out.setdefault(entry["gaia"], Account(entry["gaia"],
                                                  email if isinstance(email, str) else ""))
    return tuple(out.values())


def signed_in(store: Path) -> tuple[tuple[Account, ...], str]:
    """Every account signed in to any user folder of `store`, and what couldn't be read
    there (""). A missing or empty store has none."""
    found = read(store)
    if found.state == NEW:
        return (), ""
    if found.state == UNREADABLE:
        return (), found.problem
    out = {}
    try:
        for name in found.profile_dirs:
            for account in accounts_in(store / name):
                out.setdefault(account.gaia, account)
    except (StoreUnreadable, OSError) as exc:
        return tuple(out.values()), str(exc)
    return tuple(out.values()), ""


def copy_check(store_dir: str | os.PathLike, *, own: Iterable[Path],
               others: Mapping[str, str | os.PathLike],
               accepted: Iterable[str] = ()) -> Check:
    """The copy checks of the store at `store_dir` (module doc). `own` is the person's
    own stores, `others` each other registered profile's store by name, and `accepted`
    the gaia ids the person accepted as signed in to this one by hand."""
    found = read(store_dir)
    if found.state == UNREADABLE:
        return Check(found, (Signal(UNREADABLE, found.problem),))
    signals, unchecked = [], []
    extra = [name for name in found.profile_dirs if name != REGISTERED_DIR]
    if extra:
        signals.append(Signal(WHOLE_STORE, f"{found.store} holds the user folders "
                              f"{', '.join(found.profile_dirs)}, not {REGISTERED_DIR} alone"))
    accepted = set(accepted)
    mine = {account.gaia: account for account in found.accounts}
    for store in own:
        if not mine:
            break
        accounts, problem = signed_in(store)
        if problem:
            unchecked.append(problem)
        for account in accounts:
            if account.gaia in mine and account.gaia not in accepted:
                signals.append(Signal(SHARED_ACCOUNT, f"{mine[account.gaia].shown()} is "
                                      f"also signed in to your own store {store}",
                                      mine[account.gaia]))
    for name, other in others.items():
        if not mine:
            break
        accounts, problem = signed_in(Path(other))
        if problem:
            unchecked.append(problem)
        for account in accounts:
            if account.gaia in mine:
                signals.append(Signal(REGISTERED_ACCOUNT, f"{mine[account.gaia].shown()} "
                                      f"is also signed in to profile {name}'s store",
                                      mine[account.gaia]))
    return Check(found, tuple(signals), tuple(unchecked))


def accounts_path(places: Places, name: str) -> Path:
    return places.state_dir / ACCOUNTS_DIR / f"{name}.json"


def accepted(places: Places, name: str) -> tuple[Account, ...]:
    """The accounts the person accepted as signed in to profile `name` by hand. A file
    that can't be read raises `StoreUnreadable`: it is never taken as none."""
    path = accounts_path(places, name)
    try:
        value = json.loads(files.windows_retry(lambda: path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return ()
    except (OSError, ValueError) as exc:
        raise StoreUnreadable(f"{path} can't be read ({exc})") from None
    listed = value.get("accepted") if isinstance(value, dict) else None
    if not isinstance(listed, list) or value.get("v") != 1 or not all(
            isinstance(one, dict) and isinstance(one.get("gaia"), str) for one in listed):
        raise StoreUnreadable(f"{path} is not a list of accepted accounts")
    return tuple(Account(one["gaia"], str(one.get("email", ""))) for one in listed)


def accept(places: Places, name: str, accounts: Iterable[Account]) -> tuple[Account, ...]:
    """Add `accounts` to the ones accepted for profile `name`, written whole; returns
    them all. The caller holds the profile's mutex."""
    have = {one.gaia: one for one in accepted(places, name)}
    for one in accounts:
        have.setdefault(one.gaia, one)
    files.private_dir(places.state_dir / ACCOUNTS_DIR)
    at = stamp(time.time())  # noqa: MX7 -- a stored stamp
    files.atomic_write(accounts_path(places, name), json.dumps({
        "v": 1, "accepted": [{"gaia": one.gaia, "email": one.email, "at": at}
                             for one in have.values()]}) + "\n")
    return tuple(have.values())


def pins_path(places: Places, name: str) -> Path:
    return places.state_dir / PINS_DIR / f"{name}.json"


def pinned(places: Places, name: str) -> tuple[Account, ...] | None:
    """The accounts pinned for profile `name`, or None when none are yet. A file that
    can't be read raises `StoreUnreadable`: it is never taken as no pins."""
    path = pins_path(places, name)
    try:
        value = json.loads(files.windows_retry(lambda: path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise StoreUnreadable(f"{path} can't be read ({exc})") from None
    listed = value.get("pinned") if isinstance(value, dict) else None
    if not isinstance(listed, list) or value.get("v") != 1 or not all(
            isinstance(one, dict) and isinstance(one.get("gaia"), str) for one in listed):
        raise StoreUnreadable(f"{path} is not a list of pinned accounts")
    return tuple(Account(one["gaia"], str(one.get("email", ""))) for one in listed)


def pin(places: Places, name: str, accounts: Iterable[Account]) -> tuple[Account, ...]:
    """Pin `accounts` for profile `name` in place of any before, written whole; returns
    them. The caller holds the profile's mutex."""
    found = tuple({one.gaia: one for one in accounts}.values())
    files.private_dir(places.state_dir / PINS_DIR)
    at = stamp(time.time())  # noqa: MX7 -- a stored stamp
    files.atomic_write(pins_path(places, name), json.dumps({
        "v": 1, "at": at, "pinned": [{"gaia": one.gaia, "email": one.email}
                                     for one in found]}) + "\n")
    return found


def account_change(places: Places, name: str, store: str | os.PathLike) -> str:
    """Why profile `name` is held for its store's accounts, or "" (module doc). With no
    pins yet, a signed-in store is pinned now, and so the caller holds the profile's mutex.
    A store that isn't readable is the copy check's to refuse: it changes nothing here.
    Raises `StoreUnreadable` for pins that can't be read."""
    found = read(store)
    if found.state != READABLE or not found.accounts:
        return ""
    pins = pinned(places, name)
    if pins is None:
        pin(places, name, found.accounts)
        return ""
    known = {one.gaia for one in pins}
    new = [one for one in found.accounts if one.gaia not in known]
    if not new:
        return ""
    return (f"{ACCOUNT_REASON}: {', '.join(one.shown() for one in new)} is signed in to "
            f"its store, which its first signed-in open didn't find ("
            + (", ".join(one.shown() for one in pins) or "none") + " pinned); a profile "
            "holds one brand's accounts and an agent never switches them")


def _json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise StoreUnreadable(f"{path} is missing") from None
    except (ValueError, UnicodeDecodeError):
        raise StoreUnreadable(f"{path} isn't whole JSON") from None
    if not isinstance(value, dict):
        raise StoreUnreadable(f"{path} isn't a JSON object")
    return value


def _key(name: str) -> str:
    return os.path.normcase(os.path.normpath(name))


def _inside(user_dir: Path, store: Path) -> bool:
    try:
        inner, outer = os.path.realpath(user_dir), os.path.realpath(store)
        return inner != outer and os.path.commonpath([inner, outer]) == outer
    except ValueError:
        return False


__all__ = [
    "ACCOUNTS_DIR",
    "ACCOUNT_REASON",
    "Account",
    "Check",
    "LOCAL_STATE",
    "NEW",
    "PINS_DIR",
    "PREFERENCES",
    "READABLE",
    "REGISTERED_ACCOUNT",
    "REGISTERED_DIR",
    "SERVICE_DIRS",
    "SHARED_ACCOUNT",
    "Signal",
    "StoreRead",
    "StoreUnreadable",
    "UNREADABLE",
    "WHOLE_STORE",
    "accept",
    "accepted",
    "account_change",
    "accounts_in",
    "accounts_path",
    "copy_check",
    "pin",
    "pinned",
    "pins_path",
    "profile_dirs",
    "read",
    "signed_in",
]
