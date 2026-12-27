"""A run of named test files, at one commit, on GitHub's hosted Windows or macOS.

A request, a JSON file, says which commit, which system, and what one or two jobs run:

    {"name": "words", "commit": "<40 hex digits>", "system": "windows",
     "jobs": [{"name": "pages", "limit_minutes": 40, "steps": [
       {"node": ["packages/ui/web/test/clock.test.mjs"]},
       {"package": "ui", "files": ["tests/test_web.py"], "workers": 4},
       {"package": "ui", "files": ["tests/test_menu_browser.py"],
        "engine": "chromium", "only": "menu", "workers": 2}]}]}

`read_request` holds the request's rules, and every reader of a request goes through it.
A `node` step names files from the repository's root; a `package` step names files from
the package's folder, with pytest's worker count (`workers`, 0 for no worker processes),
the text of its `-k` (`only`) and, for browser tests, the `engine`.

The verbs, the first three for the machine a run is asked for on, the last two for the
workflow's own jobs:

- `start --request FILE` makes a commit that holds only the request, this program, the
  workflow and a `.public-paths` that names them, its one parent the commit to test, and
  pushes it to a new branch, `ci-full/files-<name>-<first 8 digits of it>`. The workflow
  there is the only one the push starts. No branch, index or file of the checkout
  changes. It prints the commit, the branch and the run's address.
- `remove BRANCH` deletes such a branch once its run has ended, and refuses any other.
- `result COMMIT --to DIR` looks once at the run of the request commit COMMIT, puts each
  job's log, JUnit files and traces in a folder of its own under DIR, and prints each
  log's last lines.
- `rows` runs in the workflow's first job, at the root of the request commit's checkout.
  It refuses a request whose commit isn't that commit's one parent, and writes the jobs'
  matrix rows to the step's output file.
- `run --job NAME` runs in a job, at the root of the tested commit's checkout. It puts in
  what the job's steps need (the workspace, npm's packages, the browsers), then runs each
  step in order; a red step doesn't stop the next. It keeps the whole output (`LOG_NAME`),
  each step's JUnit file, a Node step's counts of each file and the browser tests' traces
  in the folder `--to`.

A job's log ends with `ended r=0` only when every step ran to its end and passed, else
with `ended r=1`. A step is red when it failed, collected no test, skipped every test it
collected, left no JUnit file that can be read, or didn't run because something it needs
couldn't be put in. It is red too when one of the files it names ran no test, whatever the
others did: a file with no test in it, with none that `only` or the `engine` leaves, or
with every test skipped. The reason is a line of its own that starts `red: ` and names each
file that ran no test. The job's
`limit_minutes` counts from the first command `run` starts. Past it the step is ended with
what it started, all but a process that left the step's process group (on Windows, its job
object) on purpose; the log says `cut: <step> after <n> minutes`, and the steps after it
don't run.

`start` and `remove` push through the repository's own hooks, to the remote that is the
repository `gh` names for the checkout; a hook that refuses stops them with its words
shown. `start` begins nothing while a run of such a branch is queued or going, while a
run of a merge queue's candidate has a job waiting for a machine, or when GitHub gives no
answer.

It uses only the standard library, `git` and `gh`, runs from inside a checkout of the
repository on Linux, macOS and Windows, and starts every process from a list, never
through a shell. A refusal or a red run exits 1, and what a later try may answer exits 75:
a run still going or not listed yet, a busy queue, a GitHub that gives no answer.
"""

from __future__ import annotations

import argparse
import codecs
import ctypes
import functools
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

# --- the request -------------------------------------------------------------------------

#: Each system a request may name, with the hosted runner its jobs run on.
SYSTEMS = {"windows": "windows-latest", "macos": "macos-latest"}
#: The browser engines a step may name.
ENGINES = ("chromium", "firefox", "webkit")
#: The most jobs a request has.
MOST_JOBS = 2
#: A job's time limit in minutes, the least and the most.
LIMIT_MINUTES = (5, 120)
#: How much longer than the request's limit GitHub lets a job run, in minutes: room for
#: the set-up before the program's clock starts, and for the upload after it.
BACKSTOP_MINUTES = 15
#: A pytest step's worker count, the least (no worker processes) and the most, and the
#: count of a step that names none.
WORKERS = (0, 16)
DEFAULT_WORKERS = 2
#: The most characters of a step's `only`.
ONLY_CHARS = 200
#: The request's place in the request commit's tree.
REQUEST_PATH = "request.json"
#: This program's and the workflow's places in the repository, and in that tree.
PROGRAM_PATH = "tools/ci/files.py"
WORKFLOW_PATH = ".github/workflows/files.yml"

_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
_COMMIT = re.compile(r"[0-9a-f]{40}")

#: The exit status of a refusal or a red run.
RED = 1
#: The exit status of what a later try may answer.
LATER = 75


class Refused(Exception):
    """What was asked can't be done; the words name the field or the reason."""


class Later(Exception):
    """There is no answer yet; the words say what stands in the way."""


@dataclass(frozen=True)
class Step:
    """One step of a job: Node files from the repository's root when `package` is None,
    else pytest files from the package's folder, `package_dir`."""

    files: tuple[str, ...]
    package: str | None = None
    package_dir: str = ""
    engine: str | None = None
    only: str | None = None
    workers: int = DEFAULT_WORKERS


@dataclass(frozen=True)
class Job:
    name: str
    limit_minutes: int
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Request:
    name: str
    commit: str
    system: str
    jobs: tuple[Job, ...]
    #: The request as plain JSON values.
    data: dict[str, object]


def git(root: Path, *args: str, stdin_data: bytes | None = None,
        ) -> subprocess.CompletedProcess[bytes]:
    """`git <args>` in `root`, with its output as bytes."""
    given: dict[str, object] = ({"stdin": subprocess.DEVNULL} if stdin_data is None
                                else {"input": stdin_data})
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, check=False,
                              **given)
    except OSError as exc:
        raise Refused(f"git can't be run ({exc})") from exc


def git_out(root: Path, *args: str, stdin_data: bytes | None = None) -> bytes:
    """What `git <args>` prints; `Refused` with git's words when it fails."""
    done = git(root, *args, stdin_data=stdin_data)
    if done.returncode != 0:
        said = done.stderr.decode("utf-8", "replace").strip()
        raise Refused(f"git {args[0]} failed: {said or f'exit {done.returncode}'}")
    return done.stdout


