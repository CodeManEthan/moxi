"""browsers' config: its schema, the check that holds a config file to it, and the read.

`check_text(text)` is the announcement's `CONFIG_CHECK`: the schema's reader over the
text, then the checks of the engines' and the profiles' tables, so `moxi config set`
never leaves a file that `read` refuses. `check_profile(policy, name, table)` holds one
profile's table to the same checks beside the others, before a command writes it.
`read(path=, env=)` reads the whole config from
the file and the environment its caller names, and returns a `Policy`; nothing here
works out where that file is. `read_at(places)` is that read at the account's places
(`moxi_browsers.places.Places`): its config file with the environment made from the
account alone. Each call reads the file afresh, and a file that breaks the schema or a
check raises: no earlier read stands in for it.

The profile checks refuse a profile with no site, an unknown engine, a store folder
inside another profile's or shared with one, and an `extra_args` entry browsers never
passes (`extra_arg_problem`); a `deny.urls` or `challenge.urls` entry must be a
pattern `moxi_browsers.urls.parse` reads. `password_store_problem` is the one check
of `extra_args` that needs the store's state, so `open` makes it. Every refusal is a `moxi.config.ConfigError` naming
the key, the problem and the fix.
"""

from __future__ import annotations

import ipaddress
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from moxi import config

from . import urls

if TYPE_CHECKING:
    from .places import Places

MODULE = "browsers"
SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "settings.toml")
#: The engines a profile may name.
ENGINES = ("chrome", "chromium")
#: The values a Linux profile's `password_store` may take; empty leaves it to the browser.
PASSWORD_STORES = ("basic", "gnome-libsecret", "kwallet5", "kwallet6")
#: The switches `extra_args` may never hold, by name: each would announce automation, run
#: the browser headless, set how it is debugged, stand in for the system's keychain, give
#: a second store or profile folder beside the one the profile names, send its traffic
#: past the check of its network, or open a page of its own.
REFUSED_SWITCHES = frozenset({
    "app",
    "enable-automation",
    "headless",
    "host-resolver-rules",
    "profile-directory",
    "proxy-auto-detect",
    "proxy-pac-url",
    "proxy-server",
    "remote-debugging-address",
    "remote-debugging-pipe",
    "remote-debugging-port",
    "use-mock-keychain",
    "user-data-dir",
})
#: The keys a profile's table may hold.
PROFILE_KEYS = frozenset({
    "agents",
    "brand",
    "dir",
    "engine",
    "extra_args",
    "machines",
    "min_gap_s",
    "navigations_max",
    "networks",
    "note",
    "password_store",
    "retired",
    "sites",
})
#: The keys an engine's table may hold.
ENGINE_KEYS = frozenset({"path"})
#: The keys of one of a profile's `machines`.
MACHINE_KEYS = frozenset({"id", "name"})
#: The keys of one of a profile's `networks`; `label` and `link` are needed.
NETWORK_KEYS = frozenset({"at", "label", "link", "routers"})
#: The longest network label.
LABEL_MAX_CHARS = 64
#: The longest profile name; a name also names the profile's files in browsers' state.
NAME_MAX_CHARS = 64

_LINK = re.compile(r"[0-9a-f]{2}(?::[0-9a-f]{2}){3,19}")
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*")
_WINDOWS_VARIABLE = re.compile(r"%[^%]+%")
_SWITCH_PREFIXES = ("--", "-", "/")

_schema: list = []


@dataclass(frozen=True)
class Machine:
    """A computer a profile opens on: a label the person picks and the system's id."""

    name: str
    #: The system's id, the table's `id`.
    machine_id: str


@dataclass(frozen=True)
class Network:
    """A network agents may open a profile on: the router `record-network` read, by its
    link address, with the label the person gave it, the router's addresses and when it
    was recorded."""

    label: str
    #: The router's link address, lower case and colon-separated.
    link: str
    routers: tuple[str, ...] = ()
    at: str = ""


