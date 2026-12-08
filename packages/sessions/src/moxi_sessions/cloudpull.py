"""One pull of a cloud Claude Code session's transcript, and a run of pulls.

A pull runs Claude Code's own teleport with one fixed prompt (`PROMPT`) on the cheapest
model (`MODEL`) and no tools, in sessions' pull folder (`cloud.pull_dir()`), with stdin
closed and output captured, bounded by `cloud.pull_wait_s` with its whole process tree:

    claude -p --teleport <session_ key> --safe-mode --strict-mcp-config --tools ""
           --model haiku --output-format json "Reply with the single word ok."

`--safe-mode` loads none of the user's hooks, plugins, MCP servers or instruction files,
`--strict-mcp-config` with no config loads no MCP server, and `--tools ""` leaves the turn
no tool, so it can do nothing but answer. The answer's JSON gives `total_cost_usd`, kept in
the list, and its error flag, logged; its `result` text is never read.

**The environment** (`pull_env`): this process's, then every `MOXI_*` name removed, the
`CLAUDE*` half of a session's stamps removed by the core's `scrub_claude` (which keeps the
user's own Claude Code configuration and sign-in) and `AI_AGENT` with it, and each name of
the core's terminal record set (`PATH`, `PATHEXT`, the home folders, `CLAUDE_CONFIG_DIR`,
...) to the record's value, one the record holds as unset removed. On Windows names
compare without case. With no record the process's own values stay. `claude` is found
with `moxi.paths.which` over that environment.

**The steps** (`pull`), under the pull lock (`cloud.pull_lock_path()`), which one pull
holds at a time: `claude purge <pull folder> -y`, run like the pull and judged by what it
leaves; the pull; the copy, the one transcript under the projects root of the pull's
environment, in a project folder that may hold one (`cloud.may_hold_pull_copies`), whose
head names the pull folder and that was written since the pull began;
the merge into the store (`cloudmerge`); `claude purge` again, and a check that the copy
is gone. The list's entry is written once, under the list lock, after the merge; no list
lock is held while `claude` runs.

**The answer** (`ok`, `not-found`, `no-history`, `refused` or `failed`): one copy holding
the cloud's lines is `ok` whatever the exit, the turn's answer, or a stop at the bound;
otherwise Claude Code's stderr names the miss (`Session not found`, `Couldn't load the
history of cloud session`, `invalid session ID`); anything else is `failed` with its first
line cut at 200 characters: no copy, more than one, a copy with no line of the cloud's, no
exit within the bound, or a store that couldn't be written.

After a pull run that stored lines, each entry point of the group `moxi.sessions.cloud` is
called with the store ids that changed, a tuple of str; memory registers one that starts
its walk.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import files, modules, paths, proc, terminal

from . import cloud, cloudmerge

PROMPT = "Reply with the single word ok."
MODEL = "haiku"
#: The group whose entry points hear of the store ids a pull run changed.
STORED_GROUP = "moxi.sessions.cloud"
NOT_FOUND_TEXT = "Session not found"
NO_HISTORY_TEXT = "Couldn't load the history of cloud session"
REFUSED_TEXT = "invalid session ID"
NO_CLAUDE = "no claude on the PATH your terminal records"
NO_COPY = "no copy was written"
MANY_COPIES = "more than one copy"
NO_CLOUD_LINE = "the copy holds no line of the cloud session"
NOT_LISTED = "not recorded: removed before its pull began"
LINE_MAX_CHARS = 200
#: How far before a pull's start a copy's modification time may fall and still be the
#: pull's: coarse file system clocks.
_MTIME_SLACK_S = 2.0

_log = logging.getLogger("moxi.sessions")


@dataclass
class Pulled:
    """One pull's outcome: the session's `key`, its `answer` and that answer's `line`,
    how many lines it brought (`new_lines`), how many are stored, a recorded gap's note,
    the turn's `cost_usd`, and how the store was written (`append`, `rewrite`, `same`)."""

    key: str
    answer: str
    line: str | None = None
    new_lines: int = 0
    lines_stored: int | None = None
    newest_line_at: str | None = None
    gap: str | None = None
    cost_usd: float | None = None
    written: str | None = None
    leftover: str | None = None
    store_id: str = ""

    @property
    def ok(self) -> bool:
        return self.answer == cloud.OK

    def as_dict(self) -> dict:
        return {"session": self.key, "store_id": self.store_id, "answer": self.answer,
                "line": self.line, "new_lines": self.new_lines,
                "lines_stored": self.lines_stored, "gap": self.gap,
                "cost_usd": self.cost_usd}


# --- the environment and the command -------------------------------------------------

