"""`moxi rounds ci KEY`: what a project's CI is, and whether a build of it could wait for
that CI. It only reads: it writes nothing, pushes nothing and changes no setting.

**What it reads.** The project's root and its target, the branch a new build would land
on (the project's `into`, else the branch checked out at its root); `origin`'s address,
which says the host and, on github.com, the repo; and, through gh on github.com alone
(`ci_github`), the repo with its visibility, the account gh acts as, the checks GitHub
requires for the target, and the state of each workflow. The workflow files are read at
the target's commit here (`ci_workflows`).

**What it says**, each on lines of its own: where the project is and as whom gh is
signed in there; its CI, each workflow file with what it runs for; what a build would
wait for, by the three cases `ci_github.read_required` gives; the jobs whose own `if:`
may skip them, which aren't waited for when it does, and each job with no `if:` of its
own that needs one of them, all the way down, but never through a job meant for a pull
request, which a build is held by; each job such a skip would hold, since what decides it reads a
field of the run's event that a build may write (`ci_workflows.held_by`), with that
field; and, where a build would be held
for ever, why: a test that runs only for a pull request (Moxi opens none, so the line to
add to the workflow is printed), a workflow switched off on GitHub, no workflow that
runs for a build. A workflow switched off on GitHub is named in the case GitHub names
the checks as well. Where the required tests can't be known it says why and the two ways
on. A host other than github.com, an `origin` it can't read, and a gh that is missing,
not signed in or held by a locked keyring are each said in a line of their own.

A build's branch is `moxi/<branch>-<6 characters>`; the look judges branch filters by
`BUILD_BRANCH`, a name of that shape.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from . import ci, ci_github, folders, gh_auth, gitreads
from . import ci_workflows as wf

#: A branch name of the shape a build's own branch has, which branch filters are
#: judged by.
BUILD_BRANCH = "moxi/build-a1b2c3"
#: The line a workflow that runs only for pull requests needs, to run for builds.
PUSH_LINE = "moxi/** under on: push: branches:"
#: CI files of other providers at the top of a repo.
OTHER_CI = (".circleci/config.yml", ".gitlab-ci.yml", ".travis.yml", "Jenkinsfile",
            "azure-pipelines.yml")
#: The words that end a look whose required tests can't be known.
WAYS_ON = ("Either mark your tests as required for {target} on GitHub (it offers that for "
           "public repos and paid accounts), or name them in a ci table.")
NOT_COMPARED = ("A script or a filter file such a condition reads, or what a step of such a "
                "job looks up by itself, is not compared, so a build could change what it "
                "answers; nor is a vars value, the project's own switch on GitHub, which no "
                "commit sets.")

#: The exit code gh ends with when no account is signed in.
GH_NOT_SIGNED_IN = 4

_SCP = re.compile(r"^(?:[^@/]+@)?(?P<host>[^:/]+):(?P<path>[^/].*)$")


@dataclass(frozen=True)
class Place:
    """Where `origin` points: its `host`, and on github.com the repo `slug`."""

    host: str
    slug: str | None


def place_of(url: str) -> Place | None:
    """The host and repo of a remote address, or None for a local path or an address
    that names no host."""
    url = url.strip()
    if "://" in url:
        try:
            split = urlsplit(url)
        except ValueError:
            return None
        host, path = (split.hostname or "").lower(), split.path
        if split.scheme == "file" or not host:
            return None
    else:
        match = _SCP.match(url)
        if match is None or len(match["host"]) == 1:
            return None
        host, path = match["host"].lower(), match["path"]
    if host in ("ssh.github.com", "www.github.com"):
        host = ci_github.HOST
    parts = [one for one in path.strip("/").split("/") if one]
    slug = None
    if len(parts) == 2:
        slug = f"{parts[0]}/{parts[1].removesuffix('.git')}"
    return Place(host, slug)


@dataclass
class Look:
    """What the look found and its lines, in order."""

    key: str
    lines: list[str] = field(default_factory=list)
    repo: ci_github.Repo | None = None
    account: str | None = None
    required: ci_github.Required | None = None
    is_known: bool = True

    def say(self, line: str) -> None:
        self.lines.append(line)


def _article(visibility: str) -> str:
    return "an" if visibility[:1] in "aeiou" else "a"


def _gh_problem(exc: ci.ReadFailed) -> str | None:
    """The line for a gh that can't read for anybody: missing, not signed in, locked."""
    if isinstance(exc, ci.KeyringLocked):
        return f"gh can't read GitHub: {gh_auth.LOCKED}. {gh_auth.UNLOCK}"
    if exc.why.startswith("could not be started"):
        return "gh, GitHub's command line, isn't installed, and Moxi reads GitHub through it."
    refused = ci_github.refusal_of(exc)
    if ((refused is not None and refused.status == 401) or "gh auth login" in exc.why
            or exc.why.startswith(f"exited {GH_NOT_SIGNED_IN}")):
        return "gh isn't signed in to github.com. Sign in with: gh auth login"
    return None


