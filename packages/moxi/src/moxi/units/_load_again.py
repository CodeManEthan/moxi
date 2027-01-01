"""A launchd daemon's plist loaded again by a process of its own: `bootout`, then
`bootstrap`.

launchd reads a plist only when it loads it, so after a put-back wrote the plist the job
it holds may still run what was there before, and `kickstart -k` starts that same job
again. While the unit's mark counts (`moxi.units._launchd`), its restart is this: `start`
starts `python -P -m moxi.units._load_again ...` detached, in a session of its own
(`moxi.proc.spawn(detached=True)`), because the caller may live inside the job, and a
`bootout` run from there ends the caller before its `bootstrap` runs. The process

1. runs `bootout gui/<uid>/<label>` (a label that is not loaded is done);
2. waits until `print gui/<uid>` no longer lists the label, at most `UNLOADED_WAIT_S`
   (`gone`, the one wait every path of the backend that boots a job out uses); a label
   still listed at the bound is a failure, and nothing is bootstrapped;
3. runs `bootstrap gui/<uid> <plist>`; right after a `bootout`, "already loaded" is a
   failure, so only a call that itself succeeded counts;
4. writes how it went to the write record under the record's own file lock (never the
   core lock, which the caller holds while it waits and may be gone): a `bootstrap` that
   succeeded takes off the mark it was given, and only that one, so a mark a later
   put-back set stays; any other end becomes the row's `load_tried`.

Every call goes through the launchd fence, so its verbs and labels are the fence's. The
program it calls in launchctl's place is an argument of the process, `--launchctl`, a JSON
argv that a test sets to its own fake; no variable of the environment turns it to another
program, and `launchctl` itself runs only through the fence's own runner, which refuses a
real supervisor call under a test.

`start` waits for that outcome at most `WAIT_S`, reading the record every `POLL_S`; on
Windows a read refused while the process replaces the record is tried again for a moment
(`moxi.files.windows_retry`, at most `moxi.files.REPLACE_RETRY` a read), not taken as the
end. When the caller is gone, the record still has it, and `moxi.units.differs` shows it
(`Difference.load_try`).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from ._fence import LAUNCHCTL, Fence, Ran
from ._fence import argv as _argv

#: How long the process waits after its `bootout` for `print` to stop listing the label.
UNLOADED_WAIT_S = 5.0
#: How often the process and its caller read again while they wait.
POLL_S = 0.1
#: How long the caller waits for the process to write how it went: its two supervisor
#: calls with their time limit, the wait between them and the read a failed `bootout`
#: makes, and the start of the process itself.
WAIT_S = 3 * 30.0 + UNLOADED_WAIT_S + 10.0


def gone(listed: Callable[[], bool | None]) -> bool | None:
    """Wait for a label launchd is ending: call `listed` (one read of the domain: whether
    the label is listed, None when the read failed) every `POLL_S` until it says False,
    at most `UNLOADED_WAIT_S`. True once it is gone, False while it is still listed at the
    bound, None when a read failed.

    `launchctl bootout` returns before launchd has ended the job, and a `bootstrap` of
    the same label until then fails (exit 5) or finds it "already loaded". Every path of
    the launchd backend that boots a job out, and every load refused while the label is
    still there in a state that is not one of a loaded job's, waits here."""
    deadline = time.monotonic() + UNLOADED_WAIT_S
    while True:
        now = listed()
        if now is None:
            return None
        if not now:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(POLL_S)


def start(backend, *, module: str, name: str, label: str, path: Path, mark: str,
          login: tuple[str | None, str | None]) -> Ran:
    """Load `label` again from `path` by the detached process (`launch`), and wait for
    how it went (`wait`). The answer is a `Ran` of the `bootstrap`: ok once the plist is
    loaded, else failed with the step that failed and what launchd said, or with how long
    it waited."""
    bootstrap = tuple(_argv("launchd", "bootstrap", backend.domain, str(path)))
    if not path.is_file():
        return Ran(ok=False, returncode=None, stdout="", stderr="", argv=bootstrap,
                   reason=f"no plist at {path}")
    try:
        pid, tried = launch(backend, module=module, name=name, label=label, path=path,
                            mark=mark, login=login)
    except OSError as exc:
        return Ran(ok=False, returncode=None, stdout="", stderr="", argv=bootstrap,
                   reason=f"the process that loads it again did not start: {exc}")
    return wait(pid, tried, module=module, name=name, label=label, mark=mark,
                bootstrap=bootstrap)


