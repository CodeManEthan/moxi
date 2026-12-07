"""Which projects the chat may read now, and every root that blocks.

`look(chat, secrets)` reads projects' list once and gives a `View`:

**Served.** Each key of `chat.read`, in its order, matched to projects ignoring case as
projects matches keys, is served when projects holds a project of that key, the chat
redaction leaves the key unchanged, and its root passes the root rules (`open_served`):
its path as projects stores it, `~` expanded, then resolved strictly with every link and
junction followed, is absolute and local (no UNC or device path), a folder that exists,
not a file-system or drive root, not the user's home folder and not a folder holding it,
with no part starting with `.` and no path `is_secret_path` names. A key that fails is
left out of every answer and named, with why, in `problems`.

**Blocking.** The roots that judge a path wherever they hold it: every served root, and
the root of every project `chat.blocked` names that projects holds and whose root
resolves, served or not. Each carries the kit's code-tree test (`filekit.code_tree`) with
that project's own globs and the defaults its `chat.unblock` lifts.

**Problems** are the `projects` status row's warnings and failures: a `chat.read` key not
served, with why; a `chat.blocked` or `chat.unblock` key that names no project, whose
root doesn't resolve, or whose project neither holds nor lies in a served root, so it
blocks or lifts nothing now; a `chat.unblock` name that another blocking root holding the
project's root blocks, so it lifts nothing there; a served root inside a folder another blocking project
blocks; a served root in a per-user app folder (`AppData` on Windows, `~/Library` on
macOS); and a root a root rule refuses, which fails the row.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field

from .. import api as projects_api
from .. import settings
from .host import KIT

#: How a status-row problem weighs.
WARN, FAIL = "warn", "fail"

_SEPARATORS = re.compile(r"[\\/]+")


@dataclass(frozen=True)
class Problem:
    """One line of the `projects` row: its `level` (`warn` or `fail`) and `text`."""

    level: str
    text: str


@dataclass
class View:
    """The chat's projects at one call: `served`, each served key's root by the key
    folded, in `chat.read`'s order; `blocking`, every root that blocks; `problems`, the
    status row's lines; and the kit's `secrets`."""

    secrets: object
    served: dict[str, object] = field(default_factory=dict)
    blocking: list = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)

    def root(self, key: object):
        """The served root of `key`, matched ignoring case, or None."""
        return self.served.get(key.casefold()) if isinstance(key, str) else None

    def roots(self) -> list:
        """Every served root, in `chat.read`'s order."""
        return list(self.served.values())

    def rules(self, root):
        """The kit's rules for a call that names `root`."""
        return KIT.Rules(self.secrets, root, self.blocking)


def _parts(path: str) -> list[str]:
    return [p for p in _SEPARATORS.split(path) if p]


def _is_unc(path: str) -> bool:
    """Whether `path` is a UNC or device path (`\\\\server\\share`, `//server/share`,
    `\\\\?\\`, `\\\\.\\`)."""
    return path[:2] in ("\\\\", "//", "\\/", "/\\")


def _identities_up(path: str) -> set[tuple[int, int]]:
    """The identities of `path` and of every folder above it, resolved."""
    out = set()
    current = os.path.realpath(path)
    while True:
        try:
            out.add(KIT.identity_of(os.stat(current)))
        except OSError:
            pass
        parent = os.path.dirname(current)
        if parent == current:
            return out
        current = parent


def app_dirs(env: Mapping[str, str] | None = None) -> list[str]:
    """The per-user folders where apps keep their settings and tokens under names with no
    dot: `%APPDATA%` and `%LOCALAPPDATA%` on Windows, `~/Library` on macOS."""
    env = os.environ if env is None else env
    if os.name == "nt":
        return [env[name] for name in ("APPDATA", "LOCALAPPDATA") if env.get(name)]
    if sys.platform == "darwin":
        return [os.path.join(os.path.expanduser("~"), "Library")]
    return []


def in_app_dir(root) -> bool:
    """Whether the root `root` is a per-user app folder, lies inside one or holds one,
    decided by identity."""
    above = _identities_up(root.path)
    for app_dir in app_dirs():
        try:
            resolved = os.path.realpath(app_dir, strict=True)
            ident = KIT.identity_of(os.stat(resolved))
        except (OSError, ValueError):
            continue
        if ident in above or root.identity in _identities_up(resolved):
            return True
    return False


def open_served(project, names, secrets):
    """The root of `project` as the chat may read it, with the blocked test `names`; or
    `Problem`, why it isn't served. Raises `filekit.RedactionOff`."""
    key = project.key
    given = os.path.expanduser(project.root)
    if _is_unc(given):
        return Problem(FAIL, f"{key}'s root is a UNC or device path, which is never served")
    try:
        root = KIT.open_root(given, names=names, label=key)
    except KIT.Refused:
        return Problem(WARN, f"{key} isn't served: its root is missing, isn't a folder or "
                             "can't be resolved")
    if _is_unc(root.path):
        return Problem(FAIL, f"{key}'s root is a UNC or device path, which is never served")
    if os.path.dirname(root.path) == root.path:
        return Problem(FAIL, f"{key}'s root is a file-system or drive root, which is never "
                             "served")
    if root.identity in _identities_up(os.path.expanduser("~")):
        return Problem(FAIL, f"{key}'s root is the home folder or holds it, which is never "
                             "served")
    if any(p.startswith(".") for p in (*_parts(given), *_parts(root.path))):
        return Problem(FAIL, f"{key}'s root has a part starting with ., which is never "
                             "served")
    if secrets.is_secret(given) or secrets.is_secret(root.path):
        return Problem(FAIL, f"{key}'s root is a path secrets keeps out, which is never "
                             "served")
    return root


