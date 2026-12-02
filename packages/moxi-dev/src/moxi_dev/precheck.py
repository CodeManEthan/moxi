"""Run and judge stateless pre-check parts for a Moxi workspace."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence, TextIO

from moxi import proc

from . import cap, check, durations, lint, passes, scope
from .testing import SHARD_ENV, TIERS_ENV

FORMAT = 1
RUN_DIR = check.RUN_DIR / "precheck"
RUN_ENV = "MOXI_ROUNDS_PRECHECK_RUN"  # noqa: MX2 -- command contract owned by rounds
TAIL_LINES = 40


class PrecheckError(Exception):
    """The pre-check cannot run or judge a part; the message says why."""


@dataclass(frozen=True)
class Part:
    """One part the tip owes."""

    id: str
    kind: str
    package: str | None = None
    shard: str | None = None
    detached: bool = field(default=False, kw_only=True)


@dataclass(frozen=True)
class Plan:
    """The tip, base, pick and ordered parts it still owes."""

    tip: str
    base: str
    packages: tuple[str, ...]
    owed: tuple[Part, ...]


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
        one.add_argument("--parts", choices=("-",), metavar="-")
        one.add_argument("--json", action="store_true")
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
        return Path(check._git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
    except check.CheckError as exc:
        raise PrecheckError(f"not in a git checkout ({exc})") from exc


def _tip(root: Path) -> str:
    return check._git(root, "rev-parse", "HEAD").strip()


def _base(root: Path, revision: str) -> str:
    try:
        return check._git(root, "merge-base", revision, "HEAD").strip()
    except check.CheckError as exc:
        raise PrecheckError(f"no merge base of {revision} and HEAD; pass --base REV ({exc})") \
            from exc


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


def _latest_duration(root: Path, package: str) -> durations.PackageRun | None:
    records_dir = durations.records_dir(root)
    if records_dir is None or not records_dir.is_dir():
        return None
    commits = check._git(root, "rev-list", "HEAD").split()
    for commit in commits:
        record = durations.read_record(records_dir / f"{commit}.json")
        if record and package in record:
            return record[package]
    return None


def _shard_count(root: Path, package: str, workers: int, bound_s: float | None) -> int:
    if bound_s is None or (run := _latest_duration(root, package)) is None:
        return 1
    expected_s = run.seconds() / workers + 15.0
    count = 1
    while expected_s / count > bound_s / 2:
        count *= 2
    return count


def _test_leaves(entries: Sequence[Mapping[str, Any]], package: str, initial: int
                 ) -> list[tuple[int, int, bool]]:
    leaves = {(k, initial): False for k in range(1, initial + 1)}
    cuts = [entry for entry in entries if entry.get("kind") == "tests"
            and entry.get("package") == package and entry.get("cut") is True]
    cuts.sort(key=lambda entry: (passes.shard(entry.get("shard")) or (0, 0))[1])
    for entry in cuts:
        parsed = passes.shard(entry.get("shard"))
        if parsed is None or parsed not in leaves:
            continue
        k, n = parsed
        if entry.get("selected") == 1:
            leaves[(k, n)] = True
        else:
            del leaves[(k, n)]
            leaves[(k, n * 2)] = False
            leaves[(k + n, n * 2)] = False
    return [(k, n, detached) for (k, n), detached in
            sorted(leaves.items(), key=lambda row: (row[0][1], row[0][0]))]


def plan(root: Path, revision: str, handed: Sequence[Mapping[str, Any]],
         bound_s: float | None = None) -> Plan:
    """Build the ordered plan for the current clean tip."""
    if _dirty(root):
        raise PrecheckError("commit or stash the changes first")
    tip, base = _tip(root), _base(root, revision)
    packages = check.load_workspace(root)
    chosen = check.pick(packages, _changed_paths(root, revision), with_dependents=False)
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
    if not passes.lint_passed(entries, names):
        cut = any(passes.part_id(entry) == "lint" and entry.get("cut") is True
                  for entry in entries)
        owed.append(Part("lint", "lint", detached=cut))
    workers = int(check.worker_args(os.environ)[1])
    for package in chosen:
        if passes.tests_passed(entries, package.dir, base):
            continue
        initial = _shard_count(root, package.dir, workers, bound_s)
        for k, n, detached in _test_leaves(entries, package.dir, initial):
            part = f"tests:{package.dir}:{k}/{n}"
            if not passes.passed(entries, part):
                owed.append(Part(part, "tests", package.dir, f"{k}/{n}",
                                 detached=detached))
    return Plan(tip=tip, base=base, packages=names, owed=tuple(owed))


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
        "python": {"implementation": sys.implementation.name,
                   "request": check.PYTHON,
                   "version": platform.python_version()},
        "tiers": env.get(TIERS_ENV, ""),
        "workers": workers,
    }


def _status(one: Plan) -> dict[str, Any]:
    passed = not one.owed
    why = (f"pre-check passed at {one.tip[:12]}" if passed else
           f"no pre-check pass at {one.tip[:12]}: owed "
           + ", ".join(part.id for part in one.owed))
    command = f"uv run --locked moxi-dev precheck run next --base {one.base} --parts -"
    fix = ("none" if passed else f"run {command} until moxi-dev precheck show --base "
           f"{one.base} --parts - exits 0")
    return {"base": one.base, "fix": fix,
            "owed": [{"command": command, "part": part.id} for part in one.owed],
            "packages": [{"package": package, "state": "passed" if passed else "owed",
                          "owed": [part.id for part in one.owed if part.package == package]}
                         for package in one.packages],
            "passed": passed, "tip": one.tip, "why": why}


def show(root: Path, revision: str, handed: Sequence[Mapping[str, Any]], *,
         json_output: bool = False) -> int:
    """Print whether the current tip passed and what it owes."""
    try:
        one = plan(root, revision, handed)
    except (check.CheckError, passes.PartsError, PrecheckError) as exc:
        body = {"passed": False, "why": str(exc),
                "fix": "commit or stash changes, then run the command again"}
        if json_output:
            print(json.dumps(body, sort_keys=True), flush=True)
        else:
            print(f"moxi-dev precheck: can't tell: {exc}", flush=True)
        return 2
    body = _status(one)
    if json_output:
        print(json.dumps(body, sort_keys=True), flush=True)
    elif body["passed"]:
        print(f"moxi-dev precheck: tip {one.tip[:12]}, base {one.base[:12]}: passed",
              flush=True)
    else:
        print(f"moxi-dev precheck: tip {one.tip[:12]}, base {one.base[:12]}: "
              f"{len(one.owed)} parts owed", flush=True)
        for part in one.owed:
            print(f"  {part.id}", flush=True)
        print(f"  next: {body['owed'][0]['command']}", flush=True)
    return 0 if body["passed"] else 1


def _file_name(part: str) -> str:
    return part.replace(":", ".").replace("/", "of")


def _log_path(root: Path, part: str) -> Path:
    return root / RUN_DIR / f"{_file_name(part)}.log"


def _result_path(root: Path, part: str) -> Path:
    return root / RUN_DIR / f"{_file_name(part)}.json"


def _active_path(root: Path) -> Path:
    return root / RUN_DIR / "active.json"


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


def _alive(pid: object) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _reserve(root: Path, part: Part, run_id: str | None, *, detached: bool) -> None:
    active = _active_path(root)
    active.parent.mkdir(parents=True, exist_ok=True)
    previous = _read_json(active)
    if previous is not None:
        if _alive(previous.get("pid")):
            raise PrecheckError(f"a pre-check part already runs in this worktree: "
                                f"{previous.get('part')}; it still runs")
        active.unlink(missing_ok=True)
    body = {"detached": detached, "part": part.id, "pid": os.getpid(), "run": run_id}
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


def _execute(context: Mapping[str, Any]) -> dict[str, Any]:
    root = Path(context["root"])
    part = Part(**context["part"])
    base = str(context["base"])
    bound_s = context.get("bound_s")
    log = _log_path(root, part.id)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_bytes(b"")
    run = _LoggedRun(log)
    packages = check.load_workspace(root)
    chosen = [package for package in packages if package.dir in context["packages"]]
    result = check.Result(packages=[package.dir for package in chosen])
    steps = check._Steps(root, packages, check.worker_args(os.environ), os.environ, run,
                         lint.plan, result, changed=_changed_paths(root, base), base=base,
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
                ok = check._web(root, check._base_env(os.environ), run, result) and ok
                entry.update(ok=ok)
            elif part.kind == "lint":
                venv, suite_env = _sync(root, os.environ, run)
                result.lint = []
                rows = []
                for package in chosen:
                    commands = len(steps.plan(package.path, root / check.LINT_DIR / package.dir,
                                              [one.path for one in packages]))
                    ok = steps.lint(package, venv, suite_env)
                    rows.append({"commands": commands, "ok": ok, "package": package.dir})
                entry.update(ok=all(row["ok"] for row in rows), packages=rows)
            else:
                package = next(one for one in chosen if one.dir == part.package)
                venv, suite_env = _sync(root, os.environ, run)
                work = root / check.RUN_DIR
                work.mkdir(parents=True, exist_ok=True)
                selected_env = steps.selection_env(work)
                plans, left_out = check.browser_plans([package], venv, suite_env,
                                                       check.chromium_probe, "precheck")
                args, extra = plans.get(package.dir, ((), {}))
                duration_file = root / RUN_DIR / f"{_file_name(part.id)}.durations.json"
                duration_file.unlink(missing_ok=True)
                stacks_dir = root / RUN_DIR / f"{_file_name(part.id)}.stacks"
                shutil.rmtree(stacks_dir, ignore_errors=True)
                command = check.suite_command(
                    package, venv, steps.workers, suite_env,
                    browser_args=args,
                    browser_env=extra,
                    durations_file=duration_file,
                    selection_env={**selected_env, SHARD_ENV: part.shard},
                    stacks_env=steps.stacks_env(stacks_dir),
                )
                try:
                    code = run(command.argv, command.cwd, command.env,
                               timeout_s=steps.suite_bound_s)
                except subprocess.TimeoutExpired:
                    code = 1
                    entry["cut"] = True
                data = _read_json(duration_file) or {}
                tests = data.get("tests") if isinstance(data.get("tests"), dict) else {}
                selected = data.get("selected")
                browser = (f"left out: Chromium could not start" if package.dir in left_out
                           else "ran" if package.browser else "none")
                entry.update(browser=browser, package=package.dir, selected=selected,
                             shard=part.shard,
                             tiers=durations.tiers_of(tests, full=False),
                             ok=(code == 0 and isinstance(selected, int) and selected > 0
                                 and not browser.startswith("left out")))
        except (check.CheckError, lint.LintError, PrecheckError, StopIteration) as exc:
            print(f"moxi-dev precheck: {exc}")
            entry["error"] = str(exc)
    entry["duration_s"] = round(time.monotonic() - started, 3)
    entry["exit_code"] = 0 if entry.get("ok") else 1
    entry["log"] = str(log)
    entry["log_sha256"] = hashlib.sha256(log.read_bytes()).hexdigest()
    return entry


def _inner(context_path: Path) -> int:
    context = _read_json(context_path)
    if context is None:
        return 2
    entry = _execute(context)
    _write_json(Path(context["result"]),
                {"entry": entry, "part": context["part"]["id"], "run": context["run"]})
    return 0 if entry.get("ok") else 1


def _bounded(context_path: Path) -> int:
    """Run the inner part under the call's wall bound, writing a cut result at it."""
    context = _read_json(context_path)
    if context is None:
        return 2
    bound_s = context.get("bound_s")
    if bound_s is None:
        return _inner(context_path)
    try:
        done = proc.run([sys.executable, "-m", "moxi_dev", "precheck", "_inner",
                         str(context_path)], timeout_s=float(bound_s), env=os.environ,
                        cwd=context["root"], capture=True, end_leftovers=True)
        return done.returncode
    except subprocess.TimeoutExpired:
        part = context["part"]
        entry = {"base": context["base"], "cut": True, "duration_s": float(bound_s),
                 "exit_code": 1, "kind": part["kind"], "ok": False}
        if part.get("package") is not None:
            entry["package"] = part["package"]
        if part.get("shard") is not None:
            entry["shard"] = part["shard"]
        _write_json(Path(context["result"]),
                    {"entry": entry, "part": part["id"], "run": context["run"]})
        return 1