@dataclass(frozen=True)
class Profile:
    """One registered profile, as its `[profiles.<name>]` table gives it.

    `min_gap_s` and `navigations_max` are the table's own values; 0 takes the pace
    settings, which `Policy.min_gap_s` and `Policy.navigations_max` apply. `networks` holds
    the routers `record-network` recorded."""

    name: str
    engine: str
    store_dir: str
    brand: str
    sites: tuple[str, ...]
    agents: tuple[str, ...]
    machines: tuple[Machine, ...]
    networks: tuple[Network, ...]
    password_store: str
    extra_args: tuple[str, ...]
    note: str
    min_gap_s: int
    navigations_max: int
    retired: bool


@dataclass(frozen=True)
class Policy:
    """The whole config, read at one use."""

    guard_profile_open: bool
    notify_to: str
    deny_urls: tuple[str, ...]
    challenge_urls: tuple[str, ...]
    pace_min_gap_s: int
    pace_navigations_max: int
    scan_dirs: tuple[str, ...]
    #: Each engine's binary path the file names, in the file's order; "" for none.
    engine_paths: tuple[tuple[str, str], ...]
    #: The registered profiles, in the file's order, retired ones included.
    profiles: tuple[Profile, ...]

    def profile(self, name: str) -> Profile | None:
        """The profile named `name`, or None when there is none."""
        return next((p for p in self.profiles if p.name == name), None)

    def engine_path(self, engine: str) -> str:
        """The binary path the file names for `engine`, or "" for none."""
        return dict(self.engine_paths).get(engine, "")

    def min_gap_s(self, profile: Profile) -> int:
        """The least gap between two opens or navigations of `profile`, in seconds."""
        return profile.min_gap_s or self.pace_min_gap_s

    def navigations_max(self, profile: Profile) -> int:
        """The most top-level navigations in one session's hold of `profile`."""
        return profile.navigations_max or self.pace_navigations_max


def schema() -> config.Schema:
    """The module's schema, read once per process from the file beside this module."""
    if not _schema:
        _schema.append(config.Schema.from_path(SCHEMA_FILE))
    return _schema[0]


def check_text(text: str) -> None:
    """The whole check of a config file's text. Raises `moxi.config.ConfigError`."""
    _policy(config.check_text(MODULE, schema(), text), None)


def read(*, path: str | os.PathLike, env: Mapping[str, str]) -> Policy:
    """The config in the file at `path`, with `env` for the schema's overrides. A missing
    file reads every default. Raises `moxi.config.ConfigError`."""
    settings = config.load(MODULE, schema(), env=env, path=path)
    return _policy(settings, settings.file)


def read_at(places: Places) -> Policy:
    """The config at the account's places: `read` of `places.config_file` with
    `places.env`, afresh at each call. Raises `moxi.config.ConfigError` for a file that
    can't be read or breaks a check; no earlier read stands in for it."""
    return read(path=places.config_file, env=places.env)


def check_profile(policy: Policy, name: str, table: Mapping[str, object]) -> Profile:
    """The profile `table` gives as `[profiles.<name>]` beside `policy`'s others, held to
    every check the file's own read makes of it. Raises `moxi.config.ConfigError`."""
    def refuse(key, problem, fix):
        return config.ConfigError(None, key, problem, fix)

    found = _profile(name, table, refuse)
    _shared_dirs((*(one for one in policy.profiles if one.name != name), found), refuse)
    return found


def extra_arg_problem(arg: str) -> str | None:
    """Why browsers never passes `arg` to the browser, or None when it may. A switch of
    `REFUSED_SWITCHES` counts in every spelling the browser reads: after `--`, `-` or `/`
    (Windows reads that one), with or without `=value`, in any case. Any entry that isn't
    a switch is refused, as the browser opens it as a page the open wasn't granted."""
    prefix = next((p for p in _SWITCH_PREFIXES if arg.startswith(p)), "")
    name = arg[len(prefix):].split("=", 1)[0].strip().lower()
    if prefix and name in REFUSED_SWITCHES:
        return f"--{name} is a switch browsers never passes"
    if prefix not in ("--", "-") or not name:
        return "it is not a switch, so the browser would open it as a page"
    return None