def _by_folded(table: Mapping[str, tuple[str, ...]]) -> dict[str, tuple[str, ...]]:
    return {name.casefold(): items for name, items in table.items()}


def look(chat: settings.Chat, secrets) -> View:
    """The chat's projects now, by `chat` (`settings.read()`), judged with the kit's
    `secrets`. Raises `filekit.RedactionOff`."""
    view = View(secrets)
    try:
        listed = projects_api.list_projects()
    except projects_api.ProjectsError as exc:
        view.problems.append(Problem(FAIL, f"projects' list can't be read: {exc}"))
        listed = []
    by_key = {p.key.casefold(): p for p in listed}
    blocked = _by_folded(chat.blocked)
    unblock = _by_folded(chat.unblock)

    def names_of(folded_key: str):
        return KIT.code_tree(blocked.get(folded_key, ()), unblock.get(folded_key, ()))

    for key in chat.read:
        folded_key = key.casefold()
        if folded_key in view.served:
            continue
        project = by_key.get(folded_key)
        if project is None:
            view.problems.append(Problem(WARN, f"{key} isn't served: no project has that "
                                               "key"))
            continue
        if secrets.redact(project.key) != project.key:
            view.problems.append(Problem(WARN, "a key in chat.read isn't served: the chat "
                                               "redaction would change it"))
            continue
        got = open_served(project, names_of(folded_key), secrets)
        if isinstance(got, Problem):
            view.problems.append(got)
            continue
        view.served[folded_key] = got
    view.blocking = list(view.served.values())
    held = {}
    for name in chat.blocked:
        folded_key = name.casefold()
        project = by_key.get(folded_key)
        if project is None:
            view.problems.append(Problem(WARN, f"chat.blocked names {name}, which no "
                                               "project has; its globs block nothing"))
            continue
        if folded_key in view.served:
            continue
        try:
            root = KIT.open_root(os.path.expanduser(project.root),
                                 names=names_of(folded_key), label=project.key)
        except KIT.Refused:
            view.problems.append(Problem(WARN, f"chat.blocked names {name}, whose root "
                                               "doesn't resolve; its globs block nothing"))
            continue
        view.blocking.append(root)
        held[folded_key] = root
    for folded_key, root in held.items():
        if not _meets_served(view, root):
            view.problems.append(Problem(WARN, f"chat.blocked names {root.label}, which no "
                                               "served project holds or lies in; its "
                                               "globs block nothing now"))
    for name in chat.unblock:
        folded_key = name.casefold()
        if folded_key not in by_key:
            view.problems.append(Problem(WARN, f"chat.unblock names {name}, which no "
                                               "project has; it lifts nothing"))
        elif folded_key not in view.served and folded_key not in held:
            view.problems.append(Problem(WARN, f"chat.unblock names {name}, which isn't "
                                               "served or named in chat.blocked; it lifts "
                                               "nothing now"))
        else:
            _warn_void_lifts(view, view.served.get(folded_key) or held[folded_key], name,
                             chat.unblock[name])
    for root in view.roots():
        _warn_placement(view, root)
    return view


def _meets_served(view: View, root) -> bool:
    """Whether `root` holds a served root or lies in one."""
    above = _identities_up(root.path)
    return any(s.identity in above or root.identity in _identities_up(s.path)
               for s in view.roots())


def _warn_void_lifts(view: View, root, name: str, lifted) -> None:
    """Warn of each name in `lifted` (`name`'s `chat.unblock` entry) that another
    blocking root holding `root` blocks there, so the lift has no effect below it."""
    rules = view.rules(root)
    for holder, below in rules.holders(root.path):
        if holder is root or not below:
            continue
        for lift in lifted:
            if rules.names_block(holder, (*below, lift), is_dir=True):
                view.problems.append(Problem(WARN, f"chat.unblock names {name}, but "
                                                   f"{holder.label} holds its root and "
                                                   f"blocks {lift}; it lifts nothing "
                                                   "there"))


def _warn_placement(view: View, root) -> None:
    rules = view.rules(root)
    for holder, below in rules.holders(root.path):
        if holder is root or not below:
            continue
        if rules.names_block(holder, below, is_dir=True):
            view.problems.append(Problem(WARN, f"{root.label}'s root lies in a folder "
                                               f"{holder.label} blocks; nothing in it can "
                                               "be read"))
    if in_app_dir(root):
        view.problems.append(Problem(WARN, f"{root.label}'s root lies in the folder where "
                                           "apps keep their settings and tokens; check its "
                                           "blocked names"))


__all__ = ["FAIL", "Problem", "View", "WARN", "app_dirs", "in_app_dir", "look",
           "open_served"]
