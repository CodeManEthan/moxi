"""The handlers of projects' page (`moxi_projects.page` declares the routes).

Each is a plain function, which loopback's base runs off the event loop on its threads,
so every store call, contribution and `git init` here runs off the loop. None calls
`moxi.aio.offload` itself: a worker thread has no loop to offload from.

`/api/questions` lists the questions an add or set at a typed path would put. The Add
panel shows its questions as fields. Both writes accept `answers` and list unanswered
questions in `asked`.

**Reads** call the read API's functions (`list_projects`, `get`, `kinds`) and the remove
status read, and never write; `/api/github-account` and `/api/github-name` ask `gh`
(`moxi_projects.github_new`), each within its own 5 seconds. `/api/github` gives the GitHub repo one project's root
names, asked of git through `pagestat.github`, which waits at most its own bound and
never holds up another read. The list adds whether each root is a directory now, asked
through `pagestat`, which never lets a read wait on a hung mount past its bound, the home
folder this server places and whether notes is installed. `/api/folder` says what is at
a typed path for the Add panel: whether it is a directory, a git repository and empty
(through `pagestat` too), the project it is in by `for_path` and how, and the key it would
make. `/api/new-folder` gives what a form that makes a new project's folder starts from:
the projects folder the setting `projects_dir` names, this server's home folder and the
separator this system's paths use. `/api/browse` lists the folders in one folder under
Browse's roots for the Add form, resolving and listing on a bounded pool of its own
(`moxi_projects.browse`). `/api/remove-check` gathers what a remove would be refused with now, as the remove
asks it, without removing. `/api/where` names the store file this server reads and the
git a create would run, since the page server takes the browser shell's environment and
not the terminal's, and the two can differ. Its `note` is the line a write would be
refused with now (below), or null.

**The terminal comparison.** Before anything else, the key lookup included, every write
route (add, with or without create, set, agents add, agents remove, remove, the GitHub
repo's making and the save of the projects folder) asks `pagecheck.line()`: ui's check, over the store file, the home
folder and the folders of every contribution the route consults, placed once from the
core's record of the user's last run in a terminal and once from this server's
environment. The save of the projects folder consults no contribution; it compares
projects' own folders, the config folder it writes among them. A difference, no record,
or no ui check to ask is a 422 at once, whose text says what differs and the fix; nothing
is made or written, a remove keeps no row for it, and a repeat is answered the same. An
add, a set and a remove load the contributions once and hand the act the same ones they
compared. This server never records.

**Acts** call the acts the verbs call, with the body's values as the verb's flags:
`acts.add`, `acts.set_fields`, `acts.add_agent`, `acts.remove_agent` and `acts.remove`;
`/api/github-create`, which no verb makes, calls `github_new.create` after the
comparison, as a write route does.
Each refuses before it makes anything, as the verb does. Paths must be absolute: a
relative one is refused, because this server's working directory is not the user's
terminal's. A leading `~` or `~/` (on Windows `~\\` too) in a root or a notes root is
expanded, only once the terminal comparison has passed and only with the home folder
`moxi.paths.home()` places, the resolver the comparison itself placed the home with; the
comparison refuses while that home differs from the terminal's, so the expansion is the
terminal's own. `~user`, and a `~` path while nothing places the home, are left as sent
and refused as not absolute. `/api/projects-dir` saves the setting `projects_dir` through
`moxi.config.set_value`, the write `moxi config set projects projects_dir` makes, with
the path expanded the same way and made normal; a path that is relative, `~user`, or a
`~` path while nothing places the home is refused in the setting's words, and so is
whatever the config refuses. Besides the terminal comparison, the one change from the
verb is a create's bound: `git init` and the first commit together get `GIT_TIMEOUT`, 20
seconds, so a mint that hangs answers, with its message naming what is
left and how to finish, inside the shell's 30 second deadline for an act.

**A refusal** is answered as the verb's exit code says: exit 1, 2 and 3 are a 422 whose
text is the reason and the fix, and a store locked past the wait (exit 75) is a 409, try
again. A create refused for want of git also names the lasting fix, since the shell's
PATH is the service manager's.

**The packages a project's agents aren't told about** (`packages.left_out_by_project`) are the
operator's alone to change. `/api/packages` lists the packages that have a text at an
agent's start, as turns' start plan names them now: each module with a `start` row,
whether or not `start.order` holds it, the launcher's own left out, since a launch that
leaves its text out is refused; none without turns, or with one that can't say. Each
comes with the two lines of its announcement and whether the agents of the project `key`
are told about it. `/api/packages-set` writes one project's list, after the terminal
comparison and only for a request that carries ui's person mark, which the shell gives a
page opened from the operator's own terminal. The mark is read through ui at interface 4
for that one question (`page_person`), while the page itself runs on interface 3: a ui
too old for 4, or a mark that can't be read, counts as no mark. Without it the write is
a 422 with `NO_MARK`, and the list's read says so beforehand (`changeable`, `note`). This
guides agents that follow their rules; it is not a security boundary.

**Remove** is a plain act: the page's own step in place is the confirmation, and the
body carries `job`, 32 hexadecimal characters the page mints for each press. It answers
the outcome at once. What a remove comes to is kept in the store under its `job` for a
day (`acts.record_status`): removed, or refused for a reason about the project
(associated agents, a contribution's sentences, a contribution that won't load or raises,
the key not in the store). The store keeps the first outcome under a `job` and ignores a
second, and the handler always answers the kept row, so a repeat of a `job`, presses sent
at once and a restart all answer the first outcome; a `job` kept for another project is a
422. A refusal that is the store's own (newer than this code, unreadable, locked, or no
store file yet) can't be kept there, so it is answered at once by the map above, and
nothing is written. `/api/remove-status?job=` reads a kept outcome again, for a page
whose answer was lost. A remove that was made also lets go of what is kept under the
project's key (`acts.remove`); what it could not clear is in that one answer's
`warnings`, and is not kept.
"""

