"""Run and judge stateless pre-check parts for a Moxi workspace."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence, TextIO

from moxi import git, proc

from . import cap, check, durations, lint, listing, passes, scope
from .kit_names import SHARD_ENV

FORMAT = 1
RUN_DIR = check.RUN_DIR / "precheck"
RUN_ENV = "MOXI_ROUNDS_PRECHECK_RUN"  # noqa: MX2 -- command contract owned by rounds
TAIL_LINES = 40
#: The code a part's run returns when the caller interrupted it (128 + SIGINT).
INTERRUPTED = 130
#: The most seconds a bounded test part keeps back from its bound to end pytest and
#: write its own cut result before the outer bound ends the whole part.
CUT_MARGIN_S = 5.0
#: Run again: the generic fix for a pre-check that couldn't read what it was given.
FIX_AGAIN = "fix what the reason names, then run the command again"
#: Why a part's result is thrown away when the tree it ran on is no longer there.
MOVED = "the tip or worktree changed while the pre-check part ran"


class PrecheckError(Exception):
    """The pre-check cannot run or judge a part; the message says why, `fix` what to do."""

    def __init__(self, message: str, fix: str = FIX_AGAIN) -> None:
        super().__init__(message)
        self.fix = fix


@dataclass(frozen=True)
class Part:
    """One part the tip owes."""

    id: str
    kind: str
    package: str | None = None
    shard: str | None = None
    detached: bool = field(default=False, kw_only=True)
    #: `passes.LISTING` for a part of the package's listing test files alone.
    files: str | None = field(default=None, kw_only=True)


@dataclass(frozen=True)
class Plan:
    """The tip, base, pick and ordered parts it still owes; with a list of line passes,
    the list, the packages that stand on one, and the listing test files of each that
    stands on a pass at an earlier commit."""

    tip: str
    base: str
    packages: tuple[str, ...]
    owed: tuple[Part, ...]
    passed: tuple[passes.Passed, ...] = ()
    standing: Mapping[str, passes.Standing] = field(default_factory=dict)
    listing: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    #: The revision the change lands on, or None where `base` alone says as much.
    target: str | None = None

    @property
    def linted(self) -> tuple[str, ...]:
        """The packages the lint part runs: every one of the pick but those that stand."""
        return tuple(name for name in self.packages if name not in self.standing)

    def words(self) -> str:
        """The options every printed command carries: the base, the target where it is
        another commit, and the list when one was given."""
        target = f" --target {shlex.quote(self.target)}" if self.target else ""
        given = f" --passed {passes.list_text(self.passed)}" if self.passed else ""
        return f"--base {self.base}{target}{given}"


class _LoggedRun:
    """The check runner with both streams appended to one part log."""

    def __init__(self, log: Path) -> None:
        self.log = log

    def __call__(self, cmd: Sequence[str], cwd: Path, env: Mapping[str, str], /, *,
                 timeout_s: float | None = None) -> int:
        try:
            if timeout_s is None:
                with self.log.open("ab") as fh:
                    return subprocess.run(list(cmd), cwd=cwd, env=dict(env), stdout=fh,
                                          stderr=subprocess.STDOUT).returncode
            return proc.run(list(cmd), cwd=cwd, env=dict(env), timeout_s=timeout_s,
                            output=self.log, capture=False, end_leftovers=True).returncode
        except OSError as exc:
            raise check.CheckError(f"could not run {cmd[0]} ({exc})") from exc


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="moxi-dev precheck")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("show", "run"):
        one = commands.add_parser(name)
        one.add_argument("--base", default="main", metavar="REV")
        one.add_argument("--target", metavar="REV",
                         help="the branch the change lands on, for a --base that names "
                              "the commit HEAD left it at (default: --base)")
        one.add_argument("--parts", choices=("-",), metavar="-")
        one.add_argument("--json", action="store_true")
        one.add_argument("--passed", metavar="LIST",
                         help="the line passes rounds recorded, as "
                              "<commit>:<merge-base>:<clean|hand> joined by commas; "
                              f"refused when {check.PASSED_ENV} is set")
        if name == "run":
            one.add_argument("--bound-s", type=_positive, metavar="S")
            one.add_argument("part", nargs="?", default="next")
    settings = commands.add_parser("settings")
    settings.add_argument("--json", action="store_true")
    return parser


def _positive(raw: str) -> float:
    try:
        found = float(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number above 0") from exc
    if not math.isfinite(found) or found <= 0:
        raise argparse.ArgumentTypeError("must be a number above 0")
    return found


def _root() -> Path:
    try:
        return check.checkout_top(Path.cwd())
    except check.GitError as exc:
        if exc.answer.state != git.NO_REPO:
            raise
        raise PrecheckError(f"not in a git checkout ({exc})",
                            "run it from inside the workspace's git checkout") from exc


def _tip(root: Path) -> str:
    return check._git(root, "rev-parse", "HEAD").strip()


def _base(root: Path, revision: str) -> str:
    try:
        return check._git(root, "merge-base", revision, "HEAD").strip()
    except check.GitError as exc:
        if not exc.answer.answered:
            raise
        raise PrecheckError(f"no merge base of {revision} and HEAD ({exc})",
                            "pass --base REV naming a revision HEAD shares history "
                            "with") from exc


def _dirty(root: Path) -> bool:
    rows = check._git(root, "status", "--porcelain", "--untracked-files=all", "-z").split("\0")
    own = RUN_DIR.as_posix() + "/"
    return any(row and not row[3:].replace("\\", "/").startswith(own) for row in rows)


def _changed_paths(root: Path, revision: str) -> list[str]:
    """The check's changed paths, less this command's own ignored run files."""
    own = RUN_DIR.as_posix() + "/"
    return [path for path in check.changed_paths(root, revision)
            if not path.replace("\\", "/").startswith(own)]


def _handed(source: str | None, stdin: TextIO) -> list[dict[str, Any]]:
    return passes.read(stdin) if source == "-" else []


def passed_list(given: str | None, env: Mapping[str, str]) -> tuple[passes.Passed, ...]:
    """The list of line passes: rounds' in `check.PASSED_ENV` when it is set, else
    `--passed`'s; both at once are refused."""
    handed = env.get(check.PASSED_ENV)
    if handed is not None and given is not None:
        raise PrecheckError(f"rounds handed the list in {check.PASSED_ENV}; leave out "
                            f"--passed", "leave out --passed")
    try:
        return passes.parse_list(handed if handed is not None else given or "")
    except passes.ListError as exc:
        raise PrecheckError(str(exc), "hand the list as rounds writes it, or none") from exc


