"""An agent's own folder: a folder under the agents folder and a project of kind `agent` at
it, made together and taken back together (the API's interface 4).

The agents folder is the one projects' setting `agents_dir` names. With no setting there is
no agents folder, and nothing is made: no default, no guess from other projects, nothing
under the home folder unasked. A folder is made only inside the agents folder, and the
agents folder itself only when it is absent and its parent is a folder: its parents are
never made, so an unplugged drive or a typing mistake doesn't grow a tree.

`make_agent_project(key)` checks everything before it makes anything, in this order:
ui's check that a page's write lands where the user's terminal writes (with `from_page`;
the places compared are projects' own and those of every contribution that loads), the
name (`rules.check_key`), the agents folder (by `agents_dir()`'s code, the filesystem asked
in the act's own thread), the add's plan
(`contributions.plan_add`, with kind `agent` and the root `<agents folder>/<key>`: the
contributions' defaults and the kind's checks apply), then whether the name is taken: by
a project whose key is the same ignoring case, by a project with that root, or by any
entry of the agents folder whose name is the same ignoring case, on every system, a file
or a broken link included, so the folder can move to a system that ignores case. Then it
writes, each write claiming its name by itself: the agents folder when it is absent, by
one `os.mkdir` (one that another act made a moment ago is used as it is); the agent's
folder, by one `os.mkdir` that fails when the name exists; the row, by the store's unique
key inside its transaction. The checks before give better words; they never keep two acts
apart. When the folder or the row fails, what this call made goes again, the agent's
folder first, then the agents folder; an interrupt too is undone, then raised again.

No `git init` is run, as `moxi projects add --kind agent --create` runs it: an agents
folder often lies inside a repository (a notes folder, say), where a second one hides its
files from the outer one, and a plain folder can be taken back by `os.rmdir`. The
questions other modules put at an add are not put, and no preset answer is acted on:
they are about a repository of the project's own, and an answer writes to it, which can't
be taken back. A contribution whose defaults raise stops the act before anything is made.

`take_back(made)` undoes one `make_agent_project`. The row goes, in one write, only while
it equals the row that call wrote in every field; then the agent's folder goes by
`os.rmdir`, and the agents folder when that call made it. A folder is never removed with
what is in it. A row changed since, or a store that can't be written, keeps the row and
its folder both, since a project whose folder is gone is worse than both. Each thing that
stays is one sentence of the answer; the agents folder staying is none, as another
agent's folder may be in it by now. Other modules' `refuse_remove` is not asked: the row
is seconds old, and a changed one stays anyway.

Every refusal is a `Refused` (or the store's `Busy`) whose `reason` and `fix` are
sentences a page shows as they are; a contribution's own refusal or fault, and the page
check's line, keep their own words.
"""

from __future__ import annotations

import errno
import os
import sqlite3

from moxi import names
from moxi.config import ConfigError

from . import api, pagecheck, pagestat, rules, settings, store
from . import contributions as _contributions
from .api import AgentsDir, Busy, MadeProject, NotFound, Project, ProjectsError
from .errors import Refused

#: The kind of an agent's own project.
KIND = "agent"
#: The hint of a name the portable-name rule refuses.
NAME_RULE = ("Use letters, digits, '.', '_' and '-', starting with a letter or a digit and "
             "not ending with '.'.")
_SETTINGS = "Settings, under Projects"


def _sentence(text: str) -> str:
    """`text` ending with a stop."""
    text = text.rstrip()
    return text if text.endswith((".", "!", "?")) else f"{text}."


def _config_why(exc: ConfigError) -> str:
    return f"{exc.key} {exc.problem}" if isinstance(exc.key, str) and exc.key else str(
        exc.problem)


def _os_why(exc: OSError) -> str:
    return exc.strerror or type(exc).__name__


# --- the agents folder ---------------------------------------------------------------------

#: What `_what_at` answers for a link whose target isn't there, beside `pagestat`'s words.
LINK_TO_NOTHING = "link-to-nothing"


def _what_at(path: str) -> str | None:
    """What is at `path`, by `pagestat`'s words, or `LINK_TO_NOTHING` for a link (a
    junction on Windows included) to something that isn't there, such as a drive that
    isn't connected."""
    found = pagestat._what(os.stat, path)
    if found == pagestat.MISSING and os.path.lexists(path):
        return LINK_TO_NOTHING
    return found


#: The threads that ask the filesystem for `agents_dir()`, within `pagestat.BOUND_S`.
_POOL = pagestat.Pool(ask=_what_at, name="moxi-projects-agents-dir")


def agents_dir() -> AgentsDir:
    """Where a new agent's own folder would go now: the agents folder the setting names,
    whether it is there, and why it can't be used, if it can't. It asks the filesystem
    through a `pagestat.Pool` of its own, so it answers within a quarter second on a mount
    that hangs. Writes nothing; never raises a refusal."""
    return _agents_dir(_POOL.look)