def look(key: str, *, settings, cwd=None) -> Look:
    """The look at the project `key` (its key, in any case). Raises `UnknownProject`."""
    from . import settings as own

    key, root = folders.root(key)
    found = Look(key)
    git = gitreads.Git(root)
    if git.top() is None:
        found.say(f"{key}'s root is not a git repo, so Moxi can't tell where its CI is.")
        found.is_known = False
        return found
    url = git.answer("remote", "get-url", "origin")
    if not url.ok:
        found.say(f"{key} has no remote named origin, so Moxi can't tell where its CI is.")
        found.is_known = False
        return found
    place = place_of(url.out.decode("utf-8", errors="replace"))
    if place is None:
        found.say(f"{key}'s origin is a folder on this computer, not a repo on GitHub, "
                  "so it has no CI there that Moxi can read.")
        found.is_known = False
        return found
    if place.host != ci_github.HOST:
        found.say(f"{key} is on {place.host}, and Moxi reads only GitHub's CI so far.")
        found.is_known = False
        return found
    if place.slug is None:
        found.say(f"{key}'s origin names no repo on github.com that Moxi can read.")
        found.is_known = False
        return found
    into = own.build_setting(settings, key, "into")
    target = into if isinstance(into, str) and into else git.checked_out()
    with gh_auth.group():
        _github(found, git, place.slug, target, cwd=root if cwd is None else cwd)
    return found


def _github(found: Look, git: gitreads.Git, slug: str, target: str | None, *, cwd) -> None:
    key = found.key
    try:
        repo = ci_github.read_repo(slug, cwd=cwd)
        account = ci_github.read_account(cwd=cwd)
    except ci.ReadFailed as exc:
        found.is_known = False
        problem = _gh_problem(exc)
        if problem is not None:
            found.say(problem)
            return
        refused = ci_github.refusal_of(exc)
        if refused is not None and refused.status == 404:
            found.say(f"{key}'s origin names github.com/{slug}, which gh can't find there: "
                      "it isn't there, or the account gh is signed in as can't see it.")
            return
        found.say(f"Moxi couldn't read github.com/{slug}: {exc.why}")
        return
    found.repo, found.account = repo, account
    found.say(f"{key} is at github.com/{repo.slug}, {_article(repo.visibility)} "
              f"{repo.visibility} repo. gh is signed in there as {account}.")
    if repo.slug.casefold() != slug.casefold():
        found.say(f"Its origin names github.com/{slug}, which GitHub now names {repo.slug}.")
    if target is None:
        found.say(f"{key}'s root has no branch checked out and names no into, so Moxi "
                  "can't tell which branch a build would land on.")
        found.is_known = False
        return
    commit = git.branch(target)
    if commit is None:
        found.say(f"{target}, the branch a build of {key} lands on, has no commit here.")
        found.is_known = False
        return
    files = wf.read_at(git.root, commit)
    required = ci_github.read_required(repo.slug, target, cwd=cwd)
    found.required = required
    try:
        states = ci_github.states_by_path(ci_github.read_workflow_states(repo.slug, cwd=cwd))
        states_problem = None
    except ci.ReadFailed as exc:
        states, states_problem = {}, exc.why
    others = [path for path in OTHER_CI if git.is_file_at(commit, path)]
    _say_ci(found, files, target, others)
    _say_wait(found, files, target, required, states, states_problem, others)


def _push_words(flow: wf.Workflow, target: str) -> str:
    pushed = wf.for_push(flow, BUILD_BRANCH)
    pulled = wf.for_pull_request(flow, target)
    if wf.NOT_KNOWN in (pushed.word, pulled.word):
        why = pushed.why if pushed.word == wf.NOT_KNOWN else pulled.why
        return f"which Moxi can't read: {why.removeprefix(flow.file_name + ': ')}"
    if pushed.word == wf.RUNS:
        if pushed.why == "it runs for every pushed branch":
            return "which runs for every pushed branch"
        return "which runs for a pushed branch its filter takes in, a build's among them"
    if pushed.word == wf.BY_PATHS:
        return ("which runs for a pushed branch that changes a file its path filter takes "
                "in")
    if pulled.word in (wf.RUNS, wf.BY_PATHS):
        return f"which runs for pull requests into {target} and not for a build's branch"
    if flow.is_called_only:
        return "which runs only when another workflow calls it"
    return f"which runs for neither a build's branch nor a pull request into {target}"