from __future__ import annotations

import os
import re
import shutil
from typing import Any

import moxi.config
import moxi.modules
import moxi.names
import moxi.paths

from moxi_projects import (acts, api, contributions, github_new, pagecheck, pagestat, rules,
                           settings, store)
from moxi_projects import browse as _browse
from moxi_projects.api import DEFAULT_KIND, Busy, Project, ProjectsError
from moxi_projects.errors import NoGit
from moxi_projects.page import lb

#: How long a create from the page lets `git init` and the first commit run together, in
#: seconds. With the mkdir, the
#: kill and reap after a timeout and the row's write, the answer still comes inside the
#: shell's 30 second deadline for an act. The verb keeps `acts.GIT_TIMEOUT`.
GIT_TIMEOUT = 20

#: What a remove under a `job` already kept for another project is told.
KEY_REUSED = "this job was used for another request"
#: A remove's `job`: hexadecimal characters, this many, which the page mints per press.
JOB_CHARS = 32
_JOB = re.compile(f"[0-9a-f]{{{JOB_CHARS}}}")

#: ui's interface that has the person mark of a page request.
UI_MARK_INTERFACE = 4
#: The refusal of a change of a project's packages from a page without the person mark,
#: and the note its list carries.
NO_MARK = ("Which packages a project's agents are told about is for the operator to "
           "change, and this page was signed in from a run that isn't the operator's own "
           "terminal. Open the page with `moxi ui open` there.")
#: Who the core's settings history names for a list the page wrote.
PAGE_BY = "projects page"
#: The harness whose start plan is read for the packages list, which is one for all.
PLAN_HARNESS = "claude"
#: The launcher's entry in a start plan, which the list never shows.
LAUNCHER = "launcher"
#: What turns' start plan says of a module that has a `start` row and is not on
#: `start.order`: it has a text, so it is listed.
OFF_ORDER = "registers a start row but is not on start.order"


def _answer(exc: ProjectsError) -> Exception:
    """The page's answer to a refusal: 409 for a store locked past the wait (exit 75),
    else 422, with the reason and the fix. A refusal whose fix repeats its reason is
    the core's, and the page gives that text once."""
    text = (f"{exc.reason}; fix: {exc.fix}" if exc.fix and exc.fix != exc.reason
            else exc.reason)
    if isinstance(exc, Busy):
        return lb.Conflict(text)
    return lb.Refused(text)


def _compare(found: contributions.Contributions | None = None) -> None:
    """Refuse the write, 422, while ui's check finds this server would write elsewhere
    than the user's terminal, or can't tell. `found` is the contributions the route
    consults (none for an agent's add or remove)."""
    said = pagecheck.line(() if found is None else (c.module for c in found.loaded))
    if said is not None:
        raise lb.Refused(said)


def _compare_own() -> None:
    """Refuse a write of projects' own config, 422, as `_compare` does, with projects'
    folders, the config folder among them, compared beside the store and the home."""
    said = pagecheck.line((settings.MODULE,))
    if said is not None:
        raise lb.Refused(said)