def read_record():
    """The core's terminal record, or None when there is none to read."""
    try:
        found = terminal.read()
    except (LookupError, OSError):
        return None
    return found if isinstance(found, terminal.Record) else None


def pull_env(base: Mapping[str, str] | None = None, *, record=None,
             use_record: bool = True, is_windows: bool = os.name == "nt") -> dict[str, str]:
    """The environment a pull runs with (module docstring). `record` is a terminal record
    (None: the core's, read now); with `use_record` false, or no record, the record's
    names keep this environment's values."""
    norm = str.upper if is_windows else (lambda name: name)
    env = {name: value for name, value in (os.environ if base is None else base).items()
           if not norm(name).startswith("MOXI_")}
    env = modules.scrub_claude(env, is_windows=is_windows)
    if use_record and record is None:
        record = read_record()
    if not use_record or record is None:
        return env
    held = {norm(name): value for name, value in record.env.items()
            if not norm(name).startswith("MOXI_")}
    for name in list(env):
        if terminal.in_set(norm(name), fold=is_windows) and not norm(name).startswith("MOXI_"):
            del env[name]
    env.update(held)
    return env


def command(claude: str, key: str) -> list[str]:
    """The pull's command line for the session `key`."""
    return [claude, "-p", "--teleport", key, "--safe-mode", "--strict-mcp-config",
            "--tools", "", "--model", MODEL, "--output-format", "json", PROMPT]


def purge_command(claude: str, pull_dir: Path) -> list[str]:
    return [claude, "purge", str(pull_dir), "-y"]


# --- finding the copy ----------------------------------------------------------------

def projects_root(env: Mapping[str, str]) -> Path:
    """Claude Code's projects root in the pull's environment."""
    return paths.claude_home(env) / "projects"


def copies(env: Mapping[str, str], *, since: float = 0.0) -> list[Path]:
    """Every pull's copy under the projects root of `env` modified at or after `since`.
    Only the project folders that may hold one (`cloud.may_hold_pull_copies`) are read."""
    root = projects_root(env)
    found: list[Path] = []
    try:
        project_dirs = [p for p in root.iterdir()
                        if cloud.may_hold_pull_copies(p.name) and p.is_dir()]
    except OSError:
        return found
    for project_dir in project_dirs:
        try:
            names = list(project_dir.glob("*.jsonl"))
        except OSError:
            continue
        for path in names:
            try:
                if path.stat().st_mtime < since - _MTIME_SLACK_S:
                    continue
            except OSError:
                continue
            if cloud.is_pull_copy(path):
                found.append(path)
    return sorted(found)


# --- the answer ----------------------------------------------------------------------

def first_line(text: str) -> str | None:
    for raw in text.splitlines():
        if raw.strip():
            return raw.strip()[:LINE_MAX_CHARS]
    return None


def miss_of(stderr: str) -> str | None:
    """The miss Claude Code's stderr names, or None."""
    if NOT_FOUND_TEXT in stderr:
        return cloud.NOT_FOUND
    if NO_HISTORY_TEXT in stderr:
        return cloud.NO_HISTORY
    if REFUSED_TEXT in stderr:
        return cloud.REFUSED
    return None


def turn_of(stdout: str) -> tuple[float | None, bool]:
    """The turn's `total_cost_usd` and error flag from its JSON answer; never its text."""
    try:
        doc = json.loads(stdout)
    except ValueError:
        return None, False
    if not isinstance(doc, dict):
        return None, False
    cost = doc.get("total_cost_usd")
    cost = float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None
    return cost, bool(doc.get("is_error"))


def _text(data) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", "replace")
    return data


# --- one pull ------------------------------------------------------------------------

def _run(argv: Sequence[str], env: Mapping[str, str], cwd: Path, wait_s: float):
    """Run `argv`; returns (stdout, stderr, stopped at the bound)."""
    try:
        done = proc.run(list(argv), timeout_s=wait_s, env=env, cwd=cwd, end_tree=True)
    except subprocess.TimeoutExpired as exc:
        return _text(exc.stdout), _text(exc.stderr), True
    except OSError as exc:
        return "", str(exc), False
    return _text(done.stdout), _text(done.stderr), False


def _purge(claude: str, env: Mapping[str, str], pull_dir: Path, wait_s: float) -> None:
    # Judged by what it leaves: it exits 1 on a folder with nothing to remove.
    _run(purge_command(claude, pull_dir), env, pull_dir, wait_s)