def _say_ci(found: Look, files: wf.Files, target: str, others: Sequence[str]) -> None:
    if files.problem is not None:
        found.say(f"Its CI: Moxi couldn't read its workflow files: {files.problem}.")
        return
    described = [f"{flow.path}, {_push_words(flow, target)}" for flow in files.workflows]
    described += [f"{path}, a CI GitHub runs outside its workflows" for path in others]
    if not described:
        found.say(f"Its CI: no workflow file at {target}.")
    elif len(described) == 1:
        found.say(f"Its CI: {described[0]}.")
    else:
        found.say("Its CI:")
        for one in described:
            found.say(f"  {one}.")


def _cant_tell(found: Look, target: str, why: str) -> None:
    found.is_known = False
    found.say(f"Moxi can't tell which tests {found.key} requires: {why}.")
    found.say(WAYS_ON.format(target=target))


def _names(items: Sequence[str]) -> str:
    return ", ".join(items)


def _say_wait(found: Look, files: wf.Files, target: str, required: ci_github.Required,
              states, states_problem: str | None, others: Sequence[str]) -> None:
    if required.case == ci_github.NOT_KNOWN:
        _cant_tell(found, target, required.why)
        return
    if required.case == ci_github.NAMED:
        named = [one.name for one in required.checks]
        found.say(f"A build would wait for: {_names(named)}, the checks GitHub requires "
                  f"for {target}.")
        _say_named_pull_only(found, files, target, named)
        _say_states(found, _running(files, target), states, states_problem,
                    held="so a check GitHub requires that comes from it would never come, "
                         "and a build would be held for ever")
        return
    _say_by_files(found, files, target, states, states_problem, others)


def _say_named_pull_only(found: Look, files: wf.Files, target: str,
                         named: Sequence[str]) -> None:
    pushed, pulled = set(), {}
    for flow in files.workflows:
        if flow.problem is not None:
            continue
        runs_push = wf.for_push(flow, BUILD_BRANCH).word in (wf.RUNS, wf.BY_PATHS)
        runs_pull = wf.for_pull_request(flow, target).word in (wf.RUNS, wf.BY_PATHS)
        for job in flow.jobs:
            if runs_push:
                pushed.add(job.name)
            elif runs_pull:
                pulled.setdefault(job.name, flow)
    for name in named:
        if name in pulled and name not in pushed:
            flow = pulled[name]
            found.say(f"{name} comes from {flow.file_name}, which runs only for pull "
                      f"requests into {target}, and Moxi opens none, so a build would be "
                      f"held for ever. To run it for builds, add {PUSH_LINE} in "
                      f"{flow.file_name}.")


def _running(files: wf.Files, target: str) -> list[wf.Workflow]:
    """The readable workflows that run for a build's branch or a pull request into
    `target`."""
    return [flow for flow in files.workflows if flow.problem is None and (
        wf.for_push(flow, BUILD_BRANCH).word in (wf.RUNS, wf.BY_PATHS)
        or wf.for_pull_request(flow, target).word in (wf.RUNS, wf.BY_PATHS))]


