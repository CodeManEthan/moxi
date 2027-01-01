"""The removal listeners of `api.REMOVALS`: the list of them, read whole, and the call of
each in a child process of its own.

`listing()` reads the group from every installed distribution's metadata. Unlike
`moxi.modules.extensions`, which gives what it read before a failure, it says when the
list can't be read whole (`Listing.problem`): a removal then refuses, since a listener it
can't see might be one of them, and so does services' uninstall.

`call(entry, service_id, tag=...)` runs one listener, its import included, as
`python -P -m moxi_services.removals` through `moxi.proc.run`, with `TIMEOUT_S` for the
whole call, `end_leftovers` and `tag`, so that at the limit, and at every other end,
everything the call started is ended. The child loads the entry, calls
`on_remove(service_id)` and writes its answer as one JSON object on a line of its stdout
that starts with `ANSWER`; what the listener prints goes to the child's stderr. On Linux
and macOS the child also watches services by its pid and start time and, once services is
gone, however it ended, ends every process carrying the tag and its own process group,
itself included; on Windows the run's job, which `end_leftovers` makes kill-on-close, does
that. After the run services looks itself for a process still carrying the tag
(`running`), since the run can come back while something of the call still runs: then
`Answer.left` names it, and the removal keeps its mark.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass

import moxi.modules
import moxi.proc

#: How long one listener's call may take, its import included, in seconds.
TIMEOUT_S = 60.0
#: How often the child looks whether services still runs, in seconds.
WATCH_S = 0.25
#: The extension group the listeners are declared in (`api.REMOVALS`).
GROUP = "moxi.services.removals"
#: What starts the child's line of answer on its stdout.
ANSWER = "moxi-services-removal-answer "


@dataclass(frozen=True)
class Listing:
    """The listeners, sorted by name, and why the list isn't whole, or None."""

    entries: tuple[moxi.modules.Extension, ...]
    problem: str | None = None


@dataclass(frozen=True)
class Answer:
    """What one listener's call came to: `ok`; else `reason` and the listener's own
    `fix` (or None); `broken` when it couldn't be loaded; `left`, the pids of what of the
    call still runs."""

    ok: bool
    reason: str | None = None
    fix: str | None = None
    broken: bool = False
    left: tuple[int, ...] = ()


def listing() -> Listing:
    """Every entry of the group, from every installed distribution, read without
    importing any. A distribution whose metadata or entry points can't be read makes the
    list not whole, and `problem` says which."""
    from importlib import metadata

    found: list[moxi.modules.Extension] = []
    problem = None
    try:
        dists = list(metadata.distributions())
    except Exception as exc:  # noqa: BLE001 - a list not read whole refuses a removal
        return Listing((), f"the installed packages can't be read ({exc})")
    seen: set[str] = set()
    for dist in dists:
        try:
            name = dist.metadata["Name"]
            if not name:
                raise ValueError("it has no name")
            key = re.sub(r"[-_.]+", "-", name).lower()
            if key in seen:
                # The first on the path is the one an import finds, as for any package.
                continue
            seen.add(key)
            eps = list(dist.entry_points.select(group=GROUP))
        except Exception as exc:  # noqa: BLE001 - one unreadable package spoils the list
            where = getattr(dist, "_path", None)
            problem = problem or (f"the metadata of the installed package at {where} "
                                  f"can't be read ({exc})" if where else
                                  f"the metadata of an installed package can't be read "
                                  f"({exc})")
            continue
        found += [moxi.modules.Extension(module=ep.name.split(".")[0], name=ep.name,
                                         target=ep.value, distribution=name)
                  for ep in eps]
    return Listing(tuple(sorted(found, key=lambda e: (e.name, e.distribution))), problem)


