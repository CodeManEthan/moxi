"""Claude Code's own command sandbox for a sandboxed memory snapshot seat.

A seat launched with `memory_snapshot_sandboxed` runs its shell calls in Claude Code's
sandbox, which this module writes and checks. Everything here reads; nothing writes.

**What the seat's settings say** (`sandbox_settings`), all from memory's
`sandbox_rules(run_dir)` and nothing else, each path as written and as its real path:

- `enabled` true, `failIfUnavailable` true (Claude Code exits at start-up when the sandbox
  can't start, where by default it would run commands unsandboxed), and
  `allowUnsandboxedCommands` false (it ignores the Bash tool's `dangerouslyDisableSandbox`).
- `filesystem.denyRead`: every hidden entry, the run's canary among them.
- `filesystem.allowRead`: the snapshot's opened parts and the run's own parts.
- `filesystem.allowWrite`: the run's own parts.
- `filesystem.denyWrite`: the snapshot's opened parts, every transcript entry, and every
  Claude Code settings folder in the run's clone: those memory made, and the seat's own
  working folder's `.claude` where the seat works below its clone root.

`merged` lays that block over the settings the launch already passes: its lists are
added to the launch's, and its other values win.

**What would widen the reach** (`refusals`). Lists merge across the sources Claude Code
loads, and managed settings outrank `--settings`, so the seat can't undo another source's
entry. Every source other than the seat's own block is read (`read_sources`): the
managed files and folder the documentation names for the system (and, on macOS, the
managed preferences), the server-managed settings' cached copy, the user settings in the
harness home, the project and local files in the run's clone, and the settings value the
launch passes. The managed ones are listed by `managed_paths` and `managed_files`, and a
managed preferences file is parsed by `parse_plist`, which `saved_asking` reads them by
too. A source that is there and can't be read is refused, since its keys can't
be checked. A `sandbox` key outside the set that can only narrow the filesystem reach or
leaves it alone is refused, naming the file and the key: `enabled` true,
`failIfUnavailable` true, `allowUnsandboxedCommands` false, `autoAllowBashIfSandboxed`,
`filesystem.denyRead` and `filesystem.denyWrite`, `filesystem.allowRead` and
`filesystem.allowWrite` entries that reach no hidden entry (none at, under or above one),
`credentials.files` and `credentials.envVars` entries that deny or mask, and `network`
keys other than `allowUnixSockets` and `allowAllUnixSockets`. So are an `Edit(...)` allow
rule, a `permissions.additionalDirectories` entry and an `--add-dir` that reach a hidden
entry, since Claude Code adds them to what sandboxed commands can write. So is a source's
`env` key that sets `CLAUDE_CODE_SHELL_PREFIX`, which would wrap the seat's commands, and
its hooks, with a program the sandbox doesn't know.

A sandbox path resolves by its prefix, as Claude Code's settings reference gives it: `/`
and `//` from the root, `~/` from the home folder, and `./` or none from the source's own
root (the project folder for a project file, the harness home for the user's file, the
seat's working folder for the rest). On Windows a drive after the slashes (`//C:/x`)
names that drive's path, and a path on one drive is never at, under or above one on
another. A wildcard entry is compared by the part before its first wildcard, which
reaches at least as far.
"""

from __future__ import annotations