def _run_capped(context_path: Path, root: Path, part: Part) -> tuple[int, dict[str, Any]]:
    log = _log_path(root, part.id)

    def say(line: str) -> None:
        with log.open("a", encoding="utf-8") as fh:
            print(line, file=fh)

    outcome = cap.run([sys.executable, "-m", "moxi_dev", "precheck", "_bounded",
                       str(context_path)], os.environ, kind="precheck",
                      description=f"moxi-dev precheck {part.id} in {root}", say=say)
    body = _read_json(_result_path(root, part.id)) or {
        "entry": {"base": _read_json(context_path).get("base"), "cut": False,
                  "error": "the part wrote no result", "kind": part.kind, "ok": False},
        "part": part.id, "run": _read_json(context_path).get("run")}
    entry = body["entry"]
    entry["figures"] = (None if outcome.figures is None else
                        {"high_mib": outcome.figures.high_mib,
                         "max_mib": outcome.figures.max_mib})
    entry["memory"] = outcome.memory
    if outcome.code != 0:
        entry["ok"] = False
    _write_json(_result_path(root, part.id), body)
    return outcome.code, body


def _detached(context_path: Path) -> int:
    context = _read_json(context_path)
    if context is None:
        return 2
    root = Path(context["root"])
    part = Part(**context["part"])
    active = _active_path(root)
    state = _read_json(active) or {}
    state["pid"] = os.getpid()
    _write_json(active, state)
    with durations.locked(root / RUN_DIR):
        code, _ = _run_capped(context_path, root, part)
    return code


