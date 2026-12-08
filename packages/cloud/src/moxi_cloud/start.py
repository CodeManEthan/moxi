"""The start, behind `api.start` and `moxi cloud start`: get a project's data ready on your
machine, then make the session's link.

`start(key=..., root=..., task=..., how=...)` refuses inside a cloud session, without
git, for a `how` other than `link` or `cli`, and unless exactly one of `key` and `root`
is given. The project is the top of the git work tree `root` is in, or the projects
key's root (with projects installed); its `origin` must name a GitHub `owner/name`
(`moxi_cloud.github`). That `owner/name` picks its repos row, whose `problem` refuses.
The data repos are the loadout repo (the row's override, else the module key) and the
row's `memory_repo`, each when set.

Then, in order, each step's lines:

1. `loadout`: the loadout folder (loadout's `source`) is current on GitHub when it has
   no uncommitted change to a tracked file and its `HEAD` is the tip of the loadout
   repo's default branch or an ancestor of it: `git ls-remote --symref <remote> HEAD`,
   `git fetch <remote> <branch>`, `git merge-base --is-ancestor HEAD FETCH_HEAD`. A folder
   dirty, with commits GitHub lacks, or with no remote for the repo gets a `warning`
   with the fix: `moxi loadout push` when loadout's push is on, else the git push,
   which no secrets scan checks. A fetch that fails is `not-checked` with git's line.
   Nothing is pushed.
2. `memory export`: with memory installed, on a system memory runs on, and a
   `memory_repo` set, memory's export of the project's root (interface 3's `export`);
   memory's lines, a `warning` when it failed, and the start goes on.
3. `notes`: the session gets no notes.

With `how="link"` the result's `link` is `https://claude.ai/code?repositories=<project>,
<data repos>`, with `environment=` (the row's, else the module key's) and `prompt=`
(the task) when set, each value URL-encoded. `how="cli"` goes to `_start_cli`.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import quote, urlencode

from . import clones, git, github, repos, session
from .api import (CLI, DONE, HOWS, LINK, NOT_CHECKED, SKIPPED, WARNING, Line, Started)
from .settings import Cloud
from .setup import NOTES_LINE

#: Where a session starts.
CODE_URL = "https://claude.ai/code"
#: The remote forms the project's origin may take, for the refusal.
REMOTE_FORMS = ("https://github.com/<owner>/<name>, git@github.com:<owner>/<name>, "
                "ssh://git@github.com/<owner>/<name>, or an SSH host alias whose hostname "
                "is github.com")


@dataclass(frozen=True)
class Found:
    """A start's project: its repo, its work tree's top, its row (or None), and the
    settings read."""

    repo: str
    root: str
    row: repos.Row | None
    cloud: Cloud

    @property
    def loadout_repo(self) -> str:
        return (self.row.loadout_repo if self.row and self.row.loadout_repo
                else self.cloud.loadout_repo)

    @property
    def memory_repo(self) -> str:
        return self.row.memory_repo if self.row else ""

    @property
    def environment(self) -> str:  # noqa: MX3 -- the cloud environment's name
        return (self.row.environment if self.row and self.row.environment
                else self.cloud.environment)

    @property
    def data_repos(self) -> tuple[str, ...]:
        return tuple(r for r in (self.loadout_repo, self.memory_repo) if r)


def _refused(text: str, *, how: str = LINK, project: str | None = None,
             data_repos: tuple[str, ...] = ()) -> Started:
    return Started(ok=False, how=how if how in HOWS else LINK, project=project,
                   data_repos=data_repos, refused=text, code=1)


def start(*, key: str | None = None, root: str | os.PathLike | None = None,
          task: str | None = None, how: str = LINK,
          env: Mapping[str, str] | None = None) -> Started:
    """Start a session for a project (see the module's docs). Never raises for a case it
    refuses: the refusal is in the result."""
    from moxi.config import ConfigError

    from . import settings

    env = os.environ if env is None else env
    if how not in HOWS:
        return _refused(f"how is {how!r}; it is {LINK} or {CLI}")
    if env.get(session.REMOTE_ENV) == "true":
        return _refused("start runs on your machine, not in a cloud session; in a "
                        "session, run moxi cloud setup", how=how)
    if (key is None) == (root is None):
        return _refused("give a projects key or a folder in the project's checkout, "
                        "not " + ("both" if key is not None else "neither"), how=how)
    if not git.present():
        return _refused("start needs git, and git is not on PATH", how=how)
    try:
        cloud = settings.read(env)
    except ConfigError as exc:
        return _refused(str(exc), how=how)
    top, why = _top(key, root)
    if top is None:
        return _refused(why, how=how)
    url = git.origin(top)
    if url is None:
        return _refused(f"{top} has no origin remote; start needs one that names a GitHub "
                        f"repo: {REMOTE_FORMS}", how=how)
    repo = github.repo_of_remote(url, resolve_alias=True)
    if repo is None:
        return _refused(f"the origin of {top}, {clones.shown(url)}, names no GitHub "
                        f"repo; start takes {REMOTE_FORMS}", how=how)
    try:
        row = repos.find(repo, env)
    except ConfigError as exc:
        return _refused(str(exc), how=how, project=repo)
    if row is not None and row.problem:
        return _refused(f"the repos row {row.name} {row.problem}; set it again with moxi "
                        f"config set cloud repos.{row.name} '{{ ... }}'", how=how,
                        project=repo)
    found = Found(repo=repo, root=top, row=row, cloud=cloud)
    if how == CLI:
        return _start_cli(found, task=task)
    lines = steps(found)
    return Started(ok=True, how=LINK, project=repo, data_repos=found.data_repos,
                   lines=tuple(lines), link=link((repo, *found.data_repos),
                                                 environment=found.environment, task=task))


def _top(key: str | None, root: str | os.PathLike | None) -> tuple[str | None, str]:
    """The project's work tree top, or None and why."""
    if key is not None:
        from moxi import modules

        if not modules.available("projects"):
            return None, (f"{key!r} is a projects key, and projects is not installed: "
                          "install projects, or run start in the project's checkout")
        loaded = modules.load("projects", interface=1)
        if not loaded.ok or loaded.api is None:
            return None, f"projects can't be loaded: {loaded.reason}"
        try:
            base = loaded.api.get(key).root
        except loaded.api.ProjectsError as exc:
            return None, str(exc)
    else:
        base = os.fspath(root)
    if not os.path.isdir(base):
        return None, f"{base} is not a folder"
    top = git.top(base)
    if top is None:
        return None, f"{base} is in no git work tree"
    return top, ""


def link(repos_in_order: tuple[str, ...], *, environment: str = "",  # noqa: MX3 -- the cloud environment's name
         task: str | None = None) -> str:
    """The session link for these repos, environment and task."""
    params = [("repositories", ",".join(repos_in_order))]
    if environment:
        params.append(("environment", environment))
    if task:
        params.append(("prompt", task))
    return f"{CODE_URL}?" + urlencode(params, quote_via=quote, safe="/,")


def steps(found: Found) -> list[Line]:
    """Steps 1 to 3: the loadout check, memory's export and the notes line."""
    return [*check_loadout(found.loadout_repo), *export_memory(found),
            Line("notes", SKIPPED, NOTES_LINE)]


# -- step 1: the loadout folder ------------------------------------------------------------

def _push_fix(top: str, remote: str | None, branch: str | None) -> str:
    """What makes the loadout folder current on GitHub: loadout's push when it is on,
    else the git push, which no secrets scan checks."""
    from moxi import modules

    found = modules.load("loadout", interface=1)
    why = found.reason or f"loadout is {found.state}"
    if found.ok and found.api is not None:
        try:
            state = found.api.push_state()
        except Exception as exc:  # noqa: BLE001 -- loadout's own error, named in the fix
            why = str(exc)
        else:
            if state.enabled:
                return "moxi loadout push"
            why = state.why or "it is off"
    where = " ".join(p for p in (remote, f"HEAD:{branch}" if branch else None) if p)
    return (f"commit, then git -C {top} push {where}".rstrip() + f" (loadout's push is "
            f"off: {why}; no secrets scan checks a git push)")


def check_loadout(loadout_repo: str) -> list[Line]:
    """Step 1's lines (see the module's docs)."""
    from moxi.config import ConfigError

    from .script import loadout_source

    piece = "loadout"
    if not loadout_repo:
        return [Line(piece, WARNING, "loadout: not checked (loadout_repo is not set, so the "
                                     "session gets no skills or global instructions: moxi "
                                     "config set cloud loadout_repo <owner>/<name>)")]
    try:
        source = loadout_source()
    except (ConfigError, LookupError) as exc:
        return [Line(piece, WARNING, f"loadout: not checked (loadout's settings can't be "
                                     f"read: {exc})")]
    if not source:
        return [Line(piece, WARNING, "loadout: not checked (loadout's source is not set: "
                                     "moxi config set loadout source <folder>)")]
    top = git.top(source) if os.path.isdir(source) else None
    if top is None:
        return [Line(piece, WARNING, f"loadout: {source} is in no git work tree, so the "
                                     f"session can't get it from {loadout_repo}; fix: make "
                                     f"it a clone of {loadout_repo}")]
    remote = next((name for name, url in git.remotes(top)
                   if (github.repo_of_remote(url, resolve_alias=True) or "").lower()
                   == loadout_repo.lower()), None)
    if remote is None:
        return [Line(piece, WARNING, f"loadout: {top} has no remote for {loadout_repo}; fix: "
                                     f"git -C {top} remote add <name> "
                                     f"https://github.com/{loadout_repo}.git, then "
                                     + _push_fix(top, "<name>", None))]
    out: list[Line] = []
    branch = None
    head = git.run(["ls-remote", "--symref", remote, "HEAD"], cwd=top,
                   timeout_s=git.REMOTE_TIMEOUT_S)
    if head.ok:
        for line in head.out.splitlines():
            ref, _, name = line.partition("\t")
            if ref.startswith("ref: refs/heads/") and name.strip() == "HEAD":
                branch = ref[len("ref: refs/heads/"):]
    dirty = git.run(["status", "--porcelain", "--untracked-files=no"], cwd=top)
    if dirty.ok and dirty.out:
        out.append(Line(piece, WARNING, f"loadout: {top} has uncommitted changes, which "
                                        f"the session won't get; fix: "
                                        + _push_fix(top, remote, branch)))
    if not head.ok:
        return [*out, Line(piece, NOT_CHECKED, f"loadout: not checked: {head.line()}")]
    if branch is None:
        return [*out, Line(piece, NOT_CHECKED, f"loadout: not checked: {remote} names no "
                                               f"default branch")]
    fetched = git.run(["fetch", "--quiet", remote, branch], cwd=top,
                      timeout_s=git.REMOTE_TIMEOUT_S)
    if not fetched.ok:
        return [*out, Line(piece, NOT_CHECKED, f"loadout: not checked: {fetched.line()}")]
    ancestor = git.run(["merge-base", "--is-ancestor", "HEAD", "FETCH_HEAD"], cwd=top)
    if ancestor.code == 0:
        if not out:
            out.append(Line(piece, DONE, f"loadout: current ({top} is on {loadout_repo} "
                                         f"{branch})"))
    elif ancestor.code == 1:
        out.append(Line(piece, WARNING, f"loadout: {top} has commits {loadout_repo} "
                                        f"{branch} lacks on GitHub, which the session won't "
                                        f"get; fix: " + _push_fix(top, remote, branch)))
    else:
        out.append(Line(piece, NOT_CHECKED, f"loadout: not checked: {ancestor.line()}"))
    return out


# -- step 2: memory's export ---------------------------------------------------------------

def export_memory(found: Found) -> list[Line]:
    """Step 2's lines (see the module's docs)."""
    from moxi import modules

    piece = "memory export"
    if not found.memory_repo:
        return [Line(piece, SKIPPED, f"memory export: skipped (no repos row for "
                                     f"{found.repo} sets a memory_repo)")]
    if os.name == "nt":
        return [Line(piece, SKIPPED, "memory export: skipped (memory runs on Linux and "
                                     "macOS only)")]
    if not modules.available("memory"):
        return [Line(piece, SKIPPED, "memory export: skipped (memory is not installed)")]
    loaded = modules.load("memory", interface=3)
    if not loaded.ok or loaded.api is None:
        return [Line(piece, SKIPPED, f"memory export: skipped (memory can't be loaded: "
                                     f"{loaded.reason})")]
    try:
        done = loaded.api.export(found.root)
    except Exception as exc:  # noqa: BLE001 -- memory's own failure, said and gone past
        return [Line(piece, WARNING, f"memory export: failed ({exc}); the session gets the "
                                     f"last pushed export")]
    state = DONE if done.ok else WARNING
    out = [Line(piece, state, line) for line in done.lines]
    if not done.ok:
        out.append(Line(piece, WARNING, "memory export: the session gets the last pushed "
                                        "export"))
    return out


# -- how="cli" -----------------------------------------------------------------------------

def _start_cli(found: Found, *, task: str | None) -> Started:
    """`how="cli"`: runs `claude --cloud` for `found` with `task` on a private terminal.
    Not built in this version: it raises `NotImplementedError` before any step runs."""
    raise NotImplementedError("start(how='cli') is not built in this version of moxi-cloud")


__all__ = ["CODE_URL", "Found", "REMOTE_FORMS", "check_loadout",
           "export_memory", "link", "start", "steps"]