def _look_now(paths: list[str]) -> dict[str, str | None]:
    """What is at each of `paths`, by `_what_at`'s words, asked now in this thread: an act
    that makes a folder there waits on the filesystem in any case, and a `look` another
    act's `stat` of the same path is still out for reads None."""
    return {path: _what_at(path) for path in paths}


def _agents_dir(look) -> AgentsDir:
    """`agents_dir()`'s answer, the filesystem asked through `look`."""
    try:
        path = settings.agents_dir()
    except ConfigError as exc:
        return AgentsDir(path=None, exists=False,
                         reason=_sentence("The agents folder can't be read from projects' "
                                          f"settings: {_config_why(exc)}"),
                         fix=f"Correct it in {_SETTINGS}.")
    if path is None:
        return AgentsDir(path=None, exists=False,
                         reason="No agents folder is set, so Moxi has no place for this "
                                "agent's folder.",
                         fix=f"Name one in {_SETTINGS}.")
    parent = os.path.dirname(path)
    found = look([path, parent])
    here = found.get(path)
    if here == pagestat.DIR:
        return AgentsDir(path=path, exists=True, reason=None, fix=None)
    if here == pagestat.OTHER:
        return AgentsDir(path=path, exists=False,
                         reason=f"The agents folder {path} is not a folder.",
                         fix=f"Name another in {_SETTINGS}.")
    if here == LINK_TO_NOTHING:
        return AgentsDir(path=path, exists=False,
                         reason=f"The agents folder {path} is a link to a folder that isn't "
                                "there.",
                         fix=f"Connect its drive, or name another in {_SETTINGS}.")
    if here == pagestat.MISSING:
        above = found.get(parent)
        if above == pagestat.DIR and parent != path:
            return AgentsDir(path=path, exists=False, reason=None, fix=None)
        if above is not None:
            return AgentsDir(path=path, exists=False,
                             reason=f"The agents folder {path} isn't there, and neither is "
                                    "the folder it would go in.",
                             fix="Make that folder or connect its drive, or name another "
                                 f"in {_SETTINGS}.")
    return AgentsDir(path=path, exists=False,
                     reason=f"The agents folder {path} can't be read now.",
                     fix="Check its drive and your access to it, or name another in "
                         f"{_SETTINGS}.")


# --- the refusals --------------------------------------------------------------------------

def _no_name() -> Refused:
    return Refused("An agent needs a name.", "Give it one.")


def _bad_name(key: object) -> Refused:
    fault = names.portable_fault(key) or "it is not a portable name"
    return Refused(f"The name {key} can't be a folder's name on every system: {fault}.",
                   NAME_RULE)


def _taken_by_project(key: str, owner: str) -> Refused:
    return Refused(f"The name {key} is taken by the project {owner}.", "Pick another name.")


def _taken_by_entry(entry: str, *, is_dir: bool) -> Refused:
    """The refusal of a name the agents folder's `entry` holds; only a folder (a link to
    one included) can be added on the Projects page."""
    return Refused(f"The agents folder already holds {entry}, and Moxi leaves what it "
                   "didn't make alone.",
                   "Pick another name, or add that folder yourself on the Projects page."
                   if is_dir else "Pick another name.")


def _not_made(path: str, exc: OSError) -> Refused:
    return Refused(f"The folder {path} could not be made: {_os_why(exc)}.",
                   f"Check your access to {os.path.dirname(path)}, or name another in "
                   f"{_SETTINGS}.")


def _in_use(exc: Busy) -> Busy:
    """`exc` in the words a page shows for a store locked past the wait."""
    said = Busy(exc.path)
    said.reason = "The projects list is in use by another process."
    said.fix = "Try again in a moment."
    said.args = (f"{said.reason} {said.fix}",)
    return said


def check_inside(agents: str, root: str) -> None:
    """Refuse a root that is not a folder directly in the agents folder `agents`. The
    name rule already keeps a key from naming one elsewhere; this holds it again."""
    if os.path.normcase(os.path.dirname(root)) != os.path.normcase(agents) or \
            os.path.basename(root) in ("", os.curdir, os.pardir):
        raise Refused(f"The name {os.path.basename(root) or root} can't be a folder's name "
                      "on every system: it would not be a folder in the agents folder.",
                      NAME_RULE)


# --- make ----------------------------------------------------------------------------------

def _check_name(key: object) -> str:
    if not isinstance(key, str) or not key.strip():
        raise _no_name()
    try:
        return rules.check_key(key)
    except Refused:
        raise _bad_name(key) from None


def _check_free(key: str, root: str, agents: str, *, exists: bool) -> None:
    """Refuse a name a project, a project's root or an entry of the agents folder holds
    already, ignoring case. A read; the writes claim the name again."""
    try:
        listed = api.list_projects()
    except Busy as exc:
        raise _in_use(exc) from exc
    for project in listed:
        if project.key.casefold() == key.casefold():
            raise _taken_by_project(key, project.key)
    for project in listed:
        if rules.same_root(project.root, root):
            raise _taken_by_project(key, project.key)
    if not exists:
        return
    try:
        entries = os.listdir(agents)
    except OSError as exc:
        raise Refused(f"The agents folder {agents} can't be read now.",
                      "Check its drive and your access to it, or name another in "
                      f"{_SETTINGS}.") from exc
    for entry in sorted(entries):
        if entry.casefold() == key.casefold():
            raise _taken_by_entry(entry, is_dir=os.path.isdir(os.path.join(agents, entry)))