def launch(backend, *, module: str, name: str, label: str, path: Path, mark: str,
           login: tuple[str | None, str | None]) -> tuple[int, str]:
    """Start the detached process and give its pid and the id of this try. `backend` is
    the `LaunchdBackend` (its `domain` and `launchctl`), `mark` the id of the unit's mark
    the process may take off, and `login` the login it is tried in, kept with how it went.
    `OSError` when it can't start."""
    from .. import proc
    from . import _written

    tried = uuid.uuid4().hex
    boot, asid = login
    args = [sys.executable, "-P", "-m", "moxi.units._load_again",
            "--record", str(_written.path()), "--unit", f"{module}/{name}", "--label", label,
            "--domain", backend.domain, "--plist", str(path), "--mark", mark,
            "--try", tried, "--boot", boot or "", "--asid", asid or "",
            "--launchctl", json.dumps(list(backend.launchctl))]
    return proc.spawn(args, detached=True), tried


def wait(pid: int, tried: str, *, module: str, name: str, label: str, mark: str,
         bootstrap: tuple[str, ...]) -> Ran:
    """Read the write record every `POLL_S` until the process `pid` has written how the
    try `tried` went, or has taken the mark `mark` off, at most `WAIT_S`."""
    from .. import proc
    from . import _written

    def failed(reason: str) -> Ran:
        return Ran(ok=False, returncode=None, stdout="", stderr="", argv=bootstrap,
                   reason=reason)

    record = _written.path()
    deadline = time.monotonic() + WAIT_S
    ended: int | None = None
    while True:
        try:
            entry = _written._read(record).get(f"{module}/{name}")
        except _written.WriteRecordError as exc:
            return failed(f"how it went can't be read: {exc}")
        entry = entry if isinstance(entry, dict) else {}
        outcome = entry.get("load_tried")
        if isinstance(outcome, dict) and outcome.get("id") == tried:
            if outcome.get("ok") is True:
                return Ran(ok=True, returncode=0, stdout="", stderr="", argv=bootstrap)
            return failed(str(outcome.get("answer") or "it failed"))
        now = entry.get("load_again")
        if not isinstance(now, dict) or now.get("id") != mark:
            return Ran(ok=True, returncode=0, stdout="", stderr="", argv=bootstrap)
        if ended is not None:
            return failed(f"the process that loads it again ended (exit {ended}) "
                          f"without saying how it went; {label} may not be loaded")
        try:
            ended = proc.status(pid)
        except LookupError:
            ended = -1
        if ended is not None:
            continue  # one more read: it may have written just before it ended
        if time.monotonic() >= deadline:
            return failed(f"the process that loads it again (pid {pid}) has not said how "
                          f"it went after {WAIT_S:g} s; the write record will have it")
        time.sleep(POLL_S)


def main(argv: list[str] | None = None) -> int:
    """The detached process: see the module docstring. 0 once the plist is loaded."""
    from . import _written, write_fix
    from ._launchd import _NOT_LOADED, _domain

    parser = argparse.ArgumentParser(prog="moxi.units._load_again")
    for flag in ("--record", "--unit", "--label", "--domain", "--plist", "--mark",
                 "--boot", "--asid", "--launchctl"):
        parser.add_argument(flag, required=True)
    parser.add_argument("--try", dest="tried", required=True)
    args = parser.parse_args(argv)
    module, _, name = args.unit.partition("/")
    fence = Fence("launchd", _runner(json.loads(args.launchctl)))
    target = f"{args.domain}/{args.label}"

    def listed() -> bool | None:
        ran = fence.run("print", args.domain)
        return args.label in _domain(ran.stdout)[0] if ran.ok else None

    ok, answer = False, ""
    out = fence.run("bootout", target)
    if not out.ok and not (out.reason is None and out.returncode in _NOT_LOADED) and (
            listed() is not False):
        answer = f"{out.failure()}; the job is loaded as it was"
    elif gone(listed) is False:
        answer = (f"{args.label} was still loaded {UNLOADED_WAIT_S:g} s after its bootout, "
                  f"so it was not bootstrapped; once it has ended, `{write_fix(module)}` "
                  "loads it")
    else:
        ran = fence.run("bootstrap", args.domain, args.plist)
        ok = ran.ok
        answer = "loaded" if ok else f"{ran.failure()}; {args.label} is not loaded"
    tried = {"answer": answer, "asid": args.asid or None,
             "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),  # noqa: MX7 -- a stored UTC stamp
             "boot": args.boot or None, "id": args.tried, "mark": args.mark, "ok": ok}
    try:
        _written.end_load_again(Path(args.record), module, name, tried)
    except (_written.WriteRecordError, OSError):
        return 2
    return 0 if ok else 1


def _runner(program: list[str]):
    """The fence's runner: None (the fence's own, which refuses a real supervisor call
    under a test) for `launchctl` itself, else one that calls `program` in its place."""
    if not program or list(program) == [LAUNCHCTL]:
        return None

    def run(cmd, *, env, timeout):
        import os

        from .. import proc

        full = {**os.environ, **(env or {})}
        done = proc.run([*program, *cmd[1:]], timeout_s=timeout, env=full)
        return subprocess.CompletedProcess(done.args, done.returncode, done.stdout,
                                           done.stderr)
    return run


if __name__ == "__main__":
    sys.exit(main())