def _say_by_files(found: Look, files: wf.Files, target: str, states,
                  states_problem: str | None, others: Sequence[str]) -> None:
    if files.problem is not None:
        _cant_tell(found, target, f"its workflow files can't be read ({files.problem})")
        return
    for flow in files.workflows:
        if flow.problem is not None:
            _cant_tell(found, target, f"{flow.file_name} {flow.problem}")
            return
        if flow.is_chained:
            _cant_tell(found, target, f"{flow.file_name} starts when another workflow ends")
            return
        for answer in (wf.for_push(flow, BUILD_BRANCH), wf.for_pull_request(flow, target)):
            if answer.word == wf.NOT_KNOWN:
                _cant_tell(found, target, answer.why)
                return
    if others:
        _cant_tell(found, target, f"{others[0]} is a CI GitHub doesn't require, and no "
                   "file says what it runs")
        return
    waited, by_paths, pull_only = [], [], []
    for flow in files.workflows:
        pushed = wf.for_push(flow, BUILD_BRANCH).word
        pulled = wf.for_pull_request(flow, target).word
        if pushed in (wf.RUNS, wf.BY_PATHS):
            waited.append(flow)
            if pushed == wf.BY_PATHS:
                by_paths.append(flow)
        elif pulled in (wf.RUNS, wf.BY_PATHS):
            pull_only.append(flow)
    lead = f"GitHub requires no check for {target}, so Moxi goes by the workflow files."
    if not waited and not pull_only:
        found.say(f"A build would wait for: nothing, since no workflow runs for a build's "
                  f"branch, so a build would be held for ever. {lead}")
        return
    parts = []
    for flow in (*waited, *pull_only):
        excused, _meant = _excused(flow, target, pull_only=flow in pull_only)
        excused += wf.skipped_with(flow, excused)
        parts.append(f"{flow.file_name}, every job" if not excused else flow.file_name)
    found.say(f"A build would wait for: {_names(parts)}. {lead}")
    for flow in by_paths:
        found.say(f"{flow.file_name} is not waited for where a build changes no file its "
                  "path filter takes in.")
    _say_skippable(found, waited, pull_only, target)
    for flow in pull_only:
        found.say(f"{flow.file_name} runs only for pull requests into {target}, and Moxi "
                  "opens none, so nothing would run it for a build, which would be held "
                  f"for ever. To run it for builds, add {PUSH_LINE} in {flow.file_name}.")
    _say_states(found, (*waited, *pull_only), states, states_problem)


def _excused(flow: wf.Workflow, target: str, *,
             pull_only: bool) -> tuple[tuple[wf.Job, ...], tuple[wf.Job, ...]]:
    """The skippable jobs of `flow` a build's run may skip and go unwaited for, and those
    meant for a pull request, which a build's run that skips them is held by. In a workflow
    that runs only for pull requests every skippable job is of the first kind: the
    workflow itself is the hold."""
    also_pull = not pull_only and wf.for_pull_request(flow, target).word in (wf.RUNS,
                                                                             wf.BY_PATHS)
    excused, meant = [], []
    for job in wf.skippable(flow):
        (meant if also_pull and wf.speaks_of_pull_request(job, flow=flow) else excused).append(job)
    return tuple(excused), tuple(meant)


def _say_skippable(found: Look, waited: Sequence[wf.Workflow],
                   pull_only: Sequence[wf.Workflow], target: str) -> None:
    skipped, meant, with_it = [], [], []
    for flow in (*waited, *pull_only):
        excused, held = _excused(flow, target, pull_only=flow in pull_only)
        skipped += [f"{job.name}, in {flow.file_name}" for job in excused]
        meant += [f"{job.name}, in {flow.file_name}" for job in held]
        with_it += [f"{job.name}, in {flow.file_name}"
                    for job in wf.skipped_with(flow, excused)]
    if skipped:
        found.say(f"Not waited for when its own condition skips it: {'; '.join(skipped)}.")
    if with_it:
        found.say("Not waited for when a job it needs is skipped by its condition: "
                  f"{'; '.join(with_it)}.")
    for one in meant:
        found.say(f"{one}, is meant for a pull request, and Moxi opens none, so a build "
                  "whose run skips it would be held for ever.")
    for flow in (*waited, *pull_only):
        for job in flow.jobs:
            held = wf.held_by(flow, job.key) if job.condition is not None else None
            if held is not None:
                found.say(f"A build is held whenever {job.name}, in {flow.file_name}, is "
                          f"skipped, since {held.where} reads {held.words}.")
            elif job.condition is not None and job not in wf.skippable(flow):
                found.say(f"{job.name}, in {flow.file_name}, is waited for even when its "
                          "condition skips it, since what decides it isn't all in this "
                          "file, so a build whose run skips it would be held for ever.")
    if skipped or meant:
        found.say(NOT_COMPARED)


def _say_states(found: Look, flows: Sequence[wf.Workflow], states,
                states_problem: str | None, *, held: str = "so a build would be held for "
                                                         "ever") -> None:
    if states_problem is not None:
        found.say(f"Moxi couldn't read which workflows are switched on at GitHub: "
                  f"{states_problem}")
        return
    for flow in flows:
        state = states.get(flow.path)
        if state is None or state.is_active:
            continue
        found.say(f"{flow.file_name} is switched off on GitHub, {held}. Switch it on there, "
                  "or take the file out.")


def run(key: str, *, settings, say: Callable[[str], None]) -> int:
    """Say the look at `key` line by line; 0 once it was made, whatever it found."""
    found = look(key, settings=settings)
    for line in found.lines:
        say(line)
    return 0