def pull_locked(key: str, *, wait_s: float, env: Mapping[str, str],
                now: Callable[[], float] = time.time) -> Pulled:
    """Pull `key` into the store; the caller holds the pull lock. Writes no list entry.
    `now` goes unused: a copy is told by its modification time, which only the system's
    own clock gives, whatever clock the caller keeps the list by."""
    del now
    sid = cloud.store_id(key)
    claude = paths.which("claude", env)
    if claude is None:
        return Pulled(key, cloud.FAILED, NO_CLAUDE, store_id=sid)
    pull_dir = cloud.pull_dir()
    files.private_dir(pull_dir)
    cloud.store_dir(make=True)
    _purge(claude, env, pull_dir, wait_s)
    left = copies(env)
    leftover = str(left[0]) if left else None
    started = time.time()
    stdout, stderr, stopped = _run(command(claude, key), env, pull_dir, wait_s)
    found = [path for path in copies(env, since=started) if path not in left]
    cost, turn_failed = turn_of(stdout) if not stopped else (None, False)
    if turn_failed:
        _log.warning("cloud pull %s: the pull's turn answered an error", key)
    pulled = _judge(key, sid, found, stderr, stopped=stopped, wait_s=wait_s)
    pulled.cost_usd = cost
    if found or left:
        _purge(claude, env, pull_dir, wait_s)
        still = [path for path in (*found, *left) if path.exists()]
        leftover = str(still[0]) if still else None
        if still:
            _log.warning("cloud pull %s: a copy was left at %s", key, leftover)
    pulled.leftover = leftover
    return pulled


def _judge(key: str, sid: str, found: list[Path], stderr: str, *, stopped: bool,
           wait_s: float) -> Pulled:
    if len(found) > 1:
        return Pulled(key, cloud.FAILED, MANY_COPIES, store_id=sid)
    if len(found) == 1:
        try:
            with open(found[0], "rb") as fh:
                pulled_lines = cloudmerge.cloud_lines(cloudmerge.parse_lines(fh))
        except OSError as exc:
            return Pulled(key, cloud.FAILED, first_line(str(exc)), store_id=sid)
        if pulled_lines:
            return _store(key, sid, pulled_lines, is_whole=not stopped)
    miss = miss_of(stderr)
    if miss is not None:
        return Pulled(key, miss, first_line(stderr), store_id=sid)
    if stopped:
        return Pulled(key, cloud.FAILED, f"no exit within {wait_s:g} s", store_id=sid)
    if found:
        return Pulled(key, cloud.FAILED, NO_CLOUD_LINE, store_id=sid)
    return Pulled(key, cloud.FAILED, first_line(stderr) or NO_COPY, store_id=sid)


def _store(key: str, sid: str, pulled_lines: list[dict], *, is_whole: bool) -> Pulled:
    path = cloud.store_path(sid)
    stored = cloudmerge.read_stored(path)
    pulled_lines = [cloudmerge.as_stored(line, sid) for line in pulled_lines]
    merged = cloudmerge.merge(stored, pulled_lines, is_whole=is_whole)
    try:
        written = cloudmerge.write(path, stored, merged.lines)
    except OSError as exc:
        return Pulled(key, cloud.FAILED, first_line(f"the store couldn't be written: {exc}"),
                      store_id=sid)
    return Pulled(key, cloud.OK, None, new_lines=merged.new_lines,
                  lines_stored=len(merged.lines),
                  newest_line_at=cloudmerge.newest_time(merged.lines), gap=merged.gap,
                  written=written, store_id=sid)


# --- the list's side -----------------------------------------------------------------

def record_outcome(pulled: Pulled, *, now: float) -> None:
    """Write the pull's outcome into its list entry, under the list lock."""
    gap = None
    if pulled.gap:
        gap = {"at": cloud.now_stamp(now), "note": pulled.gap}

    def apply(doc: dict) -> None:
        doc["leftover"] = pulled.leftover
        entry = doc["sessions"][cloud.HARNESS].get(pulled.key)
        if entry is None:
            return
        cloud.after_pull(entry, pulled.answer, now=now, line=pulled.line,
                         new_lines=pulled.new_lines, newest_line_at=pulled.newest_line_at,
                         lines_stored=pulled.lines_stored, gap=gap,
                         cost_usd=pulled.cost_usd)

    cloud.change(apply)


def pull(key: str, *, wait_s: float, env: Mapping[str, str] | None = None,
         now: Callable[[], float] = time.time) -> Pulled:
    """Take the pull lock, pull `key`, write its entry, and free the lock. A session no
    longer listed once the lock is taken (removed while the pull waited) is not pulled:
    its answer is `failed` with `NOT_LISTED`, and nothing is stored."""
    run_env = pull_env() if env is None else dict(env)
    with files.lock(cloud.pull_lock_path(), timeout_s=None):
        if cloud.entry_for(key) is None:
            return Pulled(key, cloud.FAILED, NOT_LISTED, store_id=cloud.store_id(key))
        pulled = pull_locked(key, wait_s=wait_s, env=run_env, now=now)
        record_outcome(pulled, now=now())
    return pulled