import json
import os
import plistlib
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: The settings key Claude Code's sandbox lives under.
KEY = "sandbox"
#: A settings folder's two files Claude Code reads.
SETTINGS_FILES = ("settings.json", "settings.local.json")
#: A project's settings folder.
SETTINGS_DIR = ".claude"
#: The server-managed settings' cached copy, in the harness home.
REMOTE_CACHE = "remote-settings.json"
#: The managed settings folders, by system (`sys.platform`'s start).
MANAGED_DIRS: Mapping[str, str] = {
    "darwin": "/Library/Application Support/ClaudeCode",
    "linux": "/etc/claude-code",
    "win32": "C:\\Program Files\\ClaudeCode",
}
#: The managed preferences domain's file on macOS, beside each user's own.
MANAGED_PREFERENCES = "/Library/Managed Preferences"
PREFERENCES_DOMAIN = "com.anthropic.claudecode"
#: The scalar sandbox keys the seat writes, each with the one value another source may
#: give it.
SCALARS: Mapping[str, bool] = {
    "allowUnsandboxedCommands": False,
    "enabled": True,
    "failIfUnavailable": True,
}
#: Sandbox keys another source may set to any value.
FREE = frozenset({"autoAllowBashIfSandboxed"})
#: Filesystem lists another source may add to freely, and those whose entries may reach
#: no hidden entry.
DENY_LISTS = frozenset({"denyRead", "denyWrite"})
OPEN_LISTS = frozenset({"allowRead", "allowWrite"})
#: Network keys another source may not set: they open Unix sockets.
SOCKET_KEYS = frozenset({"allowAllUnixSockets", "allowUnixSockets"})
#: Credential lists another source may add to, and the modes their entries may take.
CREDENTIAL_LISTS = frozenset({"envVars", "files"})
CREDENTIAL_MODES = frozenset({"deny", "mask"})
_WILDCARDS = frozenset("*?[")


@dataclass(frozen=True)
class Source:
    """One settings source Claude Code loads for the seat: what it is (`label`), where
    (`path`), what it holds (`content`, None when it couldn't be read) and why not
    (`problem`), and the folder a relative path in it starts from (`root`)."""

    label: str
    path: str
    content: Mapping[str, Any] | None
    root: str
    problem: str | None = None


# -- what the seat writes -----------------------------------------------------------------

def sandbox_settings(rules: Any, *, settings_dirs: Iterable[str] = ()) -> dict[str, Any]:
    """The seat's `sandbox` settings, from memory's `SandboxRules` and the further Claude
    Code settings folders `settings_dirs` the seat's clone holds."""
    deny_write = _unique([*rules.read_only, *rules.transcripts, *rules.settings_dirs,
                          *(form for d in settings_dirs for form in both(d))])
    return {KEY: {
        "allowUnsandboxedCommands": False,
        "enabled": True,
        "failIfUnavailable": True,
        "filesystem": {
            "allowRead": _unique([*rules.read_only, *rules.read_write]),
            "allowWrite": _unique(rules.read_write),
            "denyRead": _unique(rules.hidden),
            "denyWrite": deny_write,
        },
    }}


def merged(base: Mapping[str, Any] | None, ours: Mapping[str, Any]) -> dict[str, Any]:
    """`base` with `ours` laid over it: a list in both is `base`'s entries then ours, once
    each; a mapping in both is merged the same way; any other value of ours wins."""
    out = dict(base or {})
    for key, value in ours.items():
        have = out.get(key)
        if isinstance(value, Mapping) and isinstance(have, Mapping):
            out[key] = merged(have, value)
        elif isinstance(value, list) and isinstance(have, list):
            out[key] = _unique([*have, *value])
        else:
            out[key] = value
    return out


def settings_dir_of(seat_dir: str) -> str:
    """The seat's working folder's own Claude Code settings folder."""
    return os.path.join(seat_dir, SETTINGS_DIR)


# -- every source Claude Code loads -------------------------------------------------------

def managed_paths(system: str | None = None, *, user: str | None = None) -> list[Path]:
    """The managed settings files and folder Claude Code reads on `system`, and on macOS
    the managed preferences files, whether or not they are there."""
    system = sys.platform if system is None else system
    out: list[Path] = []
    for name, top in MANAGED_DIRS.items():
        if system.startswith(name):
            out += [Path(top) / "managed-settings.json", Path(top) / "managed-settings.d"]
    if system.startswith("darwin"):
        out.append(Path(MANAGED_PREFERENCES) / f"{PREFERENCES_DOMAIN}.plist")
        if user:
            out.append(Path(MANAGED_PREFERENCES) / user / f"{PREFERENCES_DOMAIN}.plist")
    return out