def _latest_duration(root: Path, package: str) -> durations.PackageRun | None:
    try:
        records_dir = durations.records_dir(root)
    except durations.DurationsError as exc:
        raise PrecheckError(str(exc), FIX_AGAIN) from exc
    if records_dir is None or not records_dir.is_dir():
        return None
    commits = check._git(root, "rev-list", "HEAD").split()
    for commit in commits:
        record = durations.read_record(records_dir / f"{commit}.json")
        if record and package in record:
            return record[package]
    return None


def _shard_count(root: Path, package: str, workers: int, bound_s: float | None,
                 files: Sequence[str] | None = None) -> int:
    """The shards a package's suite, or with `files` those test files alone, is planned
    in: the fewest, a power of two, whose expected wall time fits in half the bound."""
    if bound_s is None or (run := _latest_duration(root, package)) is None:
        return 1
    seconds = run.seconds()
    if files is not None:
        prefixes = tuple(f"{path}::" for path in files)
        seconds = sum(durations.test_seconds(entry) for test, entry in run.tests.items()
                      if test.startswith(prefixes))
    expected_s = seconds / workers + 15.0
    count = 1
    while expected_s / count > bound_s / 2:
        count *= 2
    return count


def _test_leaves(entries: Sequence[Mapping[str, Any]], package: str, initial: int,
                 files: str | None = None) -> list[tuple[int, int, bool]]:
    leaves = {(k, initial): False for k in range(1, initial + 1)}
    cuts = [entry for entry in entries if entry.get("kind") == "tests"
            and entry.get("package") == package and entry.get("cut") is True
            and entry.get("files") == files]
    cuts.sort(key=lambda entry: (passes.shard(entry.get("shard")) or (0, 0))[1])
    for entry in cuts:
        parsed = passes.shard(entry.get("shard"))
        if parsed is None or parsed not in leaves:
            continue
        k, n = parsed
        selected = entry.get("selected")
        if not isinstance(selected, int) or isinstance(selected, bool) or selected < 2:
            # One test, none, or cut before its tests were counted: halving it again
            # can't bring it under the bound, so it runs detached under the suite bound.
            leaves[(k, n)] = True
        else:
            del leaves[(k, n)]
            leaves[(k, n * 2)] = False
            leaves[(k + n, n * 2)] = False
    return [(k, n, detached) for (k, n), detached in
            sorted(leaves.items(), key=lambda row: (row[0][1], row[0][0]))]