def agent_listed(profile: Profile, comms: str) -> bool:
    """Whether `profile`'s `agents` list lets the agent whose session holds the comms
    name `comms` open it. An empty list lets any agent. Otherwise one entry must name
    `comms` as comms writes a name: `name` for a global one (`name@global` names it
    too), `name@scope` for a project's. `comms` "" (no name proven) matches nothing."""
    if not profile.agents:
        return True
    return bool(comms) and any(_comms_identity(one) == comms for one in profile.agents)


def _comms_identity(entry: str) -> str:
    """An `agents` entry as comms writes the name it names: a global one bare."""
    name, sep, scope = entry.strip().partition("@")
    return name if not sep or scope == "global" else f"{name}@{scope}"


def password_store_problem(profile: Profile, *, signed_in: bool) -> str | None:
    """Why `profile`'s `extra_args` can't open its store, or None: a `--password-store`
    other than the profile's own `password_store`, or `basic` for a store an account is
    signed in to under another store, whose cookies that key can't read. It needs the
    store's state, so `open` runs it, not the file's check."""
    for arg in profile.extra_args:
        prefix = next((p for p in _SWITCH_PREFIXES if arg.startswith(p)), "")
        name, _, value = arg[len(prefix):].partition("=")
        if not prefix or name.strip().lower() != "password-store":
            continue
        value = value.strip().lower()
        if profile.password_store and value != profile.password_store:
            return (f"extra_args gives --password-store={value}, but the store was signed "
                    f"in under {profile.password_store}")
        if value == "basic" and signed_in and profile.password_store != "basic":
            return ("extra_args gives --password-store=basic, but the store was signed in "
                    "under the system's own password store")
    return None


# -- the checks ----------------------------------------------------------------------------

def _policy(settings, file) -> Policy:
    def refuse(key, problem, fix):
        return config.ConfigError(file, key, problem, fix)

    min_gap_s = settings["pace.min_gap_s"]
    if min_gap_s < 0:
        raise refuse("pace.min_gap_s", f"is {min_gap_s}", "give 0 or more seconds")
    navigations_max = settings["pace.navigations_max"]
    if navigations_max < 1:
        raise refuse("pace.navigations_max", f"is {navigations_max}", "give 1 or more")
    for key in ("deny.urls", "challenge.urls"):
        for pattern in settings[key]:
            try:
                urls.parse(pattern)
            except urls.PatternError as exc:
                raise refuse(key, f"holds {pattern!r}: {exc}",
                             "write each as [host][/path][?key], such as "
                             "example.com/settings/security") from None
    for scan_dir in settings["doctor.scan_dirs"]:
        problem = _path_problem(scan_dir)
        if problem:
            raise refuse("doctor.scan_dirs", f"holds {scan_dir!r}, {problem}",
                         "give an absolute path, or one that starts with ~")
    engine_paths = _engines(settings["engines"], refuse)
    profiles = tuple(_profile(name, table, refuse)
                     for name, table in settings["profiles"].items())
    _shared_dirs(profiles, refuse)
    return Policy(
        guard_profile_open=bool(settings["guard.profile_open"]),
        notify_to=settings["notify.to"],
        deny_urls=tuple(settings["deny.urls"]),
        challenge_urls=tuple(settings["challenge.urls"]),
        pace_min_gap_s=min_gap_s,
        pace_navigations_max=navigations_max,
        scan_dirs=tuple(settings["doctor.scan_dirs"]),
        engine_paths=engine_paths,
        profiles=profiles,
    )


def _engines(table, refuse) -> tuple[tuple[str, str], ...]:
    out = []
    for engine, entry in table.items():
        key = f"engines.{engine}"
        if engine not in ENGINES:
            raise refuse(key, f"names the engine {engine!r}, which browsers doesn't know",
                         f"name one of {', '.join(ENGINES)}")
        if not isinstance(entry, Mapping):
            raise refuse(key, "is not a table", f"write it as [{key}] with path = \"...\"")
        unknown = sorted(set(entry) - ENGINE_KEYS)
        if unknown:
            raise refuse(f"{key}.{unknown[0]}", "is not a key of an engine",
                         "remove it; an engine's table holds path")
        path = entry.get("path", "")
        if not isinstance(path, str):
            raise refuse(f"{key}.path", "is not a string", "give the binary's path in quotes")
        problem = path and _path_problem(path)
        if problem:
            raise refuse(f"{key}.path", f"is {path!r}, {problem}",
                         "give an absolute path, or one that starts with ~")
        out.append((engine, path))
    return tuple(out)