def _project(project: Project) -> dict[str, Any]:
    return project.as_dict()


# -- reads ----------------------------------------------------------------------------------

#: A root's `exists`, from what `pagestat.look` found there.
_EXISTS = {pagestat.DIR: True, pagestat.OTHER: False, pagestat.MISSING: False, None: None}


def _home() -> str | None:
    """This server's home folder as `moxi.paths.home()` places it, or None when nothing
    places one."""
    try:
        return str(moxi.paths.home())
    except LookupError:
        return None


def projects(call: Any) -> dict[str, Any]:
    """`GET /api/projects[?kind=K]`: every project, by key, as `moxi projects list`, each
    with `exists`; `home` and `notes_installed`. Each root's `stat` goes through
    `pagestat.look`, so the read never waits on the filesystem past its bound."""
    try:
        found = api.list_projects(call.query.get("kind"))
    except ProjectsError as exc:
        raise _answer(exc) from None
    seen = pagestat.look(p.root for p in found)
    return {"projects": [{**_project(p), "exists": _EXISTS[seen[p.root]]} for p in found],
            "home": _home(), "notes_installed": contributions.notes_present()}


def project(call: Any) -> dict[str, Any]:
    """`GET /api/project?key=K`: one project, as `moxi projects show K`; 422 for no such
    key."""
    try:
        return {"project": _project(api.get(call.query["key"]))}
    except ProjectsError as exc:
        raise _answer(exc) from None


def github(call: Any) -> dict[str, Any]:
    """`GET /api/github?key=K`: the `owner/name` K's root names, or null, through
    `pagestat.github`; 422 for no such key."""
    try:
        found = api.get(call.query["key"])
    except ProjectsError as exc:
        raise _answer(exc) from None
    return {"github": pagestat.github(found.root)}


def github_account(call: Any) -> dict[str, Any]:
    """`GET /api/github-account`: the account `gh` is signed in to on github.com, or
    null, within `github_new.READ_S`, and whether an installed package offers the check
    for a public repo."""
    return {"account": github_new.account(timeout_s=github_new.READ_S),
            "public_check": contributions.load().offers_mark_public}


def github_name(call: Any) -> dict[str, Any]:
    """`GET /api/github-name?name=N`: whether the signed-in account has a repo named N on
    github.com, `yes`, `no` or `unknown`, within `github_new.READ_S`."""
    name = call.query["name"]
    return {"name": name, "state": github_new.name_state(name, timeout_s=github_new.READ_S)}


def github_create(call: Any) -> dict[str, Any]:
    """`POST /api/github-create`: make project `key`'s GitHub repo, named by its key, and
    connect its folder, within `github_new.CREATE_S` (`github_new.create`), after the
    terminal comparison. With `public` and `public_check`, the check for a public repo is
    switched on through the contributions' `mark_public`; when no package offers it,
    nothing is asked for. 422 for no such key."""
    found = contributions.load()
    _compare(found)
    body = call.body
    try:
        project = api.get(body["key"])
    except ProjectsError as exc:
        raise _answer(exc) from None
    visibility = body["visibility"]
    asked = (visibility == "public" and bool(body.get("public_check", False))
             and found.offers_mark_public)
    mark = (lambda repo: found.mark_public(project, repo)) if asked else None
    outcome = github_new.create(project.root, project.key, visibility=visibility,
                                mark=mark, timeout_s=github_new.CREATE_S)
    return github_new.answer_of(outcome, root=project.root, visibility=visibility,
                                asked=asked)


#: The separators that may follow a leading `~`: `/` everywhere, and a backslash too on Windows.
_TILDE_SEPS = ("/", "\\") if os.name == "nt" else ("/",)


def expand_tilde(path: str, home: str | None) -> str | None:
    """`path` with a leading `~` or `~<separator>` taken as `home`; `path` itself when it
    has no leading `~`; None for `~user`, or for a `~` path while `home` is None."""
    if not path.startswith("~"):
        return path
    rest = path[1:]
    if rest and not rest.startswith(_TILDE_SEPS):
        return None
    if home is None:
        return None
    return os.path.join(home, rest.lstrip("".join(_TILDE_SEPS))) if rest else home


def _same(a: str, b: str) -> bool:
    return os.path.normcase(a) == os.path.normcase(b)


def _under(path: str, root: str) -> bool:
    base = os.path.normcase(root)
    return os.path.normcase(path).startswith(base.rstrip(os.sep) + os.sep)