def read_sources(*, seat_dir: str, settings_dirs: Iterable[str], home_dir: str | None,
                 given: Mapping[str, Any] | None = None, system: str | None = None,
                 user: str | None = None, managed: Iterable[Path] | None = None
                 ) -> list[Source]:
    """Every settings source Claude Code loads for a seat working in `seat_dir`, but the
    seat's own block: the managed ones (`managed`, else `managed_paths`), the
    server-managed cache and user settings in the harness home `home_dir`, the project
    and local files of each settings folder in `settings_dirs` and of the seat's own, and
    the launch's settings value `given`. Only the sources that are there."""
    out: list[Source] = []
    for path in managed_paths(system, user=user) if managed is None else managed:
        out += _managed(path, seat_dir)
    if home_dir:
        out += _file("server-managed cache", Path(home_dir) / REMOTE_CACHE, seat_dir)
        for name in SETTINGS_FILES:
            out += _file("user settings", Path(home_dir) / name, home_dir)
    dirs = _unique([*settings_dirs, settings_dir_of(seat_dir)])
    for settings_dir in dirs:
        for name in SETTINGS_FILES:
            out += _file("project settings", Path(settings_dir) / name,
                         os.path.dirname(os.path.normpath(settings_dir)))
    if given is not None:
        out.append(Source("the launch's settings value", "--settings", dict(given), seat_dir))
    return out


def managed_files(path: Path) -> tuple[list[Path], OSError | None]:
    """The files one of `managed_paths` stands for, and the error that kept a folder from
    being listed (else None): for the `managed-settings.d` folder its `.json` files in
    name order, the order Claude Code merges them in, none when the folder isn't there;
    for any other path the path itself, there or not."""
    if not path.name.endswith(".d"):
        return [path], None
    if not os.path.lexists(path):
        return [], None
    try:
        names = sorted(n for n in os.listdir(path) if n.endswith(".json"))
    except OSError as exc:
        return [], exc
    return [path / n for n in names], None


def parse_plist(data: bytes) -> Any:
    """The managed preferences file's bytes `data` as a property list; raises what
    `plistlib.loads` raises on a bad one."""
    return plistlib.loads(data)


def _managed(path: Path, root: str) -> list[Source]:
    if path.suffix == ".plist":
        return _plist(path, root)
    files, exc = managed_files(path)
    if exc is not None:
        return [Source("managed settings", str(path), None, root,
                       f"its folder can't be read ({exc.strerror or exc})")]
    return [s for file in files for s in _file("managed settings", file, root)]


def _file(label: str, path: Path, root: str) -> list[Source]:
    if not os.path.lexists(path):
        return []
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        return [Source(label, str(path), None, root, f"it can't be read ({exc.strerror or exc})")]
    except ValueError as exc:
        return [Source(label, str(path), None, root, f"it isn't JSON ({exc})")]
    if not isinstance(content, dict):
        return [Source(label, str(path), None, root, "it isn't a JSON object")]
    return [Source(label, str(path), content, root)]


def _plist(path: Path, root: str) -> list[Source]:
    label = "managed preferences"
    if not os.path.lexists(path):
        return []
    try:
        data = path.read_bytes()
    except OSError as exc:
        return [Source(label, str(path), None, root, f"it can't be read ({exc.strerror or exc})")]
    try:
        content = parse_plist(data)
    except Exception as exc:  # noqa: BLE001 -- plistlib raises several kinds on a bad file
        return [Source(label, str(path), None, root, f"it isn't a property list ({exc})")]
    if not isinstance(content, dict):
        return [Source(label, str(path), None, root, "it isn't a dictionary")]
    return [Source(label, str(path), content, root)]


# -- what would widen the reach -----------------------------------------------------------