def plan(root: Path, revision: str, handed: Sequence[Mapping[str, Any]],
         bound_s: float | None = None, given: Sequence[passes.Passed] = (),
         target: str | None = None) -> Plan:
    """Build the ordered plan for the current clean tip. The base becomes the merge base,
    so the plan keeps `target`, or `revision` when its tip is another commit, for the
    release step. With `given`, the list of line passes, a package standing at the tip
    owes nothing and one standing at an earlier commit owes its listing test files alone,
    or nothing when it has none."""
    if _dirty(root):
        raise PrecheckError("commit or stash the changes first",
                            "commit or stash the changes, then run the command again")
    tip, base = _tip(root), _base(root, revision)
    if target is None and check.target_commit(root, revision) != base:
        target = revision
    packages = check.load_workspace(root)
    chosen = check.pick(packages, _changed_paths(root, revision), with_dependents=False)
    stands, listed = passes.judge(root, tip, base, tuple(given), chosen, packages,
                                  say=lambda text: print(f"moxi-dev precheck: {text}",
                                                         file=sys.stderr, flush=True))
    entries = passes.at(handed, tip, base)
    owed: list[Part] = []
    for step in check.STATIC_STEPS:
        part = f"static:{step}"
        if not passes.passed(entries, part):
            cut = any(passes.part_id(entry) == part and entry.get("cut") is True
                      for entry in entries)
            owed.append(Part(part, "static", detached=cut))
    if not passes.passed(entries, "stamps"):
        cut = any(passes.part_id(entry) == "stamps" and entry.get("cut") is True
                  for entry in entries)
        owed.append(Part("stamps", "stamps", detached=cut))
    names = tuple(package.dir for package in chosen)
    linted = tuple(name for name in names if name not in stands)
    # Every picked package standing, no lint runs and none is owed.
    if (linted or not names) and not passes.lint_passed(entries, linted):
        cut = any(passes.part_id(entry) == "lint" and entry.get("cut") is True
                  for entry in entries)
        owed.append(Part("lint", "lint", detached=cut))
    workers = int(check.worker_args(os.environ)[1])
    for package in chosen:
        files = None
        if package.dir in stands:
            if package.dir not in listed:
                continue
            files = passes.LISTING
        if passes.tests_passed(entries, package.dir, base) or (
                files and passes.tests_passed(entries, package.dir, base, files=files)):
            continue
        package_owed = len(owed)
        initial = _shard_count(root, package.dir, workers, bound_s,
                               listed[package.dir] if files else None)
        prefix = f"tests:{package.dir}:" + (f"{files}:" if files else "")
        for k, n, detached in _test_leaves(entries, package.dir, initial, files):
            part = f"{prefix}{k}/{n}"
            if not passes.passed(entries, part):
                owed.append(Part(part, "tests", package.dir, f"{k}/{n}",
                                 detached=detached, files=files))
        if len(owed) == package_owed:
            owed.append(Part(f"{prefix}1/1", "tests", package.dir, "1/1", files=files))
    return Plan(tip=tip, base=base, packages=names, owed=tuple(owed), passed=tuple(given),
                standing=stands, listing=listed, target=target)


def settings(root: Path, env: Mapping[str, str]) -> dict[str, Any]:
    """The settings object whose exact value identifies compatible runs."""
    workers = int(check.worker_args(env)[1])
    found, why = cap.memory_setting(env, workers)
    memory: object = (f"none: {why}" if why is not None else
                      {"high_mib": found.high_mib, "max_mib": found.max_mib})
    try:
        lock = hashlib.sha256((root / "uv.lock").read_bytes()).hexdigest()
    except OSError as exc:
        raise PrecheckError(f"uv.lock could not be read ({exc})") from exc
    return {
        "dist": list(check.DIST_ARGS),
        "extras": list(check.SYNC_ARGS[3:-2]),
        "format": FORMAT,
        "lock": lock,
        "memory": memory,
        "python": check.PYTHON,
        "tiers": check.suite_tiers(()),
        "workers": workers,
    }


def _status(one: Plan) -> dict[str, Any]:
    passed = not one.owed
    why = (f"pre-check passed at {one.tip[:12]}" if passed else
           f"no pre-check pass at {one.tip[:12]}: owed "
           + ", ".join(part.id for part in one.owed))
    command = f"uv run --locked moxi-dev precheck run next {one.words()}"
    fix = ("none" if passed else f"in the worktree, run {command} (add --bound-s S under a "
           f"time limit) until uv run --locked moxi-dev precheck show {one.words()} "
           f"exits 0")
    rows = []
    for package in one.packages:
        owed = [part.id for part in one.owed if part.package == package]
        row: dict[str, Any] = {"package": package, "owed": owed}
        found = one.standing.get(package)
        if found is not None:
            row.update(state="stands", at=found.commit, how=found.how,
                       listing=len(one.listing.get(package, ())))
        else:
            row["state"] = "owed" if owed or not passed else "passed"
        rows.append(row)
    return {"base": one.base, "fix": fix,
            "owed": [{"command": command, "part": part.id} for part in one.owed],
            "packages": rows, "passed": passed, "tip": one.tip, "why": why}