def _profile(name, table, refuse) -> Profile:
    key = f"profiles.{name}"
    if not config.is_entry_name(name) or len(name) > NAME_MAX_CHARS:
        raise refuse(key, "is not a profile name",
                     f"name it with lower-case letters, digits, - and _, at most "
                     f"{NAME_MAX_CHARS} characters")
    if not isinstance(table, Mapping):
        raise refuse(key, "is not a table", f"write it as a [{key}] table")
    unknown = sorted(set(table) - PROFILE_KEYS)
    if unknown:
        raise refuse(f"{key}.{unknown[0]}", "is not a key of a profile",
                     f"remove it; a profile holds {', '.join(sorted(PROFILE_KEYS))}")

    def value(field, kind, default):
        found = table.get(field, default)
        if kind is int and isinstance(found, bool) or not isinstance(found, kind):
            raise refuse(f"{key}.{field}", f"is {found!r}, not {_KIND_WORDS[kind]}",
                         f"give {_KIND_WORDS[kind]}")
        return found

    def strings(field):
        found = value(field, list, [])
        for item in found:
            if not isinstance(item, str) or not item:
                raise refuse(f"{key}.{field}", f"holds {item!r}",
                             "give a list of non-empty strings")
        return tuple(found)

    engine = value("engine", str, "")
    if engine not in ENGINES:
        raise refuse(f"{key}.engine",
                     "is missing" if not engine else f"is {engine!r}, which browsers "
                                                     "doesn't know",
                     f"name one of {', '.join(ENGINES)}")
    store_dir = value("dir", str, "")
    problem = "it is missing" if not store_dir else _dir_problem(store_dir)
    if problem:
        raise refuse(f"{key}.dir", problem, "give the store folder's absolute path")
    sites = tuple(site.lower() for site in strings("sites"))
    if not sites:
        raise refuse(f"{key}.sites", "is empty",
                     "name at least one host the profile may open, such as example.com")
    for site in sites:
        if len(site) > 253 or not _HOST.fullmatch(site):
            raise refuse(f"{key}.sites", f"holds {site!r}, which is not a host",
                         "give a host alone, such as example.com: no scheme, path, port "
                         "or *")
    password_store = value("password_store", str, "")
    if password_store and password_store not in PASSWORD_STORES:
        raise refuse(f"{key}.password_store", f"is {password_store!r}",
                     f"give one of {', '.join(PASSWORD_STORES)}, or leave it out")
    extra_args = strings("extra_args")
    for arg in extra_args:
        problem = extra_arg_problem(arg)
        if problem:
            raise refuse(f"{key}.extra_args", f"holds {arg!r}: {problem}", "remove it")
    machines = []
    for entry in value("machines", list, []):
        if not isinstance(entry, Mapping) or set(entry) != MACHINE_KEYS or not all(
                isinstance(entry[k], str) and entry[k] for k in MACHINE_KEYS):
            raise refuse(f"{key}.machines", f"holds {entry!r}",
                         "give each machine as { name = \"...\", id = \"...\" }; moxi "
                         "browsers show NAME --machine-id prints this computer's id")
        machines.append(Machine(name=entry["name"], machine_id=entry["id"]))
    networks = [_network(entry, f"{key}.networks", refuse)
                for entry in value("networks", list, [])]
    counts = {}
    for field in ("min_gap_s", "navigations_max"):
        counts[field] = value(field, int, 0)
        if counts[field] < 0:
            raise refuse(f"{key}.{field}", f"is {counts[field]}",
                         "give 0 or more; 0 takes the pace setting")
    return Profile(
        name=name, engine=engine, store_dir=store_dir, brand=value("brand", str, ""),
        sites=sites, agents=strings("agents"), machines=tuple(machines),
        networks=tuple(networks), password_store=password_store, extra_args=extra_args,
        note=value("note", str, ""), min_gap_s=counts["min_gap_s"],
        navigations_max=counts["navigations_max"],
        retired=value("retired", bool, default=False),
    )