def _start_detached(context_path: Path, root: Path, part: Part) -> None:
    command = [sys.executable, "-m", "moxi_dev", "precheck", "_detached",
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
    state["pid"] = child.pid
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
          bound_s: float | None, json_output: bool) -> int:
    state = _read_json(_active_path(root))
    if state is None or not state.get("detached"):
        raise PrecheckError("no detached pre-check part is waiting in this worktree")
    part_id = state.get("part")
    if _alive(state.get("pid")):
        one = plan(root, revision, handed, bound_s)
        return _print_result(one, {"entry": None, "part": part_id, "run": state.get("run")},
                             json_output=json_output, detached=True)
    body = _read_json(_result_path(root, str(part_id)))
    if body is None:
        raise PrecheckError(f"the detached pre-check part {part_id} wrote no result")
    _active_path(root).unlink(missing_ok=True)
    one = plan(root, revision, handed, bound_s)
    return _print_result(one, body, json_output=json_output)


def run(root: Path, revision: str, handed: Sequence[Mapping[str, Any]], requested: str, *,
        bound_s: float | None, json_output: bool) -> int:
    """Run one requested part, or wait for the detached part."""
    if requested == "wait":
        return _wait(root, revision, handed, bound_s=bound_s, json_output=json_output)
    one = plan(root, revision, handed, bound_s)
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
    context_path = root / RUN_DIR / "context.json"
    context = {"base": one.base, "bound_s": None if part.detached else bound_s,
               "packages": list(one.packages), "part": asdict(part),
               "result": str(_result_path(root, part.id)), "root": str(root), "run": run_id,
               "tip": one.tip}
    _write_json(context_path, context)
    if part.detached:
        state = _read_json(_active_path(root)) or {}
        state["detached"] = True
        _write_json(_active_path(root), state)
        _start_detached(context_path, root, part)
        return _print_result(one, {"entry": None, "part": part.id, "run": run_id},
                             json_output=json_output, detached=True)
    try:
        with durations.locked(root / RUN_DIR):
            code, body = _run_capped(context_path, root, part)
    finally:
        _active_path(root).unlink(missing_ok=True)
    if _tip(root) != one.tip or _dirty(root):
        _result_path(root, part.id).unlink(missing_ok=True)
        raise PrecheckError("the tip or worktree changed while the pre-check part ran")
    after = plan(root, revision, [*handed, {"base": one.base, "commit": one.tip,
                                          "entry": body["entry"], "part": part.id}], bound_s)
    return _print_result(after, body, json_output=json_output) if code in (0, 1) else code


def main(argv: list[str]) -> int:
    if argv[:1] == ["_inner"]:
        return _inner(Path(argv[1]))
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
        handed = _handed(args.parts, sys.stdin)
        if args.command == "show":
            return show(root, args.base, handed, json_output=args.json)
        return run(root, args.base, handed, args.part, bound_s=args.bound_s,
                   json_output=args.json)
    except (check.CheckError, passes.PartsError, PrecheckError, scope.ScopeError) as exc:
        print(f"moxi-dev precheck: {exc}", file=sys.stderr, flush=True)
        return 2


__all__ = ["FORMAT", "Part", "Plan", "PrecheckError", "main", "plan", "run", "settings",
           "show"]