def _identity(path: str) -> tuple[int, int] | None:
    """The file `path` names, as its device and inode, or None when it can't be read."""
    try:
        found = os.stat(path)
    except (OSError, ValueError):
        return None
    return found.st_dev, found.st_ino


def _how(path: str, root: str) -> str:
    """How `path` stands to the project `for_path` found it in, whose root is `root`:
    `root`, `inside`, else `worktree`. Compared as written and as resolved, since
    `for_path` matches a symlinked spelling too; then by file identity, the path and each
    of its parents against the root, so a spelling in another case on a disk that ignores
    case (macOS's, Windows') is the root or inside it too."""
    root = os.path.normpath(root)
    spellings = [(path, root), (os.path.realpath(path), os.path.realpath(root))]
    if any(_same(a, b) for a, b in spellings):
        return "root"
    if any(_under(a, b) for a, b in spellings):
        return "inside"
    wanted = _identity(root)
    if wanted is None:
        return "worktree"
    if _identity(path) == wanted:
        return "root"
    here = os.path.dirname(path)
    while True:
        if _identity(here) == wanted:
            return "inside"
        parent = os.path.dirname(here)
        if parent == here:
            return "worktree"
        here = parent


_AT_PATH_NONE = dict.fromkeys(("path", "exists", "has_git", "is_empty", "project", "how",
                               "key", "taken"))
#: `<path>/.git` exists, as a directory or a worktree's file.
_GIT = {pagestat.DIR: True, pagestat.OTHER: True, pagestat.MISSING: False, None: None}


def at_path(call: Any) -> dict[str, Any]:
    """`GET /api/folder?path=P`: what the Add panel says under its folder field (the
    route's shape says each field). A read: no write, no `mkdir`, no git process. The two
    `stat`s and the look for a first entry go through `pagestat.look_dir`, together under
    the list's bound. Finding the project the path is in and how touches the path again, unbounded, so it runs only once the path's own
    `stat` has answered: one that hangs (a mount that doesn't answer) leaves `project` and
    `how` null rather than hold this server's thread."""
    typed = expand_tilde(call.query["path"], _home())
    if typed is None or "\0" in typed or not os.path.isabs(typed):
        return dict(_AT_PATH_NONE)
    path = os.path.normpath(typed)
    seen, seen_git, is_empty = pagestat.look_dir(path)
    exists = _EXISTS[seen]
    try:
        key = rules.check_key(os.path.basename(path))
    except ProjectsError:
        key = None
    try:
        found = api.for_path(path) if seen is not None else None
        taken = (None if key is None else
                 any(p.key.casefold() == key.casefold() for p in api.list_projects()))
    except ProjectsError:
        found = taken = None
    return {"path": path, "exists": exists,
            "has_git": None if exists is False else _GIT[seen_git],
            "is_empty": is_empty,
            "project": found.key if found else None,
            "how": _how(path, found.root) if found else None,
            "key": key, "taken": taken}


def _new_dir() -> dict[str, Any]:
    try:
        parent = settings.projects_dir()
    except moxi.config.ConfigError:
        parent = None
    return {"parent": parent, "home": _home(), "separator": os.sep}


def new_dir(call: Any) -> dict[str, Any]:
    """`GET /api/new-folder`: `parent`, the projects folder the setting `projects_dir`
    names, null when it isn't set or projects' config can't be read; `home`; and
    `separator`, the one this system's paths use. A read: it makes nothing."""
    return _new_dir()


#: A root's `state` in Browse's answer, from what `pagestat.look` found there.
_ROOT_STATE = {pagestat.DIR: "up", pagestat.OTHER: "gone", pagestat.MISSING: "gone",
               None: "unknown"}
#: What Browse says of a folder it can't list.
BROWSE_PROBLEMS = {
    _browse.GONE: "That folder isn't there.",
    _browse.UNREADABLE: "That folder can't be read.",
    "slow": "That folder didn't answer in time, so it isn't listed. Try again in a moment.",
    "none": "None of the folders Browse lists can be read now.",
}
#: What Browse refuses a path with: one with a `..` part, not absolute or holding a NUL;
#: one outside every root, as written or once its links are resolved.
BROWSE_BAD = "That path can't be listed. Give a whole path, with no .. part."
BROWSE_OUTSIDE = ("That folder is outside the folders Browse lists, so it isn't read. "
                  "moxi config set projects browse.roots --add DIR adds one.")