def call(entry: moxi.modules.Extension, service_id: str, *, tag: str) -> Answer:
    """Run `entry`'s listener for `service_id` in a child process carrying `tag`, for at
    most `TIMEOUT_S` seconds, and say what it came to. An interrupt ends the child and
    everything it started, and is raised."""
    me = moxi.proc.identity(os.getpid())
    argv = [sys.executable, "-P", "-m", "moxi_services.removals",
            str(os.getpid()), repr(me.started if me is not None else -1.0), tag,
            entry.name, entry.target, service_id]
    env = dict(os.environ)
    # The child imports what this process can, a package on a path added at run time too.
    env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
    try:
        done = moxi.proc.run(argv, timeout_s=TIMEOUT_S, env=env, tag=tag,
                             end_leftovers=True, no_window=True)
    except subprocess.TimeoutExpired:
        left = running(tag)
        return Answer(ok=False, reason=f"{entry.name} did not answer within "
                                       f"{TIMEOUT_S:g} s, and its call was ended",
                      fix=f"moxi services remove {service_id.partition('/')[2]}",
                      left=left)
    left = running(tag)
    answer = _read_answer(done)
    if answer is None:
        said = moxi.proc.plain_text(done.stderr or b"").strip().splitlines()
        return Answer(ok=False, reason=f"{entry.name}'s call ended with exit code "
                                       f"{done.returncode} and gave no answer"
                                       + (f": {said[-1]}" if said else ""), left=left)
    if "load" in answer:
        return Answer(ok=False, reason=f"the removal listener of {entry.name} can't be "
                                       f"loaded: {answer['load']}", broken=True, left=left)
    if "refused" in answer:
        fix = answer.get("fix")
        return Answer(ok=False, reason=f"{entry.name} refused: {answer['refused']}",
                      fix=fix if isinstance(fix, str) and fix else None, left=left)
    if left:
        return Answer(ok=False, reason=f"{entry.name} answered, but its call did not end",
                      left=left)
    return Answer(ok=True)


def _read_answer(done) -> dict | None:
    """The child's answer: the last line of its stdout that starts with `ANSWER`."""
    if done.returncode != 0:
        return None
    for line in reversed(moxi.proc.plain_text(done.stdout or b"").splitlines()):
        if line.startswith(ANSWER):
            try:
                found = json.loads(line[len(ANSWER):])
            except ValueError:
                return None
            return found if isinstance(found, dict) else None
    return None


def running(tag: str) -> tuple[int, ...]:
    """The pids of the processes, this one left out, whose environment carries `tag` as
    `moxi.proc.RUN_TAG_ENV`: what of a listener's call still runs."""
    import psutil

    me = os.getpid()
    out = []
    for process in psutil.process_iter():
        if process.pid == me:
            continue
        try:
            if process.status() == psutil.STATUS_ZOMBIE:
                continue
        except psutil.Error:
            continue
        env = moxi.proc.process_env(process.pid) or {}
        if env.get(moxi.proc.RUN_TAG_ENV) == tag:
            out.append(process.pid)
    return tuple(sorted(out))


# --- the child --------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    """The child: `<services pid> <its start time> <tag> <entry name> <target> <service
    id>`. Writes, after `ANSWER`, `{"ok": true}`, `{"load": reason}` or `{"refused":
    reason, "fix": fix}`; what the listener prints goes to stderr."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 6:
        print("usage: python -P -m moxi_services.removals PID STARTED TAG NAME TARGET ID",
              file=sys.stderr)
        return 2
    pid, started, tag, name, target, service_id = args
    out = os.dup(1)
    sys.stdout.flush()
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    if os.name != "nt" and float(started) >= 0:
        # A start time of services that couldn't be read leaves the run's own ends.
        _watch(moxi.proc.ProcId(int(pid), float(started)), tag)
    answer = _answer(name, target, service_id)
    os.write(out, (ANSWER + json.dumps(answer) + "\n").encode("utf-8"))
    return 0


def _answer(name: str, target: str, service_id: str) -> dict:
    entry = moxi.modules.Extension(module=name.split(".")[0], name=name, target=target,
                                   distribution="")
    try:
        loaded = entry.load()
    except moxi.modules.ExtensionError as exc:
        return {"load": exc.reason}
    except BaseException as exc:  # noqa: BLE001 - SystemExit at import is a broken load
        return {"load": f"loading {target} failed: {type(exc).__name__}: {exc}"}
    on_remove = getattr(loaded, "on_remove", None)
    if not callable(on_remove):
        return {"load": f"{target} has no on_remove(service_id)"}
    try:
        on_remove(service_id)
    except BaseException as exc:  # noqa: BLE001 - every way out of the call refuses
        reason = getattr(exc, "reason", None) or str(exc) or type(exc).__name__
        fix = getattr(exc, "fix", None)
        return {"refused": str(reason), "fix": fix if isinstance(fix, str) else None}
    return {"ok": True}


def _watch(parent: moxi.proc.ProcId, tag: str) -> None:
    """End this child and everything of its call, each process carrying `tag`, once
    services, `parent`, is gone."""

    def look() -> None:
        while moxi.proc.alive(parent):
            time.sleep(WATCH_S)
        _end_all(tag)

    threading.Thread(target=look, name="moxi-services-removal-watch", daemon=True).start()


def _end_all(tag: str) -> None:
    import signal

    if tag:
        for pid in running(tag):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    os.killpg(os.getpgrp(), signal.SIGKILL)


if __name__ == "__main__":
    sys.exit(main())