def refusals(sources: Iterable[Source], rules: Any, *, home: str,
             seat_dir: str, add_dirs: Sequence[str] = ()) -> list[str]:
    """Each way the `sources` or the launch's `add_dirs` would widen what the seat's
    sandboxed commands reach past memory's `SandboxRules`, as a line naming the file and
    the key; empty when none would. `home` is the account's home folder, which `~`
    names."""
    hidden = tuple(rules.hidden)
    out: list[str] = []
    for source in sources:
        where = f"{source.label} {source.path}"
        if source.content is None:
            out.append(f"{where}: {source.problem}, so its sandbox keys can't be checked")
            continue
        out += [f"{where}: {line}" for line in _sandbox(source, hidden, home)]
        out += [f"{where}: {line}" for line in _permissions(source, hidden, home, seat_dir)]
        out += [f"{where}: {line}" for line in _env(source)]
    for added in add_dirs:
        if _reaches(_resolve(str(added), root=seat_dir, home=home), hidden):
            out.append(f"--add-dir {added} reaches a folder the sandbox hides")
    return out


def _env(source: Source) -> list[str]:
    from .common import SHELL_PREFIX_ENV

    assert source.content is not None
    found = source.content.get("env")
    if not isinstance(found, Mapping):
        return []
    value = found.get(SHELL_PREFIX_ENV)
    if value is None or (isinstance(value, str) and not value.strip()):
        return []
    return [f"env.{SHELL_PREFIX_ENV} sets a shell-call prefix, which would wrap the seat's "
            "commands with a program the sandbox doesn't know"]


def _sandbox(source: Source, hidden: tuple[str, ...], home: str) -> list[str]:
    assert source.content is not None
    found = source.content.get(KEY)
    if found is None:
        return []
    if not isinstance(found, Mapping):
        return [f"{KEY} is not an object"]
    out: list[str] = []
    for key, value in found.items():
        name = f"{KEY}.{key}"
        if value is None:
            continue
        if key in SCALARS:
            if value is not SCALARS[key]:
                out.append(f"{name} is {json.dumps(value)}; the seat needs "
                           f"{json.dumps(SCALARS[key])}")
        elif key in FREE:
            continue
        elif key == "filesystem":
            out += _filesystem(value, source, hidden, home)
        elif key == "network":
            if not isinstance(value, Mapping):
                out.append(f"{name} is not an object")
            else:
                out += [f"{name}.{k} opens Unix sockets to sandboxed commands"
                        for k in value if k in SOCKET_KEYS and value[k]]
        elif key == "credentials":
            out += _credentials(value)
        elif _empty(value):
            continue
        else:
            out.append(f"{name} would widen what sandboxed commands reach, or is a key "
                       "the seat doesn't know")
    return out


def _filesystem(value: Any, source: Source, hidden: tuple[str, ...], home: str) -> list[str]:
    name = f"{KEY}.filesystem"
    if not isinstance(value, Mapping):
        return [f"{name} is not an object"]
    out: list[str] = []
    for key, entries in value.items():
        if entries is None or key in DENY_LISTS:
            continue
        if key in OPEN_LISTS:
            if not isinstance(entries, list):
                out.append(f"{name}.{key} is not a list")
                continue
            for entry in entries:
                if not isinstance(entry, str) or _reaches(
                        _resolve(entry, root=source.root, home=home), hidden):
                    out.append(f"{name}.{key} entry {json.dumps(entry)} reaches a "
                               "folder the sandbox hides")
        elif not _empty(entries):
            out.append(f"{name}.{key} would widen what sandboxed commands reach, or is a "
                       "key the seat doesn't know")
    return out


def _credentials(value: Any) -> list[str]:
    name = f"{KEY}.credentials"
    if not isinstance(value, Mapping):
        return [f"{name} is not an object"]
    out: list[str] = []
    for key, entries in value.items():
        if entries is None:
            continue
        if key not in CREDENTIAL_LISTS:
            if not _empty(entries):
                out.append(f"{name}.{key} would widen what sandboxed commands reach, or "
                           "is a key the seat doesn't know")
            continue
        if not isinstance(entries, list) or not all(
                isinstance(e, Mapping) and e.get("mode") in CREDENTIAL_MODES
                for e in entries):
            out.append(f"{name}.{key} holds an entry that neither denies nor masks")
    return out


