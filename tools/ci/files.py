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
the package's folder, with pytest's worker count (`workers`), the text of its `-k`
(`only`) and, for browser tests, the `engine`.

The verbs:

- `rows` runs in the workflow's first job, at the root of the request commit's checkout.
  It refuses a request whose commit isn't that commit's one parent, and writes the jobs'
  matrix rows to the step's output file.
- `run --job NAME` runs in a job, at the root of the tested commit's checkout. It puts in
  what the job's steps need (the workspace, npm's packages, the browsers), then runs each
  step in order; a red step doesn't stop the next. It keeps the whole output (`LOG_NAME`),
  each step's JUnit file and the browser tests' traces in the folder `--to`.

A job's log ends with `ended r=0` only when every step ran to its end and passed, else
with `ended r=1`. A step is red when it failed, collected no test, skipped every test it
collected, or left no JUnit file that can be read; its reason is a line of its own that
starts `red: `. The job's `limit_minutes` counts from the first command `run` starts. Past
it the step's process tree is ended, the log says `cut: <step> after <n> minutes`, and
the steps after it don't run.

It uses only the standard library, runs from inside a checkout of the repository on
Linux, macOS and Windows, and starts every process from a list, never through a shell.
A refusal or a red run exits 1.
"""

from __future__ import annotations

import argparse
import codecs
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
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
#: A pytest step's worker count, the least and the most, and the count of a step that
#: names none.
WORKERS = (1, 16)
DEFAULT_WORKERS = 2
#: The most characters of a step's `only`.
ONLY_CHARS = 200
#: The request's place in the request commit's tree.
REQUEST_PATH = "request.json"

_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
_COMMIT = re.compile(r"[0-9a-f]{40}")

#: The exit status of a refusal or a red run.
RED = 1


class Refused(Exception):
    """What was asked can't be done; the words name the field or the reason."""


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
#: How long an ended process tree has to be gone, in seconds.
END_S = 30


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


def _end_tree(proc: subprocess.Popen[bytes]) -> None:
    """End the process this program started and what it started: on Windows the tree
    under its process id, elsewhere the process group made for it."""
    if os.name == "nt":
        taskkill = shutil.which("taskkill") or "taskkill"
        try:
            subprocess.run([taskkill, "/PID", str(proc.pid), "/T", "/F"], check=False,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=END_S)
        except (OSError, subprocess.TimeoutExpired):
            pass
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
    None when it was still going at `until` (a `time.monotonic` time) and was ended with
    everything it started."""
    log.say(f"$ {shlex.join(argv)}")
    try:
        proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                start_new_session=os.name != "nt")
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
    reader.start()
    try:
        status = proc.wait(timeout=max(0.0, until - time.monotonic()))
    except subprocess.TimeoutExpired:
        status = None
    finally:
        if proc.poll() is None:
            _end_tree(proc)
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


def step_command(step: Step, report: Path, traces_dir: Path) -> list[str]:
    """The command of `step`, which writes its JUnit file to `report`, and the traces of
    failed browser tests into `traces_dir`."""
    if step.package is None:
        return [tool("node"), "--test", "--test-reporter=spec",
                "--test-reporter-destination=stdout", "--test-reporter=junit",
                f"--test-reporter-destination={report}", *step.files]
    browser = [] if step.engine is None else [
        "-m", "browser", "--ui-browser", step.engine, "--ui-traces", str(traces_dir)]
    return uv_run("pytest", *browser, "-v", "-rfEs", "-p", "no:cacheprovider",
                  "--tb=short", "-n", str(step.workers), f"--junitxml={report}",
                  *([] if step.only is None else [f"-k{step.only}"]), *step.files)


def judge(step: Step, status: int, report: Path) -> tuple[str, str | None]:
    """What the JUnit file `report` of an ended `step` counts, as text, and why the step
    is red, or None when it is green."""
    try:
        cases = list(ElementTree.parse(report).iter("testcase"))
    except (OSError, ElementTree.ParseError, LookupError, ValueError) as exc:
        return "no counts", f"exit {status}, and no JUnit file that can be read ({exc})"
    passed = failed = skipped = 0
    for case in cases:
        skip = case.find("skipped")
        if skip is not None:
            # An expected failure ran; pytest files it with the skips.
            if skip.get("type") == "pytest.xfail":
                passed += 1
            else:
                skipped += 1
        elif case.find("failure") is not None or case.find("error") is not None:
            failed += 1
        elif (step.package is None
              and (case.get("name") or "").replace("\\", "/") in step.files):
            # Node reports a file that holds no test as one passed test of its name.
            continue
        else:
            passed += 1
    counts = f"{passed} passed, {failed} failed, {skipped} skipped"
    if failed:
        return counts, f"{failed} failed"
    if not passed and not skipped:
        return counts, f"collected no test (exit {status})"
    if status != 0:
        return counts, f"exit {status}"
    if not passed:
        return counts, f"skipped every test it collected ({skipped})"
    return counts, None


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


if __name__ == "__main__":
    sys.exit(main())
