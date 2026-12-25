"""The start, behind `api.start` and `moxi cloud start`: get a project's data ready on your
machine, then make the session's link.

`start(key=..., root=..., task=..., how=...)` refuses inside a cloud session, without
git, for a `how` other than `link` or `cli`, and unless exactly one of `key` and `root`
is given. The project is the top of the git work tree `root` is in, or the projects
key's root (with projects installed); its `origin` must name a GitHub `owner/name`
(`moxi.github`). That `owner/name` picks its repos row, whose `problem` refuses.
The data repos are the loadout repo (the row's override, else the module key) and the
row's `memory_repo`, each when set.

With a task, cloud's `triggers_guard.round` on, and the core's agent test
(`moxi.terminal.agent()`, through `under_agent`) finding an agent session, the task is
judged as the trigger gate judges a cloud start (`gate.judge_start`), with the project's
repo and its data repos attached; a refusal is the result, its text the judge's reasons.
A person at their own terminal is not judged. The API's callers are judged the same way.

Then, in order, each step's lines:

1. `loadout`: the loadout folder (loadout's `source`) is current on GitHub when it has
   no uncommitted change to a tracked file and its `HEAD` is the tip of the loadout
   repo's default branch or an ancestor of it: `git ls-remote --symref <remote> HEAD`,
   `git fetch <remote> <branch>`, `git merge-base --is-ancestor HEAD FETCH_HEAD`. A folder
   dirty, with commits GitHub lacks, or with no remote for the repo gets a `warning`
   with the fix: `moxi loadout push` when loadout's push is on, else the git push,
   which no secrets scan checks. A fetch that fails is `not-checked` with git's line.
   Nothing is pushed.
2. `memory export`: with memory installed and a `memory_repo` set, and not on Windows,
   where the start leaves this step out, memory's export of the project's root
   (interface 3's `export`); memory's lines, a `warning` when it failed, and the start goes on.
3. `notes`: the session gets no notes.

With `how="link"` the result's `link` is `https://claude.ai/code?repositories=<project>,
<data repos>`, with `environment=` (the row's, else the module key's) and `prompt=`
(the task) when set, each value URL-encoded.

With `how="cli"`, before anything else runs, it refuses without a task, when `claude` is
not on `PATH`, and, for the private terminal, where `moxi.proc` can open none
(`proc.terminal_here()`). After steps 1 to 3 come the two cost lines (`cost_lines`),
then `claude --cloud <task>` runs in the project's root:

- With `own_terminal`, the `moxi cloud start` command's alone, that callable gets the
  lines so far, the command and the root, runs `claude` on the person's own terminal,
  and returns its exit code, which the result passes through. `api.start` never gives
  one: the API never hands `claude` a person's terminal.
- Else on a private terminal, `proc.run(..., terminal=True)`, with nothing typed into
  it, bounded by `cli_wait_s`. It ends `claude` at once when Claude Code's trust option
  shows (`trust_shown`) and refuses with the line that says how to trust the folder; at
  `cli_wait_s` it ends `claude` and refuses with the setting named, the last
  `LAST_LINES` lines of output, and the session link when one already printed. `session`
  is the first `SESSION_URL` in the output and `output` the output as plain lines;
  `ok` when `claude` exited 0, with a `warning` when it printed no session link; any
  other exit is `claude`'s code. A session link found in the output, whatever the end,
  is handed to sessions' list of cloud sessions (`record_with_sessions`): sessions'
  `cloud_add(link, source="cloud-cli")`, through `moxi.modules.load("sessions",
  interface=SESSIONS_INTERFACE)`, which records it only while sessions' `cloud.enabled`
  is on. Without sessions, or with one that lacks that interface, nothing happens and
  nothing is said; a refusal or failure is one `warning` line, and never changes the
  result otherwise. On the person's own terminal `claude`'s output isn't seen, so no link
  is known and nothing is handed over.
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from urllib.parse import quote, urlencode

from moxi import github

from . import clones, git, noteslink, repos, session
from .api import (CLI, DONE, HOWS, LINK, NOT_CHECKED, SKIPPED, WARNING, Line,
                  NotesChoice, NotesChoices, NotesGiven, Started)
from .settings import Cloud
from .setup import NOTES_LINE

#: Where a session starts.
CODE_URL = "https://claude.ai/code"
#: The remote forms the project's origin may take, for the refusal.
REMOTE_FORMS = ("https://github.com/<owner>/<name>, git@github.com:<owner>/<name>, "
                "ssh://git@github.com/<owner>/<name>, either SSH form with ssh.github.com, "
                "or an SSH host alias whose hostname is github.com or ssh.github.com")
#: The command `how="cli"` runs, `claude --cloud <task>`.
CLAUDE = "claude"
#: Claude Code's option on its folder trust question.
TRUST_OPTION = "Yes, I trust this folder"
#: A session's link in `claude --cloud`'s output.
SESSION_URL = re.compile(r"https://claude\.ai/code/session_[A-Za-z0-9_-]+")
#: How many of the output's last lines the bound's refusal shows.
LAST_LINES = 10
#: sessions' interface whose `cloud_add` takes a session `start(how="cli")` started.
SESSIONS_INTERFACE = 18
#: The terminal type the private terminal's `claude` gets when the caller's `env` names
#: none.
TERM = "xterm-256color"
#: What `own_terminal` is: given the lines so far, the command and the project's root, it
#: runs the command on the person's own terminal and returns its exit code.
OwnTerminal = Callable[[Sequence[Line], list[str], str], int]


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
          task: str | None = None, how: str = LINK, notes=(), own_notes: bool = True,
          env: Mapping[str, str] | None = None,
          own_terminal: OwnTerminal | None = None) -> Started:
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
    claude = None
    if how == CLI:
        claude, why = _cli_ready(task, env, own_terminal=own_terminal is not None)
        if claude is None:
            return _refused(why, how=how)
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
    origin = git.ask_origin(top)
    if origin.unread:
        return _refused(f"git can't say what the origin of {top} is: {origin.unread}",
                        how=how)
    url = origin.value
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
    refusal = noteslink.notes_repo_refusal(top)
    if refusal is not None:
        return _refused(refusal, how=how, project=repo)
    picks = tuple(dict.fromkeys(notes or ()))
    plan, refusal = _notes_plan(found, picks, own_notes=own_notes)
    if refusal is not None:
        return _refused(refusal, how=how, project=repo, data_repos=found.data_repos)
    refused = _judged(found, task, env)
    if refused is not None:
        return _refused(refused, how=how, project=repo, data_repos=found.data_repos)
    if how == CLI:
        return _start_cli(found, task=task, claude=claude, env=env,
                          own_terminal=own_terminal, plan=plan, how_cli=True)
    lines, given, extra_repos, task_line = _notes_steps(found, plan, how=LINK)
    all_lines = [*check_loadout(found.loadout_repo), *export_memory(found), *lines]
    data = (*found.data_repos, *extra_repos)
    # data order: loadout, memory, then notes (own first) -- rebuild in link order
    ordered = _ordered_data(found, given)
    full_task = _task_with_line(task, task_line)
    return Started(ok=True, how=LINK, project=repo, data_repos=ordered,
                   lines=tuple(all_lines), link=link((repo, *ordered),
                                                     environment=found.environment,
                                                     task=full_task),
                   notes=tuple(given))


def under_agent() -> bool:
    """True when the core's agent test finds this run inside an agent's session."""
    from moxi import terminal

    return terminal.agent() is not None


def _judged(found: Found, task: str | None, env: Mapping[str, str]) -> str | None:
    """The trigger gate's refusal of an agent's start with `task`, or None (see the
    module's docs)."""
    from . import gate

    if not task or not found.cloud.triggers_round or not under_agent():
        return None
    try:
        return gate.judge_start(task, (found.repo, *found.data_repos), env=env)
    except Exception as exc:  # noqa: BLE001 -- a broken gate refuses, as the guard does
        return (f"refused (cloud.triggers): the trigger gate could not judge this task "
                f"({exc}); run moxi doctor cloud")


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
    top = git.ask_top(base)
    if top.unread:
        return None, f"git gives no work tree for {base}: {top.unread}"
    if top.value is None:
        return None, f"{base} is in no git work tree"
    return top.value, ""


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


class _Plan:
    def __init__(self, api, exports, own, picks, *, own_notes=True):
        self.api, self.exports, self.own, self.picks = api, exports, own, picks
        self._own_notes = own_notes


def _notes_plan(found: Found, picks, *, own_notes: bool):
    api, state, reason = noteslink.notes_available()
    if picks and api is None:
        return None, noteslink.absent_line()
    if api is None:
        return _Plan(None, [], None, [], own_notes=own_notes), None
    try:
        exports = list(api.exports())
    except Exception as exc:  # noqa: BLE001
        return None, f"notes: exports can't be read: {exc}"
    by_name = {e.name: e for e in exports}
    for name in picks:
        if name not in by_name:
            return None, f"notes: no export named {name}; moxi notes export list names them"
        problem = noteslink.pick_problem(by_name[name])
        if problem == "unknown":
            return None, f"notes: no export named {name}; moxi notes export list names them"
        if problem:
            return None, problem
    own = None
    try:
        own = api.export_for(found.root) if own_notes or True else None
    except Exception:  # noqa: BLE001
        own = None
    return _Plan(api, exports, own, [by_name[n] for n in picks], own_notes=own_notes), None


def _notes_steps(found: Found, plan: _Plan, *, how: str):
    lines: list[Line] = []
    given: list[NotesGiven] = []
    if plan.api is None:
        lines.append(Line("notes", SKIPPED, noteslink.absent_line()))
        return lines, given, (), None
    api = plan.api
    pick_names = [e.name for e in plan.picks]
    try:
        exported = list(api.export(pick_names, own_root=found.root if plan_own(plan) else None,
                                   inline=True))
    except Exception as exc:  # noqa: BLE001
        exported = []
        lines.append(Line("notes", WARNING, f"notes: export failed ({exc}); the session gets the last pushed export"))
    by_name = {e.name: e for e in exported}
    own_notes_flag = plan_own(plan)
    if not own_notes_flag:
        lines.append(Line("notes", SKIPPED, "notes: this project's own notes left out"))
        if plan.own is not None:
            given.append(NotesGiven(plan.own.name, own=True, given="left-out", export=None,
                                    repo=plan.own.repo or noteslink.host_of(plan.own.url),
                                    line="notes: this project's own notes left out"))
    elif plan.own is None:
        lines.append(Line("notes", SKIPPED, "notes: skipped (this project has no notes export; "
                                           "moxi config set notes exports.<key> ...)"))
    else:
        exp = by_name.get(plan.own.name)
        if exp is None:
            lines.append(Line("notes", SKIPPED, f"notes: skipped ({plan.own.name} was not exported)"))
            given.append(NotesGiven(plan.own.name, own=True, given="none", export=None,
                                    repo=plan.own.repo or noteslink.host_of(plan.own.url), line=""))
        else:
            state = DONE if exp.state in ("done", "clean") else WARNING
            lines.append(Line("notes", state, exp.line))
            repo = exp.repo or noteslink.host_of(exp.url)
            if exp.repo and how == LINK:
                given.append(NotesGiven(exp.name, own=True, given="attached", export=exp.state, repo=repo, line=exp.line))
            elif exp.repo or exp.url:
                given.append(NotesGiven(exp.name, own=True, given="in-task", export=exp.state, repo=repo, line=exp.line))
            else:
                lines.append(Line("notes", WARNING, f"notes: {exp.name} has never been pushed or "
                                                   "can't be reached; the session gets no own notes"))
                given.append(NotesGiven(exp.name, own=True, given="none", export=exp.state, repo=repo, line=exp.line))
    for pick in plan.picks:
        if plan.own is not None and pick.name == plan.own.name and own_notes_flag:
            continue
        exp = by_name.get(pick.name)
        if exp is None:
            lines.append(Line("notes", WARNING, f"notes: {pick.name} was not exported"))
            given.append(NotesGiven(pick.name, own=False, given="none", export="failed",
                                    repo=pick.repo or noteslink.host_of(pick.url), line=""))
            continue
        state = DONE if exp.state in ("done", "clean") else WARNING
        lines.append(Line("notes", state, exp.line))
        repo = exp.repo or noteslink.host_of(exp.url)
        if exp.repo and how == LINK:
            given.append(NotesGiven(exp.name, own=False, given="attached", export=exp.state, repo=repo, line=exp.line))
        elif exp.repo or exp.url:
            given.append(NotesGiven(exp.name, own=False, given="in-task", export=exp.state, repo=repo, line=exp.line))
        else:
            given.append(NotesGiven(exp.name, own=False, given="none", export=exp.state, repo=repo, line=exp.line))
    sentences = []
    if not own_notes_flag:
        sentences.append("Run moxi cloud setup --no-own-notes: this session leaves its "
                         "project's notes out.")
    in_task = [g.name for g in given if g.given == "in-task"]
    if in_task:
        sentences.append("After moxi cloud setup, run: moxi cloud notes " + " ".join(in_task))
    task_line = " ".join(sentences) if sentences else None
    if task_line:
        lines.append(Line("notes", DONE, f"notes: the task gains one line: {task_line}"))
    extra = tuple(g.repo for g in given if g.given == "attached" and g.repo)
    return lines, given, extra, task_line


def plan_own(plan: _Plan) -> bool:
    return getattr(plan, "_own_notes", True)


def _ordered_data(found: Found, given) -> tuple[str, ...]:
    return (*found.data_repos, *(g.repo for g in given if g.given == "attached" and g.repo))


def _task_with_line(task, task_line):
    if not task_line:
        return task
    return f"{task}\n{task_line}" if task else task_line


def notes_choices(*, key=None, root=None) -> NotesChoices:
    api, state, reason = noteslink.notes_available()
    if api is None:
        return NotesChoices(available=False, reason=noteslink.choices_reason(), place_refused=None, choices=())
    top = None
    place_refused = None
    if key is not None or root is not None:
        top, why = _top(key, root)
        if top is None:
            place_refused = why
        else:
            place_refused = noteslink.notes_repo_refusal(top)
    try:
        exports = list(api.exports())
    except Exception:  # noqa: BLE001
        exports = []
    own = None
    if top is not None:
        try:
            own = api.export_for(top)
        except Exception:  # noqa: BLE001
            own = None
    elif key is not None:
        own = next((e for e in exports if e.name == key), None)
    choices = []
    for e in exports:
        is_own = own is not None and e.name == own.name
        if e.problem:
            pickable, why = False, f"export problem: {e.problem}"
        elif not e.made:
            pickable, why = False, "never exported"
        elif not noteslink.reachable(e):
            pickable, why = False, "no session can reach it"
        else:
            pickable, why = True, ""
        choices.append(NotesChoice(e.name, e.name, own=is_own, pickable=pickable, reason=why))
    # projects keys with no export row
    try:
        from moxi import modules
        if modules.available("projects"):
            loaded = modules.load("projects", interface=1)
            if loaded.ok and loaded.api is not None:
                names = {e.name for e in exports}
                for project in loaded.api.list_projects():
                    if project.key in names:
                        continue
                    label = project.key if project.kind == "project" else f"{project.key} {project.kind}"
                    choices.append(NotesChoice(project.key, label, own=False, pickable=False, reason="no export set up"))
    except Exception:  # noqa: BLE001
        pass
    choices.sort(key=lambda c: (not c.own, c.name))
    return NotesChoices(available=True, reason="", place_refused=place_refused, choices=tuple(choices))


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
    told = git.ask_top(source) if os.path.isdir(source) else git.Told(None)
    if told.unread:
        return [Line(piece, NOT_CHECKED, f"loadout: not checked: git gives no work tree "
                                         f"for {source}: {told.unread}")]
    top = told.value
    if top is None:
        return [Line(piece, WARNING, f"loadout: {source} is in no git work tree, so the "
                                     f"session can't get it from {loadout_repo}; fix: make "
                                     f"it a clone of {loadout_repo}")]
    remotes = git.ask_remotes(top)
    if remotes.unread:
        return [Line(piece, NOT_CHECKED, f"loadout: not checked: git can't list the "
                                         f"remotes of {top}: {remotes.unread}")]
    remote = next((name for name, url in remotes.value or ()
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
        return [Line(piece, SKIPPED, "memory export: skipped (moxi cloud start leaves "
                                     "this step out on Windows)")]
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

#: The refusal without a task.
NO_TASK = "--cli needs --task: claude --cloud starts a session with a task"


def _cli_ready(task: str | None, env: Mapping[str, str], *,
               own_terminal: bool) -> tuple[str | None, str]:
    """`claude`'s path, or None and why `how="cli"` can't run here: no task, no `claude`
    on `PATH`, or, for the private terminal, none `moxi.proc` can open."""
    from moxi import proc

    if not task:
        return None, NO_TASK
    claude = shutil.which(CLAUDE, path=env.get("PATH", os.defpath))
    if claude is None:
        return None, ("cli: start --cli runs claude --cloud, and claude is not on PATH; "
                      "install Claude Code, or use the link")
    if not own_terminal and proc.terminal_here() is not None:
        return None, ("cli: start --cli needs a terminal for claude, and this system has "
                      "no pseudo-console (Windows 10 1809 or later has one); run moxi "
                      "cloud start --cli from your own terminal, or use the link")
    return claude, ""


def cost_lines(data_repos: tuple[str, ...]) -> list[Line]:
    """What `--cli` costs, said before `claude` runs: the attaches each waiting on a
    person, and the default cloud environment."""
    piece = "cli"
    if data_repos:
        count = len(data_repos)
        attach = Line(piece, WARNING, (
            f"cli: the session attaches {count} data repo{'s' if count != 1 else ''} "
            f"itself ({', '.join(data_repos)}); each attach waits for a person to approve "
            "it in the session on claude.ai or the Claude app, and an unattended session "
            "can expire while it waits"))
    else:
        attach = Line(piece, DONE, "cli: the session attaches none (no data repo is set: "
                                   "loadout_repo, or the repos row's memory_repo)")
    where = Line(piece, WARNING, (
        "cli: the session runs in your default cloud environment (/remote-env in Claude "
        "Code), not cloud's environment setting; that environment needs the script moxi "
        "cloud script prints"))
    return [attach, where]


def _bare(row: str) -> str:
    """A row's text without its marker, spaces and a `<digits>. ` index."""
    text = row.strip().lstrip("❯›>").strip()
    found = re.match(r"\d+\.\s+", text)
    return text[found.end():].strip() if found else text


def _trust_rows(text: str) -> int:
    """How many rows of `text` are Claude Code's trust option, as its question draws it:
    the option alone on its row, after a marker or a number."""
    if TRUST_OPTION not in text:
        return 0
    return sum(1 for row in text.splitlines() if _bare(row) == TRUST_OPTION)


def trust_shown(task: str) -> Callable[[str], bool]:
    """The watch that ends `claude` once its trust option shows. A row of the task that
    reads as the option is not counted, so a task echoed back never ends the run."""
    in_task = _trust_rows(task)
    return lambda text: _trust_rows(text) > in_task


def _output_lines(text: str) -> tuple[str, ...]:
    lines = [line.rstrip() for line in text.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    return tuple(lines)


def _start_cli(found: Found, *, task: str, claude: str, env: Mapping[str, str],
               own_terminal: OwnTerminal | None, plan=None, how_cli: bool = False) -> Started:
    """`how="cli"` once the project is known (see the module's docs)."""
    from moxi import proc

    if plan is None:
        plan, _ = _notes_plan(found, (), own_notes=True)
    notes_lines, given, _, task_line = _notes_steps(found, plan, how=CLI)
    full_task = _task_with_line(task, task_line)
    notes_repos = tuple(g.repo for g in given if g.given == "in-task" and g.repo and "/" in g.repo)
    cli_data = (*found.data_repos, *notes_repos)
    lines = [*check_loadout(found.loadout_repo), *export_memory(found), *notes_lines,
             *cost_lines(cli_data)]
    argv = [claude, "--cloud", full_task]
    done = Started(ok=False, how=CLI, project=found.repo, data_repos=found.data_repos,
                   lines=tuple(lines), notes=tuple(given))
    if own_terminal is not None:
        try:
            code = own_terminal(tuple(lines), argv, found.root)
        except OSError as exc:
            return replace(done, refused=f"cli: claude --cloud could not run: {exc}", code=1)
        return replace(done, ok=code == 0, code=_exit_code(code))
    child_env = dict(env)
    if os.name != "nt" and not child_env.get("TERM"):
        child_env["TERM"] = TERM
    try:
        ran = proc.run(argv, timeout_s=found.cloud.cli_wait_s, terminal=True,
                       watch=trust_shown(task), env=child_env, cwd=found.root)
    except OSError as exc:
        return replace(done, refused=f"cli: claude --cloud could not run: {exc}", code=1)
    output = _output_lines(ran.output)
    first = SESSION_URL.search(ran.output)
    session_url = first.group(0) if first else None
    if session_url is not None:
        lines.extend(record_with_sessions(session_url))
    done = replace(done, output=output, session=session_url, lines=tuple(lines))
    if ran.ended == proc.ENDED_WATCH:
        return replace(done, refused=(
            f"cli: Claude Code hasn't trusted {found.root} yet, and trusting a folder is "
            f"your call: run claude in {found.root} once, answer its trust question, then "
            f"start again"), code=1)
    if ran.ended == proc.ENDED_DEADLINE:
        wait_s = found.cloud.cli_wait_s
        last = "\n".join(f"  {line}" for line in output[-LAST_LINES:]) or "  (none)"
        text = (f"cli: claude --cloud did not finish in {wait_s} s (cloud's cli_wait_s; "
                f"raise it with moxi config set cloud cli_wait_s N); it may be waiting on a "
                f"question no one can answer here; its last lines:\n{last}")
        if session_url:
            text += f"\nthe session started: {session_url}"
        return replace(done, refused=text, code=1)
    if ran.code != 0:
        return replace(done, code=_exit_code(ran.code))
    if session_url is None:
        lines.append(Line("cli", WARNING, "claude --cloud exited 0 and printed no session "
                                          "link; check claude.ai/code"))
    return replace(done, ok=True, lines=tuple(lines), code=0)


def record_with_sessions(session_url: str) -> list[Line]:
    """Hand the session `start(how="cli")` started to sessions' list of cloud sessions
    (see the module's docs): no line, or one `warning` line when it couldn't be done."""
    from moxi import modules

    if not modules.available("sessions"):
        return []
    found = modules.load("sessions", interface=SESSIONS_INTERFACE)
    if not found.ok or found.api is None:
        return []
    try:
        found.api.cloud_add(session_url, source="cloud-cli")
    except Exception as exc:  # noqa: BLE001 -- sessions' failure never fails the start
        return [Line("sessions", WARNING, f"sessions: the session wasn't recorded for "
                                          f"copying ({str(exc) or type(exc).__name__})")]
    return []


def _exit_code(code: int) -> int:
    """`claude`'s exit code as the CLI's: itself from 0 to 255, else 1."""
    return code if 0 <= code <= 255 else 1


__all__ = ["CLAUDE", "CODE_URL", "Found", "LAST_LINES", "NO_TASK", "REMOTE_FORMS",
           "SESSIONS_INTERFACE", "SESSION_URL", "TERM", "TRUST_OPTION", "check_loadout",
           "cost_lines", "export_memory", "link", "record_with_sessions", "start", "steps",
           "trust_shown", "under_agent"]