def _permissions(source: Source, hidden: tuple[str, ...], home: str,
                 seat_dir: str) -> list[str]:
    assert source.content is not None
    found = source.content.get("permissions")
    if not isinstance(found, Mapping):
        return []
    out: list[str] = []
    for rule in found.get("allow") or ():
        spec = _edit_path(rule)
        if spec is None:
            continue
        places = ([_resolve(spec[1:], root="/", home=home)] if spec.startswith("//") else
                  [_resolve(spec, root="/", home=home),
                   _resolve("." + spec, root=source.root, home=home)]
                  if spec.startswith("/") else
                  [_resolve(spec, root=seat_dir, home=home)])
        if any(_reaches(place, hidden) for place in places):
            out.append(f"permissions.allow rule {json.dumps(rule)} lets sandboxed commands "
                       "write a folder the sandbox hides")
    for entry in found.get("additionalDirectories") or ():
        if not isinstance(entry, str) or _reaches(
                _resolve(entry, root=source.root, home=home), hidden):
            out.append(f"permissions.additionalDirectories entry {json.dumps(entry)} "
                       "reaches a folder the sandbox hides")
    return out


def _edit_path(rule: Any) -> str | None:
    """The path of an `Edit(...)` rule, None for any other rule or a bare `Edit`."""
    if not isinstance(rule, str):
        return None
    text = rule.strip()
    if not (text.startswith("Edit(") and text.endswith(")")):
        return None
    return text[len("Edit("):-1].strip() or None


def _empty(value: Any) -> bool:
    return value in ([], {}, "", False)


# -- paths ------------------------------------------------------------------------------

def _resolve(entry: str, *, root: str, home: str) -> str:
    """A sandbox path `entry` as an absolute path, cut before its first wildcard."""
    text = entry.strip()
    rest = text.lstrip("/")
    if text.startswith("/") and os.path.splitdrive(rest)[0]:
        text = rest  # on Windows, `//C:\x` names C:\x itself
    elif text.startswith("//"):
        text = "/" + rest
    if text == "~" or text.startswith("~/"):
        text = os.path.join(home, text[2:])
    elif not os.path.isabs(text):
        text = os.path.join(root, text[2:] if text.startswith("./") else text)
    parts = []
    for part in Path(text).parts:
        if _WILDCARDS & set(part):
            break
        parts.append(part)
    return os.path.normpath(os.path.join(*parts)) if parts else os.sep


def _reaches(path: str, hidden: Iterable[str]) -> bool:
    """Whether `path`, as written or as its real path, is at, under or above a hidden
    entry."""
    forms = both(path)
    for top in hidden:
        for form in forms:
            if _within(form, top) or _within(top, form):
                return True
    return False


def _within(path: str, top: str) -> bool:
    """True when `path` is `top` or lies under it; False on another drive."""
    try:
        rel = os.path.relpath(os.path.normpath(path), os.path.normpath(top))
    except ValueError:  # on Windows, two drives have no relative path
        return False
    return rel != os.pardir and not rel.startswith(os.pardir + os.sep)


def both(path: str) -> tuple[str, ...]:
    """`path` as written (absolute) and as its real path, once each."""
    written = os.path.normpath(os.path.abspath(path))
    try:
        real = os.path.realpath(written)
    except (OSError, ValueError):
        real = written
    return tuple(dict.fromkeys((written, real)))


def _unique(items: Iterable[Any]) -> list[Any]:
    out: list[Any] = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


__all__ = [
    # keep-sorted start
    "CREDENTIAL_LISTS",
    "CREDENTIAL_MODES",
    "DENY_LISTS",
    "FREE",
    "KEY",
    "MANAGED_DIRS",
    "MANAGED_PREFERENCES",
    "OPEN_LISTS",
    "PREFERENCES_DOMAIN",
    "REMOTE_CACHE",
    "SCALARS",
    "SETTINGS_DIR",
    "SETTINGS_FILES",
    "SOCKET_KEYS",
    "Source",
    "both",
    "managed_files",
    "managed_paths",
    "merged",
    "parse_plist",
    "read_sources",
    "refusals",
    "sandbox_settings",
    "settings_dir_of",
    # keep-sorted end
]