def _network(entry, key, refuse) -> Network:
    fix = ("record each network with moxi browsers record-network; a record is "
           "{ label = \"...\", link = \"aa:bb:cc:dd:ee:ff\", routers = [...], at = \"...\" }")
    if not isinstance(entry, Mapping) or not set(entry) <= NETWORK_KEYS or not {
            "label", "link"} <= set(entry):
        raise refuse(key, f"holds {entry!r}", fix)
    label, link = entry["label"], entry["link"]
    routers, at = entry.get("routers", []), entry.get("at", "")
    if not isinstance(label, str) or not label.strip() or len(label) > LABEL_MAX_CHARS:
        raise refuse(key, f"holds the label {label!r}",
                     f"give a label of 1 to {LABEL_MAX_CHARS} characters")
    if not isinstance(link, str) or not _LINK.fullmatch(link):
        raise refuse(key, f"holds the link address {link!r}", fix)
    if not isinstance(routers, list) or not all(_is_ip(one) for one in routers):
        raise refuse(key, f"holds the routers {routers!r}", fix)
    if not isinstance(at, str):
        raise refuse(key, f"holds the time {at!r}", fix)
    return Network(label=label, link=link, routers=tuple(routers), at=at)


def _is_ip(value) -> bool:
    try:
        ipaddress.ip_address(value)
    except (TypeError, ValueError):
        return False
    return isinstance(value, str)


def _shared_dirs(profiles, refuse) -> None:
    """Refuses two profiles on one store folder, or one inside another's."""
    for index, first in enumerate(profiles):
        for second in profiles[index + 1:]:
            a, b = _folded(first.store_dir), _folded(second.store_dir)
            if a == b:
                raise refuse(f"profiles.{second.name}.dir",
                             f"is the store of profile {first.name!r} too",
                             "give each profile a store of its own")
            for inner, outer in ((first, second), (second, first)):
                if _inside(_folded(inner.store_dir), _folded(outer.store_dir)):
                    raise refuse(f"profiles.{inner.name}.dir",
                                 f"is inside the store of profile {outer.name!r}",
                                 "give each profile a store of its own, outside every "
                                 "other")


_KIND_WORDS = {str: "a string", int: "a whole number", bool: "true or false",
               list: "a list"}


def _folded(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _inside(inner: str, outer: str) -> bool:
    try:
        return inner != outer and os.path.commonpath([inner, outer]) == outer
    except ValueError:  # different drives
        return False


def _is_absolute(path: str) -> bool:
    if os.name == "nt":
        return os.path.isabs(path) and bool(os.path.splitdrive(path)[0])
    return os.path.isabs(path)


def _variable(path: str) -> bool:
    return "$" in path or bool(_WINDOWS_VARIABLE.search(path))


def _path_problem(path: str) -> str:
    """Why `path` can't name a folder or binary in this config, or "" when it can: an
    absolute path, or one that starts with ~ (the account's home)."""
    if _variable(path):
        return "which holds a shell variable"
    if path == "~" or path.startswith(("~/", "~" + os.sep)):
        return ""
    if path.startswith("~"):
        return "which names another account's home"
    return "" if _is_absolute(path) else "which is not absolute"


def _dir_problem(path: str) -> str:
    if _variable(path):
        return f"is {path!r}, which holds a shell variable"
    return "" if _is_absolute(path) else f"is {path!r}, which is not absolute"


__all__ = [
    "ENGINES",
    "ENGINE_KEYS",
    "LABEL_MAX_CHARS",
    "MACHINE_KEYS",
    "MODULE",
    "Machine",
    "NAME_MAX_CHARS",
    "NETWORK_KEYS",
    "Network",
    "PASSWORD_STORES",
    "PROFILE_KEYS",
    "Policy",
    "Profile",
    "REFUSED_SWITCHES",
    "SCHEMA_FILE",
    "agent_listed",
    "check_profile",
    "check_text",
    "extra_arg_problem",
    "password_store_problem",
    "read",
    "read_at",
    "schema",
]