def _rmdir(path: str) -> OSError | None:
    """Take away the folder `path`, empty, by `os.rmdir` alone; the error when it stays,
    None when it went or was gone."""
    try:
        os.rmdir(path)
    except FileNotFoundError:
        return None
    except OSError as exc:
        return exc
    return None


def make_agent_project(key: str, *, from_page: bool = False) -> MadeProject:
    """The folder `key` under the agents folder and the project `key` of kind `agent` at
    it, made together (the module doc). Raises `Refused` or `Busy` with sentences in
    `reason` and `fix`, a contribution's `Broken`, or the store's `Unreadable`, with
    nothing this call made left."""
    found = _contributions.load()
    if from_page:
        said = pagecheck.line(("projects", *(c.module for c in found.loaded)))
        if said is not None:
            raise Refused(said)
    key = _check_name(key)
    place = _agents_dir(_look_now)
    if place.reason is not None or place.path is None:
        raise Refused(place.reason or "No agents folder is set.", place.fix)
    agents = place.path
    root = os.path.join(agents, key)
    check_inside(agents, root)
    planned = _contributions.plan_add(key, kind=KIND, root=root, contributions=found)
    root = str(planned.row["root"])
    check_inside(agents, root)
    _check_free(key, root, agents, exists=place.exists)
    made_agents_dir = False
    if not place.exists:
        try:
            os.mkdir(agents)
            made_agents_dir = True
        except FileExistsError:
            pass  # another act made it a moment ago
        except OSError as exc:
            raise _not_made(agents, exc) from exc

    def undo_agents_dir() -> None:
        if made_agents_dir:
            _rmdir(agents)

    try:
        os.mkdir(root)
    except FileExistsError as exc:
        undo_agents_dir()
        raise _taken_by_entry(key, is_dir=os.path.isdir(root)) from exc
    except BaseException as exc:
        undo_agents_dir()
        if isinstance(exc, OSError):
            raise _not_made(root, exc) from exc
        raise

    def insert(conn: sqlite3.Connection) -> Project:
        taken = conn.execute("SELECT key FROM projects WHERE key = ?", (key,)).fetchone()
        if taken is not None:
            raise _taken_by_project(key, taken[0])
        for owner, stored in conn.execute("SELECT key, root FROM projects"):
            if rules.same_root(stored, root):
                raise _taken_by_project(key, owner)
        return planned.insert(conn)

    try:
        project = store.write(insert)
    except BaseException as exc:
        _rmdir(root)
        undo_agents_dir()
        if isinstance(exc, Busy):
            raise _in_use(exc) from exc
        raise
    return MadeProject(project=project, made_agents_dir=made_agents_dir,
                       warnings=tuple(planned.warnings))


# --- take back -----------------------------------------------------------------------------

def _project_stays(key: str, why: str) -> str:
    return (f"The project {key} is still in projects: {why.rstrip('.')}. Remove it on the "
            "Projects page.")


def _root_stays(path: str, why: str) -> str:
    return (f"The folder {path} is still there: {why.rstrip('.')}. Remove it yourself if "
            "you don't need it.")


def _root_why(exc: OSError) -> str:
    if exc.errno in (errno.ENOTEMPTY, errno.EEXIST):
        return "it isn't empty"
    return _os_why(exc)


#: What the one write of `take_back` found.
_DELETED, _GONE, _CHANGED = "deleted", "gone", "changed"


def take_back(made: MadeProject) -> tuple[str, ...]:
    """Undo `made`, one `make_agent_project`: the row while it is as written, then the
    agent's folder, then the agents folder when that call made it (the module doc).
    Returns a sentence for each thing that stays; empty when nothing does."""
    project = made.project
    root = project.root

    def delete(conn: sqlite3.Connection) -> str:
        try:
            now = store.project(conn, project.key)
        except NotFound:
            return _GONE
        if now != project:
            return _CHANGED
        store.delete(conn, now.key)
        return _DELETED

    try:
        outcome = store.write(delete)
    except (ProjectsError, OSError) as exc:
        why = ("the projects list is in use by another process" if isinstance(exc, Busy)
               else getattr(exc, "reason", None) or _os_why(exc))
        return (_project_stays(project.key, why),
                _root_stays(root, "its project is still there"))
    if outcome == _CHANGED:
        return (_project_stays(project.key, "it has changed since it was made"),
                _root_stays(root, "its project is still there"))
    left: list[str] = []
    stayed = _rmdir(root)
    if stayed is not None:
        left.append(_root_stays(root, _root_why(stayed)))
    elif made.made_agents_dir:
        _rmdir(os.path.dirname(root))
    return tuple(left)


__all__ = ["KIND", "NAME_RULE", "agents_dir", "check_inside", "make_agent_project",
           "take_back"]