def _cannot_tell(exc: Exception) -> dict[str, Any]:
    """`show`'s object when it can't judge the tip: the reason and what to do."""
    if isinstance(exc, PrecheckError):
        fix = exc.fix
    elif isinstance(exc, passes.PartsError):
        fix = "hand the parts on stdin with --parts -, one JSON object a line"
    elif isinstance(exc, check.GitError) and not exc.answer.answered:
        fix = FIX_AGAIN
    elif isinstance(exc, check.CheckError):
        fix = "run it from the root of a uv workspace's git checkout"
    else:
        fix = FIX_AGAIN
    return {"fix": fix, "passed": False, "why": str(exc)}


def show(root: Path, revision: str, handed: Sequence[Mapping[str, Any]], *,
         json_output: bool = False, given: Sequence[passes.Passed] = (),
         target: str | None = None) -> int:
    """Print whether the current tip passed and what it owes, and with a list what
    stands."""
    try:
        one = plan(root, revision, handed, given=given, target=target)
    except (check.CheckError, passes.PartsError, PrecheckError) as exc:
        if json_output:
            print(json.dumps(_cannot_tell(exc), sort_keys=True), flush=True)
        else:
            print(f"moxi-dev precheck: can't tell: {exc}", flush=True)
        return 2
    body = _status(one)
    if json_output:
        print(json.dumps(body, sort_keys=True), flush=True)
        return 0 if body["passed"] else 1
    if body["passed"]:
        print(f"moxi-dev precheck: tip {one.tip[:12]}, base {one.base[:12]}: passed",
              flush=True)
    else:
        print(f"moxi-dev precheck: tip {one.tip[:12]}, base {one.base[:12]}: "
              f"{len(one.owed)} parts owed", flush=True)
        for part in one.owed:
            print(f"  {part.id}", flush=True)
    for found in one.standing.values():
        files = len(one.listing.get(found.package, ()))
        owes = (f"; owes its {files} test "
                f"{'file that lists' if files == 1 else 'files that list'} installed "
                f"modules" if files else "")
        print(f"  {found.reason(one.tip)}{owes}", flush=True)
    if not body["passed"]:
        print(f"  next: {body['owed'][0]['command']}", flush=True)
    return 0 if body["passed"] else 1


def _file_name(part: str) -> str:
    return part.replace(":", ".").replace("/", "of")


def _log_path(root: Path, part: str) -> Path:
    return root / RUN_DIR / f"{_file_name(part)}.log"


def _result_path(root: Path, part: str) -> Path:
    return root / RUN_DIR / f"{_file_name(part)}.json"


def _durations_path(root: Path, part: str) -> Path:
    return root / RUN_DIR / f"{_file_name(part)}.durations.json"


def _active_path(root: Path) -> Path:
    """The run lock's holder: the part, its run id, and its process's pid and start."""
    return root / RUN_DIR / "active.json"


def _detached_path(root: Path) -> Path:
    """The part this worktree last started detached, for `wait`."""
    return root / RUN_DIR / "detached.json"