def browse(call: Any) -> dict[str, Any]:
    """`GET /api/browse[?path=P]`: the folders in P, or in the first root that is a
    directory now when P is absent or empty, with Browse's roots (`moxi_projects.browse`,
    and the route's shape says each field). A read: it makes nothing. 422 for a path it
    refuses."""
    found, note = _browse.roots(_home())
    seen = _browse.states(found)
    rows = [{"path": root, "state": _ROOT_STATE[seen[root]]} for root in found]
    answer: dict[str, Any] = {"roots": rows, "note": note, "path": None, "root": None,
                              "crumbs": [], "folders": [], "more": 0, "problem": None}
    typed = call.query.get("path") or ""
    if typed == "":
        asked_dir = next((row["path"] for row in rows if row["state"] == "up"), None)
        if asked_dir is None:
            return {**answer, "problem": BROWSE_PROBLEMS["none"]}
    else:
        if "\0" in typed or not os.path.isabs(typed) or _browse.has_up(typed):
            raise lb.Refused(BROWSE_BAD)
        asked_dir = os.path.normpath(typed)
    root = _browse.inside_any(asked_dir, found)
    if root is None:
        raise lb.Refused(BROWSE_OUTSIDE)
    parts = _browse.parts_below(asked_dir, root) or ()
    answer.update(path=asked_dir, root=root, crumbs=[
        {"name": name, "path": path} for name, path in _browse.crumbs(root, parts)])
    read = _browse.look(asked_dir, found)
    if read is None:
        return {**answer, "problem": BROWSE_PROBLEMS["slow"]}
    if read.state == _browse.OUTSIDE:
        raise lb.Refused(BROWSE_OUTSIDE)
    if read.state != _browse.LISTED:
        return {**answer, "problem": BROWSE_PROBLEMS[read.state]}
    shown = read.names[:_browse.LIST_MAX]
    return {**answer, "folders": [{"name": name, "path": os.path.join(asked_dir, name)}
                                  for name in shown],
            "more": len(read.names) - len(shown)}


def questions(call: Any) -> dict[str, Any]:
    """Preview questions for the project fields typed so far. A comma-separated
    `changed` lists the fields of a set. Otherwise `create` can preview an add's mint.
    A path this server can't take answers no questions."""
    query = call.query
    typed = expand_tilde(query["path"], _home())
    if typed is None or "\0" in typed or not os.path.isabs(typed):
        return {"questions": []}
    found = contributions.load()
    kind = query.get("kind") or DEFAULT_KIND
    changed = query.get("changed")
    mint = None
    if changed is None and query.get("create"):
        try:
            mint = found.kind(kind, "add").kind.mint
        except ProjectsError:
            mint = None
    fields: dict[str, object] = {
        "key": query.get("key", ""), "root": os.path.normpath(typed), "kind": kind,
        "lead": query.get("lead") or None, "notes_root": None, "mint": mint,
    }
    if changed is not None:
        fields["changed"] = [name for name in map(str.strip, changed.split(",")) if name]
    put, _warnings = found.questions(fields)
    return {"questions": [q.as_dict() for q in put]}


def _answers(sent: Any) -> dict[tuple[str, str], str] | None:
    """The body's `answers`, each `module.key=value`, keyed by `(module, key)`; refused
    when one isn't of that shape."""
    if sent is None:
        return None
    out: dict[tuple[str, str], str] = {}
    for item in sent:
        name, eq, value = item.partition("=")
        module, dot, key = name.rpartition(".")
        if not eq or not dot or not module or not contributions.QUESTION_KEY.fullmatch(key):
            raise lb.Refused(f"the answer {item!r} is not module.key=value")
        out[(module, key)] = value
    return out


def kinds(call: Any) -> dict[str, Any]:
    """`GET /api/kinds`: the kinds and what can't be used, as `moxi projects kinds`."""
    found = api.kinds()
    return {"found": [{"name": k.name, "doc": k.doc, "module": k.module, "mint": k.mint}
                      for k in found.found],
            "broken": [{"module": module, "reason": reason}
                       for module, reason in found.broken]}


def where(call: Any) -> dict[str, Any]:
    """`GET /api/where`: the store file this server acts on, the git a create would run
    here, or null, and `note`, the line an add, a set or a remove would be refused with
    now, or null."""
    found = contributions.load()
    return {"store": store.path(), "git": shutil.which("git"),
            "note": pagecheck.line(c.module for c in found.loaded)}


def page_person() -> bool:
    """Whether the request this thread answers carries ui's person mark. Any failure, a
    ui without the mark among them, is no mark."""
    try:
        found = moxi.modules.load("ui", interface=UI_MARK_INTERFACE)
        return bool(found.ok) and found.api.person() is True
    except Exception:  # noqa: BLE001 - a mark that can't be read is no mark
        return False