def _no_twice(pairs: Sequence[tuple[str, object]]) -> dict[str, object]:
    found: dict[str, object] = {}
    for key, value in pairs:
        if key in found:
            raise Refused(f"{key}: given twice")
        found[key] = value
    return found


def _table(value: object, where: str, needed: Sequence[str],
           allowed: Sequence[str] = ()) -> dict[str, object]:
    """`value` when it is an object with every key of `needed` and no key outside
    `needed` and `allowed`."""
    if not isinstance(value, dict):
        raise Refused(f"{where or 'the request'}: not an object")
    before = f"{where}." if where else ""
    for key in value:
        if key not in needed and key not in allowed:
            raise Refused(f"{before}{key}: unknown key")
    for key in needed:
        if key not in value:
            raise Refused(f"{before}{key}: missing")
    return value


def _name(value: object, where: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise Refused(f"{where}: {value!r} isn't 1 to 40 lower-case letters, digits and "
                      f"'-', the first a letter or digit")
    return value


def _choice(value: object, where: str, choices: Sequence[str]) -> str:
    if not isinstance(value, str) or value not in choices:
        raise Refused(f"{where}: {value!r} is none of {', '.join(choices)}")
    return value


def _count(value: object, where: str, least: int, most: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not least <= value <= most:
        raise Refused(f"{where}: {value!r} isn't a whole number from {least} to {most}")
    return value


def _list(value: object, where: str) -> list[object]:
    if not isinstance(value, list) or not value:
        raise Refused(f"{where}: not a list with something in it")
    return value


def _only(value: object, where: str) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > ONLY_CHARS
            or not value.isprintable()):
        raise Refused(f"{where}: {value!r} isn't one line of 1 to {ONLY_CHARS} characters")
    return value


class _Tree:
    """What the checks read of the tested commit: its files and its packages."""

    def __init__(self, root: Path, commit: str) -> None:
        kind = git(root, "cat-file", "-t", commit)
        if kind.returncode != 0 or kind.stdout.strip() != b"commit":
            raise Refused(f"commit: {commit} isn't a commit of this repository")
        self.files: set[str] = set()
        for entry in git_out(root, "ls-tree", "-r", "-z", "--full-tree",
                             commit).split(b"\0"):
            meta, _, path = entry.partition(b"\t")
            if meta.startswith(b"100"):
                self.files.add(path.decode("utf-8", "surrogateescape"))
        try:
            text = git_out(root, "cat-file", "blob", f"{commit}:pyproject.toml")
            members = tomllib.loads(text.decode("utf-8"))["tool"]["uv"]["workspace"][
                "members"]
            #: Each workspace package's folder, by the package's name.
            self.packages = {member.rpartition("/")[2]: member for member in members}
        except (Refused, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise Refused(f"commit: {commit} holds no uv workspace ({exc})") from exc


def _files(value: object, where: str, tree: _Tree, inside: str = "") -> tuple[str, ...]:
    """The files a step names, each a file of the commit's tree under the folder
    `inside`."""
    found = []
    for position, path in enumerate(_list(value, where)):
        at = f"{where}[{position}]"
        if not isinstance(path, str) or not path:
            raise Refused(f"{at}: {path!r} isn't a path")
        if "\\" in path:
            raise Refused(f"{at}: {path!r} holds a backslash")
        if path.startswith("/") or re.match(r"[A-Za-z]:", path):
            raise Refused(f"{at}: {path!r} is absolute")
        if path.startswith("-"):
            raise Refused(f"{at}: {path!r} starts with '-'")
        if ".." in path.split("/"):
            raise Refused(f"{at}: {path!r} holds '..'")
        if (f"{inside}/{path}" if inside else path) not in tree.files:
            raise Refused(f"{at}: {path!r} isn't a file of the commit"
                          + (f" under {inside}" if inside else ""))
        found.append(path)
    return tuple(found)


def _step(value: object, where: str, tree: _Tree) -> Step:
    if isinstance(value, dict) and "node" in value:
        _table(value, where, ("node",))
        return Step(files=_files(value["node"], f"{where}.node", tree))
    step = _table(value, where, ("package", "files"), ("engine", "only", "workers"))
    package = step["package"]
    if not isinstance(package, str) or package not in tree.packages:
        raise Refused(f"{where}.package: {package!r} isn't a workspace package at the "
                      f"commit")
    package_dir = tree.packages[package]
    return Step(
        files=_files(step["files"], f"{where}.files", tree, package_dir),
        package=package, package_dir=package_dir,
        engine=(_choice(step["engine"], f"{where}.engine", ENGINES)
                if "engine" in step else None),
        only=_only(step["only"], f"{where}.only") if "only" in step else None,
        workers=(_count(step["workers"], f"{where}.workers", *WORKERS)
                 if "workers" in step else DEFAULT_WORKERS))


def read_request(text: str, root: Path) -> Request:
    """The request `text` holds, checked against its commit in the repository at `root`.
    Raises `Refused`, naming the field, at the first rule it breaks."""
    try:
        data = json.loads(text, object_pairs_hook=_no_twice)
    except (ValueError, RecursionError) as exc:
        raise Refused(f"the request isn't JSON ({exc})") from exc
    _table(data, "", ("name", "commit", "system", "jobs"))
    name = _name(data["name"], "name")
    system = _choice(data["system"], "system", tuple(SYSTEMS))
    commit = data["commit"]
    if not isinstance(commit, str) or not _COMMIT.fullmatch(commit):
        raise Refused(f"commit: {commit!r} isn't 40 lower-case hex digits")
    given = _list(data["jobs"], "jobs")
    if len(given) > MOST_JOBS:
        raise Refused(f"jobs: {len(given)} jobs, and a request has {MOST_JOBS} at most")
    tree = _Tree(root, commit)
    jobs: list[Job] = []
    for position, value in enumerate(given):
        where = f"jobs[{position}]"
        job = _table(value, where, ("name", "limit_minutes", "steps"))
        job_name = _name(job["name"], f"{where}.name")
        if job_name in [one.name for one in jobs]:
            raise Refused(f"{where}.name: two jobs are named {job_name!r}")
        limit = _count(job["limit_minutes"], f"{where}.limit_minutes", *LIMIT_MINUTES)
        steps = tuple(_step(step, f"{where}.steps[{number}]", tree) for number, step
                      in enumerate(_list(job["steps"], f"{where}.steps")))
        jobs.append(Job(name=job_name, limit_minutes=limit, steps=steps))
    return Request(name=name, commit=commit, system=system, jobs=tuple(jobs), data=data)


def read_request_file(path: Path, root: Path) -> Request:
    """`read_request` of the file `path`, a byte order mark at its start passed over."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"the request {path} can't be read ({exc})") from exc
    return read_request(text, root)


def repository_root() -> Path:
    """The root of the checkout the program was started in."""
    out = git_out(Path.cwd(), "rev-parse", "--show-toplevel")
    return Path(out.decode("utf-8", "surrogateescape").rstrip("\r\n"))


# --- GitHub, through gh ------------------------------------------------------------------

#: How long one call of gh may take, in seconds.
GH_S = 120
#: Items asked for per page: GitHub can fail a request for 100 of a big run's jobs.
PAGE_SIZE = 50
#: The states of a run that hasn't ended, in the order a run passes through them, so one
#: that moves on between two reads is seen in the second.
GOING = ("requested", "waiting", "pending", "queued", "in_progress")

BRANCH_PREFIX = "ci-full/files-"
_BRANCH = re.compile(re.escape(BRANCH_PREFIX) + _NAME.pattern + "-[0-9a-f]{8}")
CANDIDATE_PREFIX = "ci/queue-"


def gh(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    """`gh <args>` in the checkout `root`, with its output as bytes."""
    try:
        return subprocess.run([tool("gh"), *args], cwd=root, stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=GH_S, check=False)
    except subprocess.TimeoutExpired as exc:
        raise Later(f"GitHub gave no answer in {GH_S} s") from exc
    except OSError as exc:
        raise Refused(f"gh can't be run ({exc})") from exc


def gh_out(root: Path, *args: str) -> bytes:
    """What `gh <args>` prints; `Later` with gh's words when it fails."""
    done = gh(root, *args)
    if done.returncode != 0:
        said = done.stderr.decode("utf-8", "replace").strip()
        raise Later(f"GitHub gave no answer: {said or f'gh exit {done.returncode}'}")
    return done.stdout


def ask(root: Path, path: str) -> dict[str, object]:
    """The object GitHub's API gives at `path`."""
    try:
        found = json.loads(gh_out(root, "api", path))
    except ValueError as exc:
        raise Later(f"GitHub's answer isn't JSON ({exc})") from exc
    if not isinstance(found, dict):
        raise Later("GitHub's answer isn't an object")
    return found


def ask_all(root: Path, path: str, key: str) -> list[dict[str, object]]:
    """Every item of the list `key` GitHub's API gives at `path`, page by page."""
    found: list[dict[str, object]] = []
    number = 1
    while True:
        body = ask(root, f"{path}{'&' if '?' in path else '?'}per_page={PAGE_SIZE}"
                         f"&page={number}")
        items = body.get(key)
        if not isinstance(items, list):
            raise Later(f"GitHub's answer holds no {key}")
        found += items
        if len(items) < PAGE_SIZE:
            return found
        number += 1


@dataclass(frozen=True)
class Repository:
    """The repository gh names for the checkout: `<owner>/<name>` and its page."""

    name: str
    url: str


def the_repository(root: Path) -> Repository:
    found = ask(root, "repos/{owner}/{repo}")
    name, url = found.get("full_name"), found.get("html_url")
    if not isinstance(name, str) or not isinstance(url, str):
        raise Later("GitHub's answer names no repository")
    return Repository(name=name, url=url)


def remote_of(root: Path, repository: Repository) -> str:
    """The git remote pushes to `repository` go to, `origin` first."""
    address = re.compile(rf"(?:.*[/:\\])?{re.escape(repository.name)}(?:\.git)?/?",
                         re.IGNORECASE)
    names = git_out(root, "remote").decode("utf-8", "surrogateescape").split()
    for name in sorted(names, key=lambda one: one != "origin"):
        url = git_out(root, "remote", "get-url", "--push", name)
        if address.fullmatch(url.decode("utf-8", "surrogateescape").strip()):
            return name
    raise Refused(f"no git remote here pushes to {repository.name}")


def files_runs(root: Path, repository: Repository, query: str) -> list[dict[str, object]]:
    """The runs of this program's workflow that `query` finds, newest first."""
    found = ask_all(root, f"repos/{repository.name}/actions/runs?{query}", "workflow_runs")
    return sorted((one for one in found
                   if str(one.get("path", "")).partition("@")[0] == WORKFLOW_PATH),
                  key=lambda one: one["id"], reverse=True)


def busy(root: Path, repository: Repository) -> str | None:
    """Why no run may start now: another run of test files hasn't ended, or a job of a
    merge queue's candidate waits for a machine. None when one may."""
    going: dict[object, dict[str, object]] = {}
    for status in GOING:
        for one in ask_all(root, f"repos/{repository.name}/actions/runs?status={status}",
                           "workflow_runs"):
            going[one["id"]] = one
    for one in going.values():
        branch = str(one.get("head_branch"))
        if branch.startswith(BRANCH_PREFIX):
            return f"the run of {branch} hasn't ended: {one.get('html_url')}"
        if branch.startswith(CANDIDATE_PREFIX):
            jobs = ask_all(root, f"repos/{repository.name}/actions/runs/{one['id']}/jobs"
                                 f"?filter=latest", "jobs")
            # A run that lists no job yet waits for its first machine.
            if not jobs or any(job.get("status") == "queued" for job in jobs):
                return (f"the merge candidate {branch} waits for a machine: "
                        f"{one.get('html_url')}")
    return None


def push(root: Path, remote: str, refspec: str) -> tuple[int, str]:
    """`git push` of the one `refspec` through the repository's hooks, whose words go to
    standard error. Returns git's exit status and its report."""
    try:
        done = subprocess.run(["git", "push", "--porcelain", "--no-follow-tags", remote,
                               refspec], cwd=root, stdout=subprocess.PIPE, check=False)
    except OSError as exc:
        raise Refused(f"git can't be run ({exc})") from exc
    report = done.stdout.decode("utf-8", "replace")
    if done.returncode != 0:
        print(report, file=sys.stderr, end="", flush=True)
    return done.returncode, report


# --- start and remove --------------------------------------------------------------------

#: How often GitHub is asked for a started run's address, and the pause between, in
#: seconds.
ADDRESS_TRIES = 10
ADDRESS_PAUSE_S = 3
#: The pause between tries, `time.sleep`; a test replaces it.
pause = time.sleep

#: The request commit's own `.public-paths`: every path of its tree, one a line.
PUBLIC_PATHS = f"""\
# Which tracked paths are public: the whole tree of a request to run test files.
public {WORKFLOW_PATH}
public {REQUEST_PATH}
public {PROGRAM_PATH}
private .public-paths
"""


def program_root() -> Path:
    """The root of the repository this program's own file is in."""
    return Path(__file__).resolve().parents[2]


def _blob(root: Path, data: bytes, *options: str) -> str:
    return git_out(root, "hash-object", "-w", "--stdin", *options,
                   stdin_data=data).decode("ascii").strip()


def _make_tree(root: Path, files: dict[str, str]) -> str:
    """The git tree of `files`, each a blob's id by its path."""
    entries = []
    folders: dict[str, dict[str, str]] = {}
    for path, blob in files.items():
        top, _, rest = path.partition("/")
        if rest:
            folders.setdefault(top, {})[rest] = blob
        else:
            entries.append(f"100644 blob {blob}\t{top}")
    entries += [f"040000 tree {_make_tree(root, inside)}\t{top}"
                for top, inside in folders.items()]
    return git_out(root, "mktree", stdin_data="".join(
        f"{one}\n" for one in entries).encode("utf-8")).decode("ascii").strip()


def make_commit(root: Path, request: Request) -> str:
    """The request commit of `request`, which no branch holds yet."""
    files = {REQUEST_PATH: _blob(root, (json.dumps(request.data, indent=2) + "\n").encode()),
             ".public-paths": _blob(root, PUBLIC_PATHS.encode())}
    for path in (WORKFLOW_PATH, PROGRAM_PATH):
        try:
            data = (program_root() / path).read_bytes()
        except OSError as exc:
            raise Refused(f"{path} can't be read ({exc})") from exc
        # With its path, git stores the text as a commit of that file would.
        files[path] = _blob(root, data, f"--path={path}")
    message = f"test files: {request.name} on {request.system}"
    return git_out(root, "commit-tree", _make_tree(root, files), "-p", request.commit, "-m",
                   message).decode("ascii").strip()


def start(args: argparse.Namespace) -> int:
    root = repository_root()
    request = read_request_file(args.request, root)
    repository = the_repository(root)
    remote = remote_of(root, repository)
    why = busy(root, repository)
    if why is not None:
        raise Later(f"nothing started: {why}")
    commit = make_commit(root, request)
    branch = f"{BRANCH_PREFIX}{request.name}-{commit[:8]}"
    status, report = push(root, remote, f"{commit}:refs/heads/{branch}")
    if status != 0:
        raise Refused(f"the push of {branch} didn't go through, for the reason above; "
                      f"nothing started")
    if not any(line.startswith("*\t") for line in report.splitlines()):
        raise Refused(f"{branch} was there already; nothing started")
    print(f"commit: {commit}\nbranch: {branch}", flush=True)
    print(f"run: {_address(root, repository, commit, branch)}", flush=True)
    return 0


def _address(root: Path, repository: Repository, commit: str, branch: str) -> str:
    """The address of the run of `commit`, or of the branch's list of runs when GitHub
    doesn't list the run in time."""
    for left in reversed(range(ADDRESS_TRIES)):
        try:
            found = files_runs(root, repository, f"head_sha={commit}")
        except Later:
            found = []
        if found:
            return str(found[0].get("html_url"))
        if left:
            pause(ADDRESS_PAUSE_S)
    return f"not listed yet; see {repository.url}/actions?query=branch%3A{branch}"


def remove(args: argparse.Namespace) -> int:
    branch = args.branch
    if not _BRANCH.fullmatch(branch):
        raise Refused(f"{branch} isn't a {BRANCH_PREFIX}<name>-<8 hex digits> branch")
    root = repository_root()
    repository = the_repository(root)
    remote = remote_of(root, repository)
    found = files_runs(root, repository, f"branch={branch}")
    if not found:
        raise Later(f"{branch} stays: GitHub lists no run of it")
    for one in found:
        if one.get("status") != "completed":
            raise Later(f"{branch} stays: its run hasn't ended: {one.get('html_url')}")
    status, _report = push(root, remote, f":refs/heads/{branch}")
    if status != 0:
        raise Refused(f"{branch} stays: its deletion didn't go through, for the reason "
                      f"above")
    print(f"removed {branch}", flush=True)
    return 0


# --- result ------------------------------------------------------------------------------

#: How many of a log's last lines are printed.
LAST_LINES = 20
#: The file a job's log on GitHub goes to when the job kept no log of its own.
GITHUB_LOG_NAME = "github.log"


def kept_name(job: str) -> str:
    """The name of what `job` keeps: its artifact, and its folder where that is put."""
    return f"files-{job}"


def shown_name(job: str) -> str:
    """The name GitHub lists `job` under."""
    return f"files ({job})"


def _requested_jobs(root: Path, repository: Repository, commit: str) -> list[str]:
    """The names of the jobs the request commit asks for, read here or from GitHub."""
    here = git(root, "cat-file", "blob", f"{commit}:{REQUEST_PATH}")
    text = here.stdout if here.returncode == 0 else gh_out(
        root, "api", "-H", "Accept: application/vnd.github.raw+json",
        f"repos/{repository.name}/contents/{REQUEST_PATH}?ref={commit}")
    try:
        return [_name(job["name"], "name") for job in json.loads(text)["jobs"]]
    except (ValueError, KeyError, TypeError, Refused) as exc:
        raise Refused(f"{commit} holds no request ({exc})") from exc


def _fetch(root: Path, repository: Repository, run_id: object, job: str,
           found: dict[str, object] | None, artifacts: Sequence[str],
           into: Path) -> Path | None:
    """Put what `job` kept into the new folder `into`, or its log on GitHub when it kept
    nothing. Returns the log, or None when there is none at all."""
    into.mkdir()
    if kept_name(job) in artifacts:
        gh_out(root, "run", "download", str(run_id), "-R", repository.name, "-n",
               kept_name(job), "-D", str(into))
        if (into / LOG_NAME).is_file():
            return into / LOG_NAME
    if found is None:
        return None
    log = gh(root, "api", f"repos/{repository.name}/actions/jobs/{found['id']}/logs")
    if log.returncode != 0:
        return None
    (into / GITHUB_LOG_NAME).write_bytes(log.stdout)
    return into / GITHUB_LOG_NAME


def _why_red(found: dict[str, object] | None, log: Path | None,
             lines: Sequence[str]) -> str | None:
    """Why a job is red, or None when it is green."""
    if found is None:
        return "the run has no such job"
    if log is None or log.name != LOG_NAME:
        return f"{found.get('conclusion')}, and it kept no log"
    if not lines or lines[-1] != ENDED_GREEN:
        return f"{found.get('conclusion')}, and its log doesn't end with {ENDED_GREEN!r}"
    if found.get("conclusion") != "success":
        return str(found.get("conclusion"))
    return None


def result(args: argparse.Namespace) -> int:
    commit = args.commit
    if not _COMMIT.fullmatch(commit):
        raise Refused(f"{commit} isn't a commit's 40 lower-case hex digits")
    root = repository_root()
    repository = the_repository(root)
    runs = files_runs(root, repository, f"head_sha={commit}")
    if not runs:
        raise Later(f"GitHub lists no run of {commit} yet")
    newest = runs[0]
    if newest.get("status") != "completed":
        raise Later(f"the run hasn't ended ({newest.get('status')}): "
                    f"{newest.get('html_url')}")
    names = _requested_jobs(root, repository, commit)
    to = args.to.absolute()
    for name in names:
        if (to / kept_name(name)).exists():
            raise Refused(f"--to {to}: {kept_name(name)} is there already")
    at = f"repos/{repository.name}/actions/runs/{newest['id']}"
    jobs = {one.get("name"): one for one in ask_all(root, f"{at}/jobs?filter=latest", "jobs")}
    artifacts = [str(one.get("name")) for one in ask_all(root, f"{at}/artifacts", "artifacts")
                 if not one.get("expired")]
    green = newest.get("conclusion") == "success"
    print(f"run: {newest.get('conclusion')}: {newest.get('html_url')}", flush=True)
    to.mkdir(parents=True, exist_ok=True)
    # Everything is fetched before anything is put in place, so a fetch that fails halfway
    # leaves the folder as it was.
    fetched_dir = Path(tempfile.mkdtemp(prefix=".files-", dir=to))
    try:
        said: list[str] = []
        for name in names:
            found = jobs.get(shown_name(name))
            log = _fetch(root, repository, newest["id"], name, found, artifacts,
                         fetched_dir / kept_name(name))
            lines = [] if log is None else log.read_text(
                encoding="utf-8", errors="replace").rstrip().splitlines()
            why = _why_red(found, log, lines)
            green = green and why is None
            said.append(f"job {name}: {'green' if why is None else f'red: {why}'}")
            said += [f"    {line}" for line in lines[-LAST_LINES:]]
        for name in names:
            os.replace(fetched_dir / kept_name(name), to / kept_name(name))
    finally:
        shutil.rmtree(fetched_dir, ignore_errors=True)
    print("\n".join([*said, "green" if green else "red"]), flush=True)
    return 0 if green else RED


# --- rows --------------------------------------------------------------------------------

def rows(request: Request) -> list[dict[str, object]]:
    """The workflow's matrix rows, one a job: its name, its runner, and the minutes after
    which GitHub ends it."""
    return [{"name": job.name, "os": SYSTEMS[request.system],
             "limit": job.limit_minutes + BACKSTOP_MINUTES} for job in request.jobs]


def write_rows(args: argparse.Namespace) -> int:
    output = os.environ.get("GITHUB_OUTPUT")
    if not output:
        raise Refused("GITHUB_OUTPUT must be set")
    root = repository_root()
    request = read_request_file(root / REQUEST_PATH, root)
    parents = git_out(root, "rev-parse", "HEAD^@").decode("ascii").split()
    if parents != [request.commit]:
        raise Refused(f"commit: {request.commit} isn't the one parent of the request's "
                      f"commit")
    found = json.dumps(rows(request))
    print(f"{request.name}: {request.commit} on {request.system}: {found}", flush=True)
    with open(output, "a", encoding="utf-8") as fh:
        fh.write(f"jobs={found}\n")
    return 0


# --- run ---------------------------------------------------------------------------------

#: The whole output of a job, in the folder it keeps.
LOG_NAME = "log.txt"
#: The last line of a job's log: every step ran to its end and passed, or not.
ENDED_GREEN = "ended r=0"
ENDED_RED = "ended r=1"
#: How long Playwright's install may take, in seconds.
BROWSERS_S = 600
#: How long the output of a process that ended is still read, in seconds: a process it
#: left behind can hold the pipe open.
DRAIN_S = 10
#: How long an ended process has to be gone, in seconds.
END_S = 30
#: Whether each command is started in a job object, as Windows needs; a test replaces it.
ON_WINDOWS = os.name == "nt"


class Log:
    """A job's output, written to standard output and to the file `path` as it comes, as
    UTF-8."""

    def __init__(self, path: Path) -> None:
        self._fh = open(path, "w", encoding="utf-8", errors="replace", newline="")
        self._lock = threading.Lock()
        self._fresh = True

    def write(self, text: str, unless: threading.Event | None = None) -> None:
        """`text` as it is, or nothing once `unless` is set."""
        if not text:
            return
        with self._lock:
            if unless is not None and unless.is_set():
                return
            for stream in (self._fh, sys.stdout):
                stream.write(text)
                stream.flush()
            self._fresh = text.endswith("\n")

    def say(self, line: str) -> None:
        """`line` on a line of its own."""
        self.write(("" if self._fresh else "\n") + line + "\n")

    def close(self) -> None:
        self._fh.close()


# Windows' names and numbers for its calls below. The structures use types of a fixed size,
# so they are laid out alike on every 64-bit system.
_CREATE_SUSPENDED = 0x4
_EXTENDED_LIMITS = 9
_BREAKAWAY_OK = 0x800
_SET_QUOTA_AND_TERMINATE = 0x100 | 0x1
_SNAPSHOT_THREADS = 0x4
_SUSPEND_RESUME = 0x2
_NO_SNAPSHOT = ctypes.c_void_p(-1).value
_NOT_RESUMED = 0xFFFFFFFF


class _BasicLimits(ctypes.Structure):
    """Windows' JOBOBJECT_BASIC_LIMIT_INFORMATION."""

    _fields_ = [("process_user_time", ctypes.c_int64), ("job_user_time", ctypes.c_int64),
                ("flags", ctypes.c_uint32), ("least_working_set", ctypes.c_size_t),
                ("most_working_set", ctypes.c_size_t), ("most_processes", ctypes.c_uint32),
                ("affinity", ctypes.c_size_t), ("priority_class", ctypes.c_uint32),
                ("scheduling_class", ctypes.c_uint32)]


class _ExtendedLimits(ctypes.Structure):
    """Windows' JOBOBJECT_EXTENDED_LIMIT_INFORMATION."""

    _fields_ = [("basic", _BasicLimits), ("io_counters", ctypes.c_uint64 * 6),
                ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                ("peak_process_memory", ctypes.c_size_t),
                ("peak_job_memory", ctypes.c_size_t)]


class _ThreadEntry(ctypes.Structure):
    """Windows' THREADENTRY32."""

    _fields_ = [("size", ctypes.c_uint32), ("usage", ctypes.c_uint32),
                ("thread_id", ctypes.c_uint32), ("process_id", ctypes.c_uint32),
                ("base_priority", ctypes.c_int32), ("delta_priority", ctypes.c_int32),
                ("flags", ctypes.c_uint32)]


@functools.cache
def _kernel32() -> ctypes.CDLL:
    """Windows' calls the job objects need, with their argument and result types."""
    dll = ctypes.WinDLL("kernel32", use_last_error=True)
    handle, pointer, number, truth = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32,
                                      ctypes.c_int)
    entry = ctypes.POINTER(_ThreadEntry)
    for name, gives, *takes in (
            ("CloseHandle", truth, handle),
            ("CreateJobObjectW", handle, pointer, ctypes.c_wchar_p),
            ("SetInformationJobObject", truth, handle, ctypes.c_int, pointer, number),
            ("AssignProcessToJobObject", truth, handle, handle),
            ("TerminateJobObject", truth, handle, number),
            ("OpenProcess", handle, number, truth, number),
            ("CreateToolhelp32Snapshot", handle, number, number),
            ("Thread32First", truth, handle, entry),
            ("Thread32Next", truth, handle, entry),
            ("OpenThread", handle, number, truth, number),
            ("ResumeThread", number, handle)):
        call = getattr(dll, name)
        call.restype, call.argtypes = gives, takes
    return dll


def _windows_error(what: str) -> OSError:
    code = ctypes.get_last_error()
    return OSError(0, f"{what} failed: {ctypes.FormatError(code)}", None, code)


def _close_handle(handle: int) -> None:
    _kernel32().CloseHandle(handle)


def _make_job() -> int:
    """The handle of a new job object, whose processes may start one outside it, as a
    detached start of Moxi's does. Closing the handle ends none of them."""
    job = _kernel32().CreateJobObjectW(None, None)
    if not job:
        raise _windows_error("making a job object")
    limits = _ExtendedLimits()
    limits.basic.flags = _BREAKAWAY_OK
    if not _kernel32().SetInformationJobObject(job, _EXTENDED_LIMITS, ctypes.byref(limits),
                                               ctypes.sizeof(limits)):
        error = _windows_error("setting the job object's limits")
        _close_handle(job)
        raise error
    return job


def _put_in_job(job: int, pid: int) -> None:
    process = _kernel32().OpenProcess(_SET_QUOTA_AND_TERMINATE, 0, pid)
    if not process:
        raise _windows_error(f"opening process {pid}")
    try:
        if not _kernel32().AssignProcessToJobObject(job, process):
            raise _windows_error(f"putting process {pid} in its job object")
    finally:
        _close_handle(process)


def _resume(pid: int) -> None:
    """Resume the one thread of the suspended process `pid`, found among all threads,
    since `subprocess` keeps no handle of it."""
    kernel32 = _kernel32()
    snapshot = kernel32.CreateToolhelp32Snapshot(_SNAPSHOT_THREADS, 0)
    if not snapshot or snapshot == _NO_SNAPSHOT:
        raise _windows_error("listing the threads")
    try:
        entry = _ThreadEntry(size=ctypes.sizeof(_ThreadEntry))
        found = kernel32.Thread32First(snapshot, ctypes.byref(entry))
        while found and entry.process_id != pid:
            found = kernel32.Thread32Next(snapshot, ctypes.byref(entry))
    finally:
        _close_handle(snapshot)
    if not found:
        raise OSError(f"process {pid} has no thread to resume")
    thread = kernel32.OpenThread(_SUSPEND_RESUME, 0, entry.thread_id)
    if not thread:
        raise _windows_error(f"opening the thread of process {pid}")
    try:
        if kernel32.ResumeThread(thread) == _NOT_RESUMED:
            raise _windows_error(f"resuming process {pid}")
    finally:
        _close_handle(thread)


def _end_job(job: int) -> None:
    if not _kernel32().TerminateJobObject(job, 1):
        raise _windows_error("ending the job object")


def _start(argv: Sequence[str], cwd: Path) -> tuple[subprocess.Popen[bytes], int | None]:
    """Start `argv` in `cwd`, its output in one pipe: on Windows in a job object of its
    own, whose handle comes second and is the caller's to close, elsewhere in a process
    group of its own. On Windows it runs nothing before it is in the job: it starts
    suspended, and one that can't be put there or resumed is ended, and `OSError`
    raised."""
    pipes = {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE,
             "stderr": subprocess.STDOUT}
    if not ON_WINDOWS:
        return subprocess.Popen(argv, cwd=cwd, start_new_session=True, **pipes), None
    job = _make_job()
    try:
        proc = subprocess.Popen(argv, cwd=cwd, creationflags=_CREATE_SUSPENDED, **pipes)
        try:
            _put_in_job(job, proc.pid)
            _resume(proc.pid)
        except BaseException:
            proc.kill()
            proc.wait()
            proc.stdout.close()
            raise
    except BaseException:
        _close_handle(job)
        raise
    return proc, job


def _end_tree(log: Log, proc: subprocess.Popen[bytes], job: int | None) -> None:
    """End the process this program started and what it started: on Windows every process
    in its `job`, elsewhere every one in the process group made for it. A process that
    left the job or the group on purpose goes on."""
    if job is not None:
        try:
            _end_job(job)
        except OSError as exc:
            log.say(f"what process {proc.pid} started may go on ({exc})")
            proc.kill()
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        if proc.poll() is None:
            proc.kill()
    try:
        proc.wait(timeout=END_S)
    except subprocess.TimeoutExpired:
        pass


def run_command(log: Log, argv: Sequence[str], cwd: Path, until: float) -> int | None:
    """Run `argv` in `cwd` with its output into `log`, and return its exit status, or
    None when it was still going at `until` (a `time.monotonic` time) and was ended, as
    `_end_tree` does. What a command that ends by itself leaves behind goes on. One that
    can't be started, on Windows in a job object, gives 127 and the reason in `log`."""
    log.say(f"$ {shlex.join(argv)}")
    try:
        proc, job = _start(argv, cwd)
    except OSError as exc:
        log.say(f"{argv[0]} can't be started ({exc})")
        return 127
    left = threading.Event()

    def pump() -> None:
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        with proc.stdout as pipe:
            while True:
                data = os.read(pipe.fileno(), 65536)
                log.write(decoder.decode(data, final=not data), unless=left)
                if not data:
                    return

    reader = threading.Thread(target=pump, daemon=True)
    try:
        reader.start()
        status = proc.wait(timeout=max(0.0, until - time.monotonic()))
    except subprocess.TimeoutExpired:
        status = None
    finally:
        try:
            if proc.poll() is None:
                _end_tree(log, proc, job)
        finally:
            if job is not None:
                _close_handle(job)
        if reader.is_alive():
            reader.join(DRAIN_S)
        left.set()
    return status


def tool(name: str) -> str:
    """The program `name` as PATH finds it, so npm's `.cmd` file on Windows too."""
    return shutil.which(name) or name


def uv_run(program: str, *args: str) -> list[str]:
    """The command that runs `program` in the whole workspace's environment."""
    return [tool("uv"), "run", "--locked", "--all-packages", "--all-extras", program,
            *args]


#: A reporter for Node, whose JUnit file doesn't say which file a test is in: one line of
#: JSON for each file with a test or a group in it, its path from the working folder and
#: Node's counts of its tests. Node takes it as an address, so it holds no `#` and no `%`.
NODE_COUNTS = (
    "data:text/javascript,import {realpathSync as real} from 'node:fs'; "
    "import {relative} from 'node:path'; "
    "export default async function* (events) { for await (const {type, data} of events) "
    "if (type === 'test:summary' && data.file) "
    "yield JSON.stringify([relative(real('.'), real(data.file)), data.counts]) + '\\n'; }")


def node_counts_file(report: Path) -> Path:
    """Where a Node step whose JUnit file is `report` puts its counts of each file."""
    return report.with_suffix(".jsonl")


def step_command(step: Step, report: Path, traces_dir: Path) -> list[str]:
    """The command of `step`, which writes its JUnit file to `report`, a Node step's counts
    of each file beside it, and the traces of failed browser tests into `traces_dir`."""
    if step.package is None:
        return [tool("node"), "--test", "--test-reporter=spec",
                "--test-reporter-destination=stdout", "--test-reporter=junit",
                f"--test-reporter-destination={report}", f"--test-reporter={NODE_COUNTS}",
                f"--test-reporter-destination={node_counts_file(report)}", *step.files]
    browser = [] if step.engine is None else [
        "-m", "browser", "--ui-browser", step.engine, "--ui-traces", str(traces_dir)]
    return uv_run("pytest", *browser, "-v", "-rfEs", "-p", "no:cacheprovider",
                  "--tb=short", "-n", str(step.workers), f"--junitxml={report}",
                  *([] if step.only is None else [f"-k{step.only}"]), *step.files)


def _node_files_run(counts_file: Path) -> set[str]:
    """The files `counts_file` counts a test in that wasn't skipped."""
    found = set()
    for line in counts_file.read_text(encoding="utf-8").splitlines():
        path, counts = json.loads(line)
        if counts["passed"] or counts["failed"] or counts["cancelled"]:
            found.add(path.replace("\\", "/"))
    return found


def _pytest_file(step: Step, case: ElementTree.Element) -> str | None:
    """The file of `step` that pytest's `case` is in. Its class name is the file's path
    with dots, then the test's classes; a file that couldn't be collected is a case with
    that path as its name and no class name."""
    place = case.get("classname") or case.get("name") or ""
    found = [path for path in step.files
             if f"{place}.".startswith(path.removesuffix(".py").replace("/", ".") + ".")]
    # `tests/test_a/test_b.py` fits `tests/test_a.py` too, and is the longer.
    return max(found, key=len, default=None)


def judge(step: Step, status: int, report: Path) -> tuple[str, str | None]:
    """What the JUnit file `report` of an ended `step` counts, as text, and why the step
    is red, with each of its files that ran no test, or None when it is green."""
    try:
        cases = list(ElementTree.parse(report).iter("testcase"))
    except (OSError, ElementTree.ParseError, LookupError, ValueError) as exc:
        return "no counts", f"exit {status}, and no JUnit file that can be read ({exc})"
    try:
        files_run = (_node_files_run(node_counts_file(report)) if step.package is None
                     else set())
    except (OSError, LookupError, TypeError, ValueError) as exc:
        return "no counts", f"exit {status}, and no counts of each file ({exc})"
    passed = failed = skipped = 0
    for case in cases:
        # Node names a file that holds no test, or that broke, as a test of its own.
        path = ((case.get("name") or "").replace("\\", "/") if step.package is None
                else _pytest_file(step, case))
        skip = case.find("skipped")
        if skip is not None and skip.get("type") != "pytest.xfail":
            skipped += 1
            continue
        # An expected failure ran; pytest files it with the skips.
        if skip is None and (case.find("failure") is not None
                             or case.find("error") is not None):
            failed += 1
        elif step.package is None and path in step.files:
            # Node reports a file that holds no test as one passed test of its name.
            continue
        else:
            passed += 1
        if path is not None:
            files_run.add(path)
    counts = f"{passed} passed, {failed} failed, {skipped} skipped"
    why = []
    if failed:
        why.append(f"{failed} failed")
    elif not passed and not skipped:
        why.append(f"collected no test (exit {status})")
    elif status != 0:
        why.append(f"exit {status}")
    elif not passed:
        why.append(f"skipped every test it collected ({skipped})")
    idle = [path for path in dict.fromkeys(step.files) if path not in files_run]
    if idle:
        why.append(f"no test ran in {', '.join(idle)}")
    return counts, "; ".join(why) or None


@dataclass(frozen=True)
class Need:
    """Something put in before the steps: its command, and its own limit when it has
    one."""

    label: str
    argv: list[str]
    limit_s: float | None = None


WORKSPACE = "the workspace"
NODE_PACKAGES = "npm's packages"
BROWSERS = "the browsers"


def needs(job: Job) -> list[Need]:
    """What `job`'s steps need put in, in order."""
    found = [Need(WORKSPACE, [tool("uv"), "sync", "--locked", "--all-packages",
                              "--all-extras"])]
    if any(step.package is None for step in job.steps):
        found.append(Need(NODE_PACKAGES, [tool("npm"), "ci", "--ignore-scripts",
                                          "--no-audit", "--no-fund"]))
    engines = [one for one in ENGINES if one in {step.engine for step in job.steps}]
    if engines:
        found.append(Need(BROWSERS, uv_run("playwright", "install", "--with-deps",
                                           *engines), limit_s=BROWSERS_S))
    return found


def _label(number: int, step: Step) -> str:
    kind = step.package or "node"
    return f"step {number} ({kind if step.engine is None else f'{kind}, {step.engine}'})"


def _needed(step: Step) -> tuple[str, ...]:
    if step.package is None:
        return (NODE_PACKAGES,)
    return (WORKSPACE,) if step.engine is None else (WORKSPACE, BROWSERS)


def run_job(root: Path, job: Job, kept_dir: Path, log: Log, *,
            limit_s: float | None = None) -> bool:
    """Put in what `job` needs and run its steps at `root`, the JUnit files and traces
    into `kept_dir`. Returns whether every step ran to its end and passed. `limit_s` takes
    the place of the job's own limit."""
    began = time.monotonic()
    ends = began + (job.limit_minutes * 60 if limit_s is None else limit_s)
    green = True

    def cut(label: str) -> bool:
        log.say(f"cut: {label} after {round((time.monotonic() - began) / 60)} minutes")
        return False

    missing: list[str] = []
    for need in needs(job):
        until = ends if need.limit_s is None else min(ends,
                                                      time.monotonic() + need.limit_s)
        status = run_command(log, need.argv, root, until)
        if status is None and time.monotonic() >= ends:
            return cut(need.label)
        if status != 0:
            why = (f"exit {status}" if status is not None
                   else f"not in after {round(need.limit_s / 60)} minutes")
            log.say(f"red: {need.label}: {why}")
            missing.append(need.label)
            green = False
    for number, step in enumerate(job.steps, 1):
        label = _label(number, step)
        lacks = [one for one in _needed(step) if one in missing]
        if lacks:
            log.say(f"red: {label}: not run, without {' and '.join(lacks)}")
            continue
        log.say(f"--- {label}: {' '.join(step.files)}")
        report = kept_dir / f"step-{number}.xml"
        step_began = time.monotonic()
        status = run_command(log, step_command(step, report,
                                               kept_dir / f"step-{number}-traces"),
                             root / step.package_dir, ends)
        if status is None:
            return cut(label)
        counts, why = judge(step, status, report)
        log.say(f"{label}: {counts} in {round(time.monotonic() - step_began)} s")
        if why is not None:
            log.say(f"red: {label}: {why}")
            green = False
    return green


def run(args: argparse.Namespace) -> int:
    kept_dir = args.to.absolute()
    if kept_dir.exists() and (not kept_dir.is_dir() or any(kept_dir.iterdir())):
        raise Refused(f"--to {kept_dir}: not an empty folder")
    kept_dir.mkdir(parents=True, exist_ok=True)
    log = Log(kept_dir / LOG_NAME)
    green = False
    try:
        root = repository_root()
        request = read_request_file(args.request, root)
        head = git_out(root, "rev-parse", "HEAD").decode("ascii").strip()
        if head != request.commit:
            raise Refused(f"commit: {request.commit} isn't checked out here, {head} is")
        job = next((one for one in request.jobs if one.name == args.job), None)
        if job is None:
            raise Refused(f"--job {args.job}: the request has no such job")
        log.say(f"{request.name}, job {job.name}: {request.commit} on {sys.platform}, "
                f"{job.limit_minutes} minutes at most")
        green = run_job(root, job, kept_dir, log)
    except Refused as exc:
        log.say(f"red: refused: {exc}")
    except KeyboardInterrupt:
        log.say("cut: interrupted")
    finally:
        log.say(ENDED_GREEN if green else ENDED_RED)
        log.close()
    return 0 if green else RED


# --- the command line --------------------------------------------------------------------

def parser() -> argparse.ArgumentParser:
    found = argparse.ArgumentParser(prog="files.py", description=__doc__.split("\n")[0])
    verbs = found.add_subparsers(dest="verb", required=True)

    def verb(name: str, does: Callable[[argparse.Namespace], int],
             text: str) -> argparse.ArgumentParser:
        added = verbs.add_parser(name, help=text, description=text)
        added.set_defaults(does=does)
        return added

    added = verb("start", start, "push a request, which starts its run")
    added.add_argument("--request", type=Path, required=True, metavar="FILE",
                       help="the request, a JSON file")
    added = verb("remove", remove, "delete the branch of a run that has ended")
    added.add_argument("branch", metavar="BRANCH",
                       help=f"the branch: {BRANCH_PREFIX}<name>-<8 hex digits>")
    added = verb("result", result, "look once at a run, and fetch what it kept")
    added.add_argument("commit", metavar="COMMIT", help="the request commit start printed")
    added.add_argument("--to", type=Path, required=True, metavar="DIR",
                       help="the folder to put each job's log and files in")
    verb("rows", write_rows, "in the workflow's first job: write the jobs' matrix rows")
    added = verb("run", run, "in a job: run its steps and keep the log and JUnit files")
    added.add_argument("--job", required=True, metavar="NAME", help="the job's name")
    added.add_argument("--request", type=Path, default=Path(REQUEST_PATH), metavar="FILE",
                       help=f"the request (default: {REQUEST_PATH})")
    added.add_argument("--to", type=Path, required=True, metavar="DIR",
                       help="the folder to keep the log, JUnit files and traces in")
    return found


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        # Test output may hold any character, whatever the console's code page, and it
        # brings its own line ends.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    try:
        return args.does(args)
    except Refused as exc:
        print(f"files {args.verb}: {exc}", file=sys.stderr, flush=True)
        return RED
    except Later as exc:
        print(f"files {args.verb}: {exc}", file=sys.stderr, flush=True)
        return LATER


if __name__ == "__main__":
    sys.exit(main())