def _write_json(path: Path, body: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(body, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(part, path)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return body if isinstance(body, dict) else None


def _holder(pid: int) -> dict[str, Any]:
    """`pid` and its start time, so a later reader can tell it from a pid reused since."""
    found = proc.identity(pid)
    return {"pid": pid, "started": None if found is None else found.started}


def _alive(state: Mapping[str, Any]) -> bool:
    """Whether the process a holder names still runs (the core's pid-and-start test, the
    same on every system); a holder with no readable start is not running."""
    pid, started = state.get("pid"), state.get("started")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0 \
            or not isinstance(started, (int, float)) or isinstance(started, bool):
        return False
    return proc.alive(proc.ProcId(pid, float(started)))


def _reserve(root: Path, part: Part, run_id: str | None, *, detached: bool) -> None:
    active = _active_path(root)
    active.parent.mkdir(parents=True, exist_ok=True)
    previous = _read_json(active)
    if previous is not None:
        if _alive(previous):
            raise PrecheckError(f"a pre-check part already runs in this worktree: "
                                f"{previous.get('part')}; it still runs",
                                "wait for it to end, then run the command again")
        active.unlink(missing_ok=True)
    body = {"detached": detached, "part": part.id, "run": run_id, **_holder(os.getpid())}
    try:
        fd = os.open(active, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise PrecheckError("a pre-check part already runs in this worktree") from exc
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(body, sort_keys=True) + "\n")


def _sync(root: Path, env: Mapping[str, str], run: _LoggedRun
          ) -> tuple[Path, dict[str, str]]:
    prepared = check.sync_suite_env(root, env, run)
    if prepared is None:
        raise PrecheckError("the check environment could not be synced")
    return prepared


def _execute(context: Mapping[str, Any], deadline: float | None = None) -> dict[str, Any]:
    """Run one part and return its entry. With `deadline` (wall-clock seconds), a test
    part's pytest is ended early enough to write its own cut entry, test count included,
    before the outer bound ends the part."""
    root = Path(context["root"])
    part = Part(**context["part"])
    base = str(context["base"])
    bound_s = context.get("bound_s")
    log = _log_path(root, part.id)
    log.parent.mkdir(parents=True, exist_ok=True)
    run = _LoggedRun(log)
    packages = check.load_workspace(root)
    chosen = [package for package in packages if package.dir in context["packages"]]
    result = check.Result(packages=[package.dir for package in chosen])
    steps = check._Steps(root, packages, check.worker_args(os.environ), os.environ, run,
                         lint.plan, result, changed=_changed_paths(root, base), base=base,
                         target=context.get("target"),
                         suite_bound_s=bound_s or check.suite_bound(os.environ))
    entry: dict[str, Any] = {"base": base, "cut": False, "kind": part.kind, "ok": False}
    started = time.monotonic()
    with log.open("a", encoding="utf-8") as log_fh, \
            contextlib.redirect_stdout(log_fh), contextlib.redirect_stderr(log_fh):
        try:
            if part.kind == "static":
                entry.update(step=part.id.split(":", 1)[1],
                             ok=steps.static_step(part.id.split(":", 1)[1]))
            elif part.kind == "stamps":
                ok = check._stamps(root, chosen, result)
                # The changed paths, as the check hands them: a web input runs every
                # workspace's Node tests exactly when the check over the tip would.
                ok = check._web(root, check._base_env(os.environ), run, result,
                                changed=steps.changed) and ok
                entry.update(ok=ok)
            elif part.kind == "lint":
                venv, suite_env = _sync(root, os.environ, run)
                result.lint = []
                rows = []
                linted = context.get("lint", context["packages"])
                for package in [one for one in chosen if one.dir in linted]:
                    commands = len(steps.plan(package.path, root / check.LINT_DIR / package.dir,
                                              [one.path for one in packages]))
                    ok = steps.lint(package, venv, suite_env)
                    rows.append({"commands": commands, "ok": ok, "package": package.dir})
                entry.update(ok=all(row["ok"] for row in rows), packages=rows)
            else:
                package = next(one for one in chosen if one.dir == part.package)
                venv, suite_env = _sync(root, os.environ, run)
                # The part's changed-paths list stays with its other files, apart from a
                # check's in the same worktree.
                work = root / RUN_DIR
                work.mkdir(parents=True, exist_ok=True)
                selected_env = steps.selection_env(work)
                plans, left_out = check.browser_plans([package], venv, suite_env,
                                                       check.chromium_probe, "precheck")
                steps.result.no_browser.extend(left_out)
                args, extra = plans.get(package.dir, ((), {}))
                duration_file = _durations_path(root, part.id)
                duration_file.unlink(missing_ok=True)
                if deadline is not None:
                    margin = min(CUT_MARGIN_S, float(bound_s or 0) / 4)
                    steps.suite_bound_s = max(0.1, deadline - time.time() - margin)
                stacks_dir = root / RUN_DIR / f"{_file_name(part.id)}.stacks"
                shutil.rmtree(stacks_dir, ignore_errors=True)
                command = check.suite_command(
                    package, venv, steps.suite_workers(package), suite_env,
                    browser_args=args,
                    browser_env=extra,
                    durations_file=duration_file,
                    selection_env={**selected_env, SHARD_ENV: part.shard},
                    stacks_env=steps.stacks_env(stacks_dir),
                )
                argv = command.argv
                if part.files == passes.LISTING:
                    # The package stands on a pass at an earlier commit: only its test
                    # files that list installed modules run, as its suite would run them.
                    argv = (*argv, *listing.read(package.path).files)
                    entry["files"] = part.files
                try:
                    code = run(argv, command.cwd, command.env,
                               timeout_s=steps.suite_bound_s)
                except subprocess.TimeoutExpired:
                    code = None
                    entry["cut"] = True
                    written = ([path for path in sorted(stacks_dir.iterdir())
                                if path.stat().st_size] if stacks_dir.is_dir() else [])
                    print(f"moxi-dev precheck: {part.id}: its tests ran past their "
                          f"{steps.suite_bound_s:g} s bound, so the part ended the run; "
                          f"{check.stacks_said(len(written), stacks_dir)}")
                    if part.detached:
                        entry["error"] = (f"ran past the {steps.suite_bound_s:g} s suite "
                                          f"bound with no call bound")
                        print(f"moxi-dev precheck: {part.id} {entry['error']}")
                data = _read_json(duration_file) or {}
                tests = data.get("tests") if isinstance(data.get("tests"), dict) else {}
                selected = data.get("selected")
                counted = isinstance(selected, int) and not isinstance(selected, bool)
                browser = (f"left out: Chromium could not start" if package.dir in left_out
                           else "ran" if package.browser else "none")
                n = (passes.shard(part.shard) or (1, 1))[1]
                # A shard a split left empty, or a suite whose every test is held for
                # `moxi-dev timed`, ran nothing and owes nothing (as in the check).
                empty = (code == check.NO_TESTS and counted and selected == 0
                         and (n > 1 or bool(data.get("held")) or part.files is not None))
                entry.update(browser=browser, package=package.dir, selected=selected,
                             shard=part.shard,
                             tiers=durations.tiers_of(tests, full=False),
                             ok=((code == 0 and counted and selected > 0) or empty)
                             and not browser.startswith("left out"))
        except (check.CheckError, lint.LintError, PrecheckError, StopIteration) as exc:
            print(f"moxi-dev precheck: {exc}")
            entry["error"] = str(exc)
    entry["duration_s"] = round(time.monotonic() - started, 3)
    entry["exit_code"] = 0 if entry.get("ok") else 1
    entry["log"] = str(log)
    entry["log_sha256"] = hashlib.sha256(log.read_bytes()).hexdigest()
    return entry


def _inner(context_path: Path, deadline: float | None = None) -> int:
    context = _read_json(context_path)
    if context is None:
        return 2
    entry = _execute(context, deadline)
    _write_json(Path(context["result"]),
                {"entry": entry, "part": context["part"]["id"], "run": context["run"],
                 "tip": context.get("tip")})
    return 0 if entry.get("ok") else 1


def _log_fields(log: Path) -> dict[str, str]:
    try:
        digest = hashlib.sha256(log.read_bytes()).hexdigest()
    except OSError:
        return {}
    return {"log": str(log), "log_sha256": digest}


def _bounded(context_path: Path) -> int:
    """Run the inner part under the call's wall bound, writing a cut result at it."""
    context = _read_json(context_path)
    if context is None:
        return 2
    bound_s = context.get("bound_s")
    if bound_s is None:
        return _inner(context_path)
    deadline = time.time() + float(bound_s)
    try:
        done = proc.run([sys.executable, "-P", "-m", "moxi_dev", "precheck", "_inner",
                         str(context_path), repr(deadline)], timeout_s=float(bound_s),
                        env=os.environ, cwd=context["root"], capture=True,
                        end_leftovers=True)
        return done.returncode
    except subprocess.TimeoutExpired:
        part = context["part"]
        log = _log_path(Path(context["root"]), part["id"])
        with contextlib.suppress(OSError), log.open("a", encoding="utf-8") as fh:
            print(f"moxi-dev precheck: {part['id']} ran past its {float(bound_s):g} s "
                  f"bound before it could end itself; the part was ended", file=fh)
        entry = {"base": context["base"], "cut": True, "duration_s": float(bound_s),
                 "exit_code": 1, "kind": part["kind"], "ok": False, **_log_fields(log)}
        if part["kind"] == "static":
            entry["step"] = part["id"].split(":", 1)[1]
        if part.get("package") is not None:
            entry["package"] = part["package"]
        if part.get("shard") is not None:
            entry["shard"] = part["shard"]
        if part.get("files") is not None:
            entry["files"] = part["files"]
        _write_json(Path(context["result"]),
                    {"entry": entry, "part": part["id"], "run": context["run"],
                     "tip": context.get("tip")})
        return 1


def _run_capped(context_path: Path, root: Path, part: Part
                ) -> tuple[cap.Capped, dict[str, Any]]:
    log = _log_path(root, part.id)

    def say(line: str) -> None:
        with log.open("a", encoding="utf-8") as fh:
            print(line, file=fh)

    outcome = cap.run([sys.executable, "-P", "-m", "moxi_dev", "precheck", "_bounded",
                       str(context_path)], os.environ, kind="precheck",
                      description=f"moxi-dev precheck {part.id} in {root}", say=say)
    context = _read_json(context_path) or {}
    body = _read_json(_result_path(root, part.id)) or {
        "entry": {"base": context.get("base"), "cut": False,
                  "error": f"the part ended with code {outcome.code} and wrote no result",
                  "kind": part.kind, "ok": False, **_log_fields(log)},
        "part": part.id, "run": context.get("run"), "tip": context.get("tip")}
    entry = body["entry"]
    entry["figures"] = (None if outcome.figures is None else
                        {"high_mib": outcome.figures.high_mib,
                         "max_mib": outcome.figures.max_mib})
    entry["memory"] = outcome.memory
    if outcome.code != 0:
        entry["ok"] = False
        entry["exit_code"] = 1
    _write_json(_result_path(root, part.id), body)
    return outcome, body


def _detached(context_path: Path) -> int:
    context = _read_json(context_path)
    if context is None:
        return 2
    root = Path(context["root"])
    part = Part(**context["part"])
    active = _active_path(root)
    state = _read_json(active) or {}
    state.update(_holder(os.getpid()))
    _write_json(active, state)
    with durations.locked(root / RUN_DIR):
        outcome, body = _run_capped(context_path, root, part)
    try:
        moved = MOVED if _tip(root) != context.get("tip") or _dirty(root) else None
    except check.CheckError as exc:
        moved = f"whether the tip or worktree changed isn't known ({exc})"
    if moved:
        body["moved"] = moved
        _write_json(_result_path(root, part.id), body)
    return outcome.code


def _start_detached(context_path: Path, root: Path, part: Part) -> None:
    command = [sys.executable, "-P", "-m", "moxi_dev", "precheck", "_detached",
               str(context_path)]
    options: dict[str, Any] = {"cwd": root, "env": dict(os.environ),
                               "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                               "stderr": subprocess.DEVNULL, "close_fds": True}
    if os.name == "nt":
        options["creationflags"] = (subprocess.CREATE_NEW_PROCESS_GROUP
                                    | getattr(subprocess, "DETACHED_PROCESS", 0))
    else:
        options["start_new_session"] = True
    child = subprocess.Popen(command, **options)
    state = _read_json(_active_path(root)) or {}
    state.update(_holder(child.pid))
    _write_json(_active_path(root), state)


def _print_result(one: Plan, body: Mapping[str, Any], *, json_output: bool,
                  detached: bool = False) -> int:
    entry = body.get("entry")
    part = body.get("part")
    ok = isinstance(entry, Mapping) and entry.get("ok") is True
    if detached:
        word = "running detached"
    else:
        word = "pass" if ok else "fail"
        if isinstance(entry, Mapping) and entry.get("cut"):
            word = "cut"
    print(f"moxi-dev precheck: {part} {word} | owed {len(one.owed)}", flush=True)
    if not detached and not ok and isinstance(entry, Mapping):
        log = Path(str(entry.get("log", "")))
        if log.is_file():
            for line in log.read_text(encoding="utf-8", errors="replace").splitlines()[-TAIL_LINES:]:
                print(line, flush=True)
            print(f"moxi-dev precheck: full output: {log}", flush=True)
    if json_output:
        print(json.dumps({"detached": detached, "entry": entry, "owed": len(one.owed),
                          "part": part, "run": body.get("run")}, sort_keys=True), flush=True)
    return 3 if detached else 0 if ok else 1


def _wait(root: Path, revision: str, handed: Sequence[Mapping[str, Any]], *,
          bound_s: float | None, json_output: bool,
          given: Sequence[passes.Passed] = (), target: str | None = None) -> int:
    """Print the result of the part this worktree started detached once it has ended:
    the result in the worktree, whichever run wrote it last."""
    started = _read_json(_detached_path(root))
    if started is None:
        raise PrecheckError("no detached pre-check part is waiting in this worktree",
                            "start one with uv run --locked moxi-dev precheck run next")
    part_id = str(started.get("part"))
    active = _read_json(_active_path(root))
    if active is not None and _alive(active):
        if active.get("detached") and active.get("part") == part_id:
            one = plan(root, revision, handed, bound_s, given, target)
            return _print_result(one, {"entry": None, "part": part_id,
                                       "run": started.get("run")},
                                 json_output=json_output, detached=True)
        raise PrecheckError(f"a pre-check part already runs in this worktree: "
                            f"{active.get('part')}; it still runs",
                            "wait for it to end, then run the command again")
    _active_path(root).unlink(missing_ok=True)
    body = _read_json(_result_path(root, part_id))
    if body is None:
        _detached_path(root).unlink(missing_ok=True)
        raise PrecheckError(f"the detached pre-check part {part_id} wrote no result",
                            "run the part again")
    moved = body.get("moved")
    if moved or body.get("tip") != _tip(root):
        _result_path(root, part_id).unlink(missing_ok=True)
        _detached_path(root).unlink(missing_ok=True)
        raise PrecheckError(moved if isinstance(moved, str) else MOVED,
                            "run the part again at the tip")
    one = plan(root, revision, handed, bound_s, given, target)
    _detached_path(root).unlink(missing_ok=True)
    return _print_result(one, body, json_output=json_output)


def run(root: Path, revision: str, handed: Sequence[Mapping[str, Any]], requested: str, *,
        bound_s: float | None, json_output: bool,
        given: Sequence[passes.Passed] = (), target: str | None = None) -> int:
    """Run one requested part, or wait for the detached part; `given` is the list of
    line passes the plan reads, `target` the revision the change lands on."""
    if requested == "wait":
        return _wait(root, revision, handed, bound_s=bound_s, json_output=json_output,
                     given=given, target=target)
    one = plan(root, revision, handed, bound_s, given, target)
    if not one.owed:
        body = {"entry": None, "part": None, "run": os.environ.get(RUN_ENV)}
        print(f"moxi-dev precheck: nothing owed at {one.tip[:12]}", flush=True)
        if json_output:
            print(json.dumps({**body, "detached": False, "owed": 0}, sort_keys=True),
                  flush=True)
        return 0
    part = one.owed[0] if requested == "next" else next(
        (candidate for candidate in one.owed if candidate.id == requested), None)
    if part is None:
        raise PrecheckError(f"the tip does not owe pre-check part {requested!r}")
    run_id = os.environ.get(RUN_ENV)
    _reserve(root, part, run_id, detached=part.detached)
    # A part ended before it wrote anything must not be read as an earlier run's.
    _result_path(root, part.id).unlink(missing_ok=True)
    _log_path(root, part.id).write_bytes(b"")
    context_path = root / RUN_DIR / "context.json"
    context = {"base": one.base, "bound_s": None if part.detached else bound_s,
               "lint": list(one.linted), "packages": list(one.packages),
               "part": asdict(part),
               "result": str(_result_path(root, part.id)), "root": str(root), "run": run_id,
               "target": one.target, "tip": one.tip}
    _write_json(context_path, context)
    if part.detached:
        state = _read_json(_active_path(root)) or {}
        state["detached"] = True
        _write_json(_active_path(root), state)
        _write_json(_detached_path(root), {"part": part.id, "run": run_id, "tip": one.tip})
        _start_detached(context_path, root, part)
        return _print_result(one, {"entry": None, "part": part.id, "run": run_id},
                             json_output=json_output, detached=True)
    try:
        with durations.locked(root / RUN_DIR):
            outcome, body = _run_capped(context_path, root, part)
    finally:
        _active_path(root).unlink(missing_ok=True)
    if outcome.signum is not None or outcome.code == INTERRUPTED:
        # The caller ended the run: its result stands for nothing.
        _result_path(root, part.id).unlink(missing_ok=True)
        print(f"moxi-dev precheck: {part.id} was interrupted; it has no result",
              file=sys.stderr, flush=True)
        return outcome.code
    if outcome.code == 2:
        print(f"moxi-dev precheck: {part.id} could not run: "
              f"{body['entry'].get('error') or outcome.memory}", file=sys.stderr, flush=True)
        return 2
    if _tip(root) != one.tip or _dirty(root):
        _result_path(root, part.id).unlink(missing_ok=True)
        raise PrecheckError(MOVED,
                            "run the part again at the tip")
    after = plan(root, revision, [*handed, {"base": one.base, "commit": one.tip,
                                          "entry": body["entry"], "part": part.id}],
                 bound_s, given, target)
    return _print_result(after, body, json_output=json_output)


def main(argv: list[str]) -> int:
    if argv[:1] == ["_inner"]:
        return _inner(Path(argv[1]), float(argv[2]) if len(argv) > 2 else None)
    if argv[:1] == ["_bounded"]:
        return _bounded(Path(argv[1]))
    if argv[:1] == ["_detached"]:
        return _detached(Path(argv[1]))
    args = _parser().parse_args(argv)
    try:
        root = _root()
        if args.command == "settings":
            body = settings(root, os.environ)
            print(json.dumps(body, sort_keys=True) if args.json else
                  "moxi-dev precheck settings: " + json.dumps(body, sort_keys=True),
                  flush=True)
            return 0
        given = passed_list(args.passed, os.environ)
        handed = _handed(args.parts, sys.stdin)
        if args.target and check.target_commit(root, args.target) is None:
            print(f"moxi-dev precheck: --target {args.target} names no commit here; the "
                  f"release step compares CHANGELOG lines with --base {args.base} instead",
                  file=sys.stderr, flush=True)
        if args.command == "show":
            return show(root, args.base, handed, json_output=args.json, given=given,
                        target=args.target)
        return run(root, args.base, handed, args.part, bound_s=args.bound_s,
                   json_output=args.json, given=given, target=args.target)
    except (check.CheckError, passes.PartsError, PrecheckError, scope.ScopeError) as exc:
        if args.command == "show" and args.json:
            print(json.dumps(_cannot_tell(exc), sort_keys=True), flush=True)
        print(f"moxi-dev precheck: {exc}", file=sys.stderr, flush=True)
        return 2


__all__ = [
    "FORMAT",
    "Part",
    "Plan",
    "PrecheckError",
    "main",
    "passed_list",
    "plan",
    "run",
    "settings",
    "show",
]