def start_packages() -> list[str]:
    """The names of the packages that have a text at an agent's start now, sorted: each
    module turns' start plan asks, and each it names as having a `start` row off
    `start.order`; the launcher's own left out. Empty without turns, with a turns that
    won't load, and with a plan that can't be read."""
    if not moxi.modules.available("turns"):
        return []
    try:
        found = moxi.modules.load("turns")
        if not found.ok:
            return []
        plan = found.api.start_plan(PLAN_HARNESS)
        asked = [entry.name for entry in plan.entries if entry.kind == "listener"]
        off_order = [name for name, why in plan.skipped if why == OFF_ORDER]
    except Exception:  # noqa: BLE001 - a plan that can't be read lists nothing
        return []
    return sorted(name for name in {*asked, *off_order}
                  if moxi.names.is_module_name(name) and name != LAUNCHER)


def packages(call: Any) -> dict[str, Any]:
    """`GET /api/packages[?key=K]`: the packages that have a text at an agent's start
    (`start_packages`), each with its announcement's `short_summary` and `summary` and
    `ticked`, false for one project K's list leaves out (K matched ignoring case, and
    needing no project yet); every one ticked without `key`. `changeable` and `note` say
    whether this request may change the list, and `left_out` is the whole list K's entry
    holds, names the answer doesn't show among them. 422 when projects' config can't be
    read."""
    key = call.query.get("key")
    try:
        left_out = () if not key else api.packages_left_out(key)
    except ProjectsError as exc:
        raise _answer(exc) from None
    rows = []
    for name in start_packages():
        found = moxi.modules.announced(name)
        rows.append({"name": name, "short_summary": found.short_summary or "",
                     "summary": found.summary or "", "ticked": name not in left_out})
    marked = page_person()
    return {"packages": rows, "changeable": marked, "note": None if marked else NO_MARK,
            "left_out": list(left_out)}


def remove_check(call: Any) -> dict[str, Any]:
    """`GET /api/remove-check?key=K`: what a remove of K would be refused with now, by the
    tests `acts.remove` makes, every one gathered rather than the first: the associated
    agents, then each contribution's refusal, or its fault. 422 for no such key. Each
    contribution reads locally only, by its contract, so this writes nothing."""
    try:
        found = api.get(call.query["key"])
    except ProjectsError as exc:
        raise _answer(exc) from None
    refusals = []
    if found.associated:
        refusals.append({"module": "projects", "fix": None,
                         "sentence": store.refuse_held_by_agents(found).reason})
    refusals += [{"module": module, "sentence": sentence, "fix": fix}
                 for module, sentence, fix in contributions.load().remove_check(found)]
    return {"key": found.key, "refusals": refusals}


def remove_status(call: Any) -> dict[str, Any]:
    """`GET /api/remove-status?job=<job>`: what the remove pressed under `job` came to,
    for a page whose answer to the remove was lost; 422 for a `job` no remove is kept
    under (an outcome is kept for a day)."""
    try:
        kept = acts.remove_status(call.query["job"])
    except ProjectsError as exc:
        raise _answer(exc) from None
    if kept is None:
        raise lb.Refused("no remove request is kept under this job; an outcome is kept "
                         "for a day")
    return _status(kept)


# -- acts -----------------------------------------------------------------------------------

def _no_git_fix(body: dict) -> str:
    """The lasting fix for a create refused for want of git on this server's PATH: the
    terminal command for the same add, with every flag the body sent, each value quoted
    for the shell."""
    words = ["moxi projects add", acts._quote(body["key"]), "--root",
             acts._quote(body["root"]) if body.get("root") is not None else "DIR"]
    if body.get("kind") not in (None, DEFAULT_KIND):
        words += ["--kind", acts._quote(body["kind"])]
    if body.get("lead") is not None:
        words += ["--lead", acts._quote(body["lead"])]
    if body.get("notes_root") is not None:
        words += ["--notes-root", acts._quote(body["notes_root"])]
    return ("this page's server looks git up on the PATH the browser shell was started "
            "with, not your terminal's: set PATH in the service manager's environment and "
            "restart the shell with `moxi ui stop`, or run "
            f"`{' '.join(words)} --create` in a terminal")


#: The fields of an add or a set whose leading `~` is expanded.
_PATH_FIELDS = ("root", "notes_root")