def tell_stored(store_ids: Sequence[str]) -> None:
    """Call each entry point of `STORED_GROUP` with the store ids a run changed."""
    if not store_ids:
        return
    for ext in modules.extensions(STORED_GROUP):
        try:
            ext.load()(tuple(store_ids))
        except Exception as exc:  # noqa: BLE001 - a hearer's failure never fails a pull
            _log.warning("cloud pull: %s didn't take the stored ids: %s", ext.name, exc)


def remove(key: str) -> dict | None:
    """Forget `key` and remove its stored copy, under the pull lock and then the list
    lock, so no merge of it is writing. Returns the entry, or None when not listed."""
    with files.lock(cloud.pull_lock_path(), timeout_s=None):
        entry = cloud.forget(key)
        if entry is not None:
            try:
                cloud.store_path(entry["store_id"]).unlink()
            except FileNotFoundError:
                pass
    return entry


def remove_old(*, keep_days: int, now: float) -> list[str]:
    """With `keep_days` 1 or more, remove each session whose newest stored line is older
    than that, as `remove` does; at 0 remove nothing. Returns the keys removed."""
    if keep_days <= 0:
        return []
    gone = []
    for entry in cloud.entries():
        newest = cloud.stamp_seconds(entry.get("newest_line_at"))
        if newest is not None and now - newest > keep_days * 86400:
            if remove(entry["key"]) is not None:
                gone.append(entry["key"])
    return gone


def settle_due(*, settle_days: int, now: float) -> list[dict]:
    """Turn each session whose newest line is older than `settle_days` `settled`, and
    return the entries the timer pulls now."""

    def apply(doc: dict) -> list[dict]:
        due = []
        for entry in doc["sessions"][cloud.HARNESS].values():
            if (entry["state"] in (cloud.NEW, cloud.LIVE, cloud.FAILING)
                    and cloud.is_settled(entry, now=now, settle_days=settle_days)):
                entry["state"] = cloud.SETTLED
            if cloud.is_due(entry, now=now):
                due.append(dict(entry))
        return sorted(due, key=lambda e: (e.get("last_pull_at") or "", e["key"]))

    return cloud.change(apply)


def run_due(*, wait_s: float, settle_days: int, keep_days: int,
            now: Callable[[], float] = time.time) -> list[Pulled]:
    """The timer's run: settle, pull every due session in turn (the pull lock taken and
    freed around each; one removed meanwhile is left out), remove copies past
    `keep_days`, and tell the hearers."""
    run_env = pull_env()
    out = []
    for entry in settle_due(settle_days=settle_days, now=now()):
        pulled = pull(entry["key"], wait_s=wait_s, env=run_env, now=now)
        if pulled.line != NOT_LISTED:
            out.append(pulled)
    remove_old(keep_days=keep_days, now=now())
    tell_stored([p.store_id for p in out if p.ok and p.written not in (None, "same")])
    return out


class Off(Exception):  # noqa: N818 -- a refusal, named by what it says
    """`cloud.enabled` is false."""

    def __init__(self):
        super().__init__(OFF_LINE)


OFF_LINE = "cloud pulls are off: moxi config set sessions cloud.enabled true"


def cloud_pull(session: str | None = None, *,
               now: Callable[[], float] = time.time) -> list[Pulled]:
    """Pull `session` now (recording it first, source `hand`, when it isn't listed), or,
    with None, every due session as the timer does. Raises `Off` while `cloud.enabled`
    is false and `cloud.Refused` for a form Moxi can't pull."""
    from . import settings

    if not settings.cloud_enabled():
        raise Off()
    wait_s, settle_days, keep_days = settings.cloud_limits()
    if session is None:
        return run_due(wait_s=wait_s, settle_days=settle_days, keep_days=keep_days, now=now)
    key, _ = cloud.parse(session)
    if cloud.entry_for(key) is None:
        cloud.cloud_add(session, source="hand", now=now())
    pulled = pull(key, wait_s=wait_s, now=now)
    if pulled.ok and pulled.written not in (None, "same"):
        tell_stored([pulled.store_id])
    return [pulled]


__all__ = ["OFF_LINE", "Off", "cloud_pull", "MANY_COPIES", "MODEL", "NO_CLAUDE", "NO_CLOUD_LINE", "NO_COPY", "NOT_LISTED", "PROMPT",
           "Pulled", "STORED_GROUP", "command", "copies", "miss_of", "projects_root",
           "pull", "pull_env", "pull_locked", "purge_command", "read_record",
           "record_outcome", "remove", "remove_old", "run_due", "settle_due",
           "tell_stored", "turn_of"]