def _expand_homes(body: dict) -> dict:
    """`body` with a leading `~` in its root and notes root expanded by `expand_tilde`,
    with the home `moxi.paths.home()` places. Call it only after `_compare` passed. A
    value it can't expand (`~user`, or no home) is left as sent, for the act to refuse."""
    out = dict(body)
    for name in _PATH_FIELDS:
        value = body.get(name)
        if not isinstance(value, str) or not value.startswith("~"):
            continue
        expanded = expand_tilde(value, _home())
        if expanded is not None:
            out[name] = expanded
    return out


def add(call: Any) -> dict[str, Any]:
    """`POST /api/add`: `moxi projects add`, with `create` its `--create`, under the
    page's `git init` bound, and `answers` the answers to its questions. `warnings` holds
    what the add went ahead without: a contribution skipped since it won't load, or an
    answer that failed, each with the fix. `asked` names each question no answer was sent
    for, with the command that sets it later; nothing is turned on for it."""
    found = contributions.load()
    _compare(found)
    body = _expand_homes(call.body)
    answers = _answers(body.get("answers"))
    try:
        added = acts.add(body["key"], root=body.get("root"),
                         kind=body.get("kind", DEFAULT_KIND), lead=body.get("lead"),
                         notes_root=body.get("notes_root"),
                         create=bool(body.get("create", False)), contributions=found,
                         git_timeout=GIT_TIMEOUT, answers=answers)
    except NoGit as exc:
        raise lb.Refused(f"{exc.reason}; fix: {exc.fix}; or, for good, "
                         f"{_no_git_fix(body)}") from None
    except ProjectsError as exc:
        raise _answer(exc) from None
    return _written(added)


def _dir_refused(path: str) -> Exception:
    return lb.Refused(f"projects_dir cannot be the path {path!r}; fix: give an absolute "
                      "path, or one starting with ~/")


def save_projects_dir(call: Any) -> dict[str, Any]:
    """`POST /api/projects-dir`: `moxi config set projects projects_dir PATH`, with a
    leading `~` in `path` expanded as an add's root is, after the terminal comparison, and
    the path made normal. The folder itself is not looked at, and nothing is made. Answers
    as `/api/new-folder` does, with the folder now saved."""
    _compare_own()
    sent = call.body["path"]
    path = expand_tilde(sent, _home())
    if path is None or "\0" in path or not os.path.isabs(path):
        raise _dir_refused(sent)
    try:
        moxi.config.set_value(settings.MODULE, "projects_dir", os.path.normpath(path),
                              by="ui")
    except moxi.config.ConfigError as exc:
        raise lb.Refused(str(exc)) from None
    return _new_dir()


def set_fields(call: Any) -> dict[str, Any]:
    """`POST /api/set`: `moxi projects set`; `no_lead` and `no_notes_root` are its
    `--no-lead` and `--no-notes-root`. `answers` takes the same entries as an add."""
    found = contributions.load()
    _compare(found)
    body = _expand_homes(call.body)
    answers = _answers(body.get("answers"))
    changes: dict[str, str | None] = {}
    for name in ("root", "kind"):
        if body.get(name) is not None:
            changes[name] = body[name]
    for name in ("lead", "notes_root"):
        clear = bool(body.get(f"no_{name}", False))
        if body.get(name) is not None and clear:
            raise lb.Refused(f"name a {name.replace('_', ' ')} or clear it, not both; "
                             f"fix: send {name} or no_{name}")
        if body.get(name) is not None:
            changes[name] = body[name]
        elif clear:
            changes[name] = None
    try:
        written = acts.set_fields(body["key"], contributions=found, answers=answers, **changes)
    except ProjectsError as exc:
        raise _answer(exc) from None
    return _written(written)


def _written(written: acts.Written) -> dict[str, Any]:
    return {"project": _project(written.project), "notes": list(written.notes),
            "warnings": list(written.warnings), "asked": list(written.asked)}


def agents_add(call: Any) -> dict[str, Any]:
    """`POST /api/agents-add`: `moxi projects agents add KEY NAME`."""
    _compare()
    try:
        return {"project": _project(acts.add_agent(call.body["key"], call.body["name"]))}
    except ProjectsError as exc:
        raise _answer(exc) from None


def agents_remove(call: Any) -> dict[str, Any]:
    """`POST /api/agents-remove`: `moxi projects agents remove KEY NAME`."""
    _compare()
    try:
        return {"project": _project(acts.remove_agent(call.body["key"], call.body["name"]))}
    except ProjectsError as exc:
        raise _answer(exc) from None


def set_left_out(call: Any) -> dict[str, Any]:
    """`POST /api/packages-set`: make `left_out` the packages the agents of project `key`
    aren't told about, in projects' setting `packages.left_out_by_project`; empty leaves the project
    no entry. After the terminal comparison it is refused, 422 with `NO_MARK`, for a
    request without ui's person mark, and nothing is asked of anyone. 422 too for no such
    project, a name no package could have and a config that refuses the write; 409 while
    the config file stays locked or keeps changing. Answers the key as stored and the
    list as kept now."""
    _compare()
    if not page_person():
        raise lb.Refused(NO_MARK)
    try:
        found = api.get(call.body["key"])
    except ProjectsError as exc:
        raise _answer(exc) from None
    try:
        settings.write_left_out(found.key, call.body["left_out"], by=PAGE_BY)
        kept = settings.left_out_of(settings.read_packages_left_out(), found.key)
    except moxi.config.ConfigError as exc:
        text = f"{exc.problem}; fix: {exc.fix}" if exc.fix else str(exc.problem)
        if exc.exit_code == 75:
            raise lb.Conflict(text) from None
        raise lb.Refused(text) from None
    return {"key": found.key, "left_out": list(kept)}


def _status(kept: dict) -> dict[str, Any]:
    """A kept remove outcome as the `STATUS` shape gives it, with no `warnings`."""
    return {"job": kept["job"], "project": kept["project"], "created": kept["created"],
            "state": kept["state"], "key": kept["key"], "reason": kept.get("reason"),
            "fix": kept.get("fix"), "sentences": list(kept.get("sentences") or []),
            "exit_code": kept.get("exit_code"), "warnings": []}


def _kept(job: str, key: str) -> dict[str, Any] | None:
    """The outcome kept under `job`, answered as `STATUS`; None when none is kept. 422
    when it was kept for another project (compared ignoring case)."""
    try:
        kept = acts.remove_status(job)
    except ProjectsError as exc:
        raise _answer(exc) from None
    if kept is None:
        return None
    if kept["project"].casefold() != key.casefold():
        raise lb.Refused(KEY_REUSED)
    return _status(kept)


def remove(call: Any) -> dict[str, Any]:
    """`POST /api/remove`: `moxi projects remove KEY`, keyed by `job`, which the page
    mints for each press of its remove button; answered at once, as `STATUS`.

    A plain act: the page's own step is the confirmation. What the remove came to is kept
    under `job` (`acts.record_status`), and the store keeps only the first outcome under
    a `job`. So the handler answers the row kept under `job`, never its own result: a
    repeat of a `job` finds that row and acts no more; two presses sent at once under one
    `job` both reach `acts.remove`, the second meets the first's delete and records
    nothing over its row, and both answer the first outcome. A `job` kept for another
    project is a 422. A refusal the store keeps is a 200 whose `state` is `refused`; one
    that is the store's own (newer, unreadable, locked, no store yet) is answered as the
    map above says, and keeps nothing.

    The terminal comparison comes first, before the kept row is looked up: while it
    refuses, a repeat is refused too, though `/api/remove-status` still reads the kept
    outcome.

    `warnings` is what this remove could not clear of what is kept under the project's
    key; a repeat of the `job` has none."""
    found = contributions.load()
    _compare(found)
    key, job = call.body["key"], call.body["job"]
    if not _JOB.fullmatch(job):
        raise lb.Refused(f"a remove's job is {JOB_CHARS} hexadecimal characters; fix: mint "
                         "one per press")
    kept = _kept(job, key)
    if kept is not None:
        return kept
    warnings: list[str] = []
    try:
        acts.remove(key, contributions=found, record=acts.record_status(job),
                    say=warnings.append)
    except ProjectsError as exc:
        # A refusal the store kept has its row; any other is answered here.
        kept = _kept(job, key)
        if kept is None:
            raise _answer(exc) from None
        return kept
    kept = _kept(job, key)
    if kept is None:
        raise lb.Refused("the remove was made, but its outcome can't be read back; fix: "
                         "read the list again")
    return {**kept, "warnings": warnings}


__all__ = ["GIT_TIMEOUT", "JOB_CHARS", "KEY_REUSED", "NO_MARK", "UI_MARK_INTERFACE", "expand_tilde",
           "projects", "project", "at_path", "kinds", "new_dir", "questions", "where", "packages",
           "page_person", "start_packages", "remove_check", "remove_status", "add",
           "save_projects_dir", "set_fields",
           "set_left_out", "agents_add", "agents_remove", "remove"]
