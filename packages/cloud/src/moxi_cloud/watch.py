"""The notes watcher: commits and pushes what a session writes under a notes
export clone's `notes/` folder, to that clone's `notes-cloud/<id>` branch.

It runs only in a cloud session. It commits through repo's one committer, whose
prepare step drops a staged blob holding a credential its tip copy (at the
remote-tracking default branch) does not hold. A hand commit on the session
branch is not pushed: the watcher leaves that clone alone and says so, so
nothing reaches the host unscanned through the watcher.

The branch's `<id>` is made at the VM's first commit and kept in the state file, so every
clone and every later watcher in the VM uses the one branch name. Each clone the watcher
makes the branch in holds the id in its own git config too, and a pass whose state has
none takes it from there. A push that failed is tried again by a later pass, with or
without a new change: repo's committer keeps the time between tries, and only the last
pass at a stop goes ahead of it.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import secrets as _secrets
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import git, notessession, session

SPEC_PREFIX = "cloud/notes-watch."
BRANCH_PREFIX = "notes-cloud/"
STATE_FILE = "watch.json"
PID_FILE = "watch.pid"
LOCK_FILE = "watch.lock"
HOOK_FILE = "watch-hook.json"
#: The key of a clone's own git config that holds the id of the branch made there.
BRANCH_ID_KEY = "moxi-cloud.notes-branch-id"
BRANCH_ID = re.compile(r"[0-9]{8}t[0-9]{4}-[0-9a-f]{6}")
SETTLE_S = 15.0
SETTLE_MAX_S = 45.0
STOP_PASS_TIMEOUT_S = 30.0
PUSH_WARN_S = 300.0
#: The least seconds between two tries of a branch's push, kept by repo's committer.
PUSH_RETRY_S = 60
#: A commit interval no clone has waited out: a pass with it only pushes.
PUSH_ONLY_INTERVAL_S = 100 * 365 * 86400
#: What the state keeps of a clone from one pass to the next, by the clone's path and
#: through passes that don't find it: the failed push and when the first of the failures
#: in a row was, the last commit a push sent, and, while the default branch isn't known,
#: when origin was asked for it and what came of that.
KEPT_KEYS = ("push_error", "push_error_since", "pushed_tip", "default_asked")
#: The reason a clone gets while git gives no count of what waits there.
UNPUSHED_UNKNOWN = "git can't say what here is not pushed yet"


class _StopPassExpired(BaseException):
    """The last pass ran out of time. Not an `Exception`, so neither the pass nor repo's
    committer takes it for one clone's failure and goes on."""


def _state_dir(env=None) -> Path:
    from moxi.paths import Layout
    return Layout("cloud").state_dir(env)


def state_path(env=None) -> Path:
    return _state_dir(env) / STATE_FILE


def lock_path(env=None) -> Path:
    return _state_dir(env) / LOCK_FILE


def read_state(env=None) -> dict:
    try:
        data = json.loads(state_path(env).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(env, data: dict) -> None:
    try:
        from moxi import files
        state_path(env).parent.mkdir(parents=True, exist_ok=True)
        files.atomic_write(state_path(env), json.dumps(data, indent=1).encode("utf-8"))
    except OSError:
        pass


def _write_pid(env) -> None:
    from moxi import files, proc

    ident = proc.identity(os.getpid())
    if ident is None:
        return
    data = {"pid": ident.pid, "started": ident.started}
    path = _state_dir(env) / PID_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    files.atomic_write(path, json.dumps(data).encode("utf-8"))


def _clear_pid(env) -> None:
    path = _state_dir(env) / PID_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("pid") == os.getpid():
            path.unlink(missing_ok=True)
    except (OSError, ValueError):
        pass


def watcher_running(env=None) -> bool:
    """True while a watcher holds the lock. Never reads the pid file."""
    from moxi import files
    path = lock_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with files.lock(path, timeout_s=0):
            return False
    except Exception:  # noqa: BLE001 -- LockTimeout or held by another thread/process
        return True


def _new_branch_id() -> str:
    now = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dt%H%M")
    return f"{now}-{_secrets.token_hex(3)}"


def _held_branch_id(clone: str) -> str | None:
    """The branch id the clone's own git config holds, when it is a well-formed one."""
    ran = git.run(["config", "--local", "--get", BRANCH_ID_KEY], cwd=clone)
    return ran.out if ran.ok and BRANCH_ID.fullmatch(ran.out) else None


def _now_stamp() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _recorded_default(clone: str) -> str | None:
    """The remote-tracking ref the clone's own `refs/remotes/origin/HEAD` names, when the
    clone holds it and it is no session's branch."""
    ran = git.run(["symbolic-ref", "-q", "refs/remotes/origin/HEAD"], cwd=clone)
    ref = ran.out if ran.ok else ""
    return ref if _can_be_default(ref) and _tip(clone, ref) else None


def _can_be_default(ref: str) -> bool:
    return ref.startswith("refs/remotes/origin/") and not (
        ref.endswith("/HEAD") or ref.startswith(f"refs/remotes/origin/{BRANCH_PREFIX}"))


def _default_ref(clone: str) -> str | None:
    """The remote-tracking ref of the default branch, read from the clone alone: the
    recorded one, else the only branch origin has beside the sessions' own; None when
    neither says."""
    ref = _recorded_default(clone)
    if ref:
        return ref
    listed = git.run(["for-each-ref", "--format=%(refname)", "refs/remotes/origin/"],
                     cwd=clone)
    branches = [line.strip() for line in listed.out.splitlines()
                if _can_be_default(line.strip())]
    return branches[0] if len(branches) == 1 else None


def _record_default(clone: str) -> str | None:
    """Give a clone with no `refs/remotes/origin/HEAD` one, so its default branch stays
    known whatever branches come later: the branch origin says is its default, else, when
    origin doesn't say, the only one it can be. Returns why it can't be known, or None."""
    ran = git.run(["ls-remote", "--symref", "origin", "HEAD"], cwd=clone)
    said = re.search(r"^ref: refs/heads/(\S+)\tHEAD$", ran.out, re.MULTILINE)
    if said:
        ref = f"refs/remotes/origin/{said[1]}"
        if not _can_be_default(ref) or not _tip(clone, ref):
            return f"origin's default branch is {said[1]}, which this clone doesn't hold"
    else:
        ref = _default_ref(clone)
        if ref is None:
            return ("origin doesn't say which of its branches is the default"
                    + ("" if ran.ok else f" ({ran.line()})"))
    wrote = git.run(["symbolic-ref", "refs/remotes/origin/HEAD", ref], cwd=clone)
    return None if wrote.ok else f"its default branch can't be recorded ({wrote.line()})"


def _current_branch(clone: str) -> str | None:
    ran = git.run(["symbolic-ref", "-q", "--short", "HEAD"], cwd=clone)
    return ran.out.strip() if ran.ok and ran.out.strip() else None


def _tip_text(clone: str, path: str) -> str | None:
    """The tip copy: the file at `path` on the remote-tracking default branch. None both
    when it has no such file and when git can't say: without a tip copy the scan allows
    nothing, so None can only hold a file back."""
    ref = _default_ref(clone)
    if not ref:
        return None
    ran = git.run(["show", f"{ref}:{path}"], cwd=clone)
    return ran.answer.shown if ran.ok else None


def _repo_api():
    from moxi import modules
    found = modules.load("repo", interface=1)
    return found.api if found.ok else None


def _secrets_api():
    from moxi import modules
    found = modules.load("secrets", interface=1)
    return found.api if found.ok else None


def prepare(ctx):
    """Repo committer prepare: drop a staged blob with a new credential finding."""
    repo_api = _repo_api()
    if repo_api is None:
        # No Prepared available without repo; refuse by raising, which the
        # committer reports as a prepare failure.
        raise RuntimeError("repo can't be loaded for the notes watcher prepare")
    prepared_cls = repo_api.Prepared
    secrets_api = _secrets_api()
    if secrets_api is None:
        return prepared_cls(refuse="secrets can't be loaded: the watcher never pushes unscanned")
    allowlist_cls, scan = secrets_api.Allowlist, secrets_api.scan
    drop = []
    clone = str(ctx.root)
    for change in ctx.changes:
        if not change.blob or not change.path.startswith("notes/"):
            if change.path != "notes" and not change.path.startswith("notes/"):
                drop.append((change.path, "cloud/not-notes"))
            continue
        # The staged text. Whatever keeps git from giving it, the file wasn't scanned.
        staged = git.run(["cat-file", "-p", change.blob], cwd=clone)
        if not staged.ok:
            drop.append((change.path, "credentials/unscanned"))
            continue
        text = staged.answer.shown
        tip = _tip_text(clone, change.path)
        allow = None
        if tip is not None:
            try:
                tip_hits = scan(tip, ("credentials",), path=change.path)
                lines = []
                for hit in tip_hits:
                    fp = hit.fingerprint.removeprefix("sha256:")
                    lines.append(f"{change.path}\tcredentials/{hit.rule}\tsha256:{fp}\t2026-01-01\ttip copy")
                allow = allowlist_cls.from_text("\n".join(lines) + ("\n" if lines else ""))
            except Exception:  # noqa: BLE001 -- can't build allowance: hold the file
                drop.append((change.path, "credentials/unscanned"))
                continue
        try:
            hits = scan(text, ("credentials",), path=change.path, allow=allow)
        except Exception:  # noqa: BLE001
            drop.append((change.path, "credentials/unscanned"))
            continue
        if hits:
            drop.append((change.path, f"credentials/{hits[0].rule}"))
    return prepared_cls(drop=tuple(drop))


def _hand_commit_block(clone: str, rev: str, default_ref: str) -> bool:
    """True when `rev`, the session branch or HEAD, holds a commit the default branch
    doesn't have that the watcher didn't both author and commit, or git can't say: it
    would be pushed unscanned. An amended commit keeps its author; its committer is
    whoever amended it. Each email is printed in `<>`, so an empty one is still a line."""
    ran = git.run(["log", "--format=<%ae>%n<%ce>", f"{default_ref}..{rev}"], cwd=clone)
    return not ran.ok or not all(re.fullmatch(r"<.+@moxi-cloud\.invalid>", line)
                                 for line in ran.out.splitlines())


def _dirty_notes(clone: str) -> list[str] | None:
    """The changed paths under the clone's notes, or None when git can't say."""
    ran = git.run(["status", "--porcelain", "--", "notes"], cwd=clone)
    if not ran.ok:
        return None
    return [line[3:] for line in ran.out.splitlines() if len(line) > 3]


def _tip(clone: str, ref: str) -> str | None:
    ran = git.run(["rev-parse", "-q", "--verify", f"{ref}^{{commit}}"], cwd=clone)
    return (ran.out or None) if ran.ok else None


def _unpushed(clone: str, branch: str,
              pushed_tip: str | None) -> tuple[int | None, bool]:
    """How many commits on `branch` its remote doesn't have, None when git can't say, and
    whether the branch is known to be there. A clone that doesn't track the branch goes by
    `pushed_tip`, the last commit a push sent; for a branch never pushed, the commits are
    those on none of the remote's branches."""
    ref = f"refs/heads/{branch}"
    for there in (f"refs/remotes/origin/{branch}", pushed_tip):
        if there and _tip(clone, there):
            ran = git.run(["rev-list", "--count", f"{there}..{ref}"], cwd=clone)
            return (int(ran.out) if ran.ok else None), True
    ran = git.run(["rev-list", "--count", ref, "--not", "--remotes=origin"], cwd=clone)
    return (int(ran.out) if ran.ok else None), False


def _is_data_repo(clone_path: str, env) -> bool:
    from . import repos, settings
    try:
        cloud = settings.read(env)
        rows = repos.rows(env)
    except Exception:  # noqa: BLE001
        return False
    from .setup import data_repos
    data = data_repos(cloud, rows)
    url = git.origin(clone_path)
    if not url:
        return False
    from moxi import github
    repo = github.repo_of_remote(url)
    return bool(repo and repo.lower() in data)


def _owned_by_watcher(path: str) -> bool:
    own = getattr(os, "getuid", None)
    if own is None:
        return True
    try:
        return os.stat(path).st_uid == own()
    except OSError:
        return False


def _discovery(env=None, cwd=None) -> tuple[list, dict]:
    present = notessession.find_present(cwd, env)
    out = []
    skipped = {}
    record = session.read(env)
    for item in present:
        if record.project:
            # never the session's project clone: present clones have markers,
            # project clones don't, but guard by path repo
            from moxi import github
            url = git.origin(item.path)
            repo = item.repo or (github.repo_of_remote(url) if url else None)
            if repo and repo.lower() == record.project.lower():
                skipped[item.name] = {"path": item.path,
                                      "reason": "the session project clone is never watched"}
                continue
        if str(notessession.staging_dir(env)) in os.path.realpath(item.path):
            continue
        if not _owned_by_watcher(item.path):
            skipped[item.name] = {"path": item.path,
                                  "reason": "clone owned by another user"}
            continue
        if _is_data_repo(item.path, env):
            continue
        out.append(item)
    return out, skipped


def discover(env=None, cwd=None) -> list:
    return _discovery(env, cwd)[0]


def _save_clone(env, state: dict, item, info: dict, *, commit: bool, push: bool,
                push_retry_s: float) -> str | None:
    """With `commit`, commit what changed in one clone; with `push`, push what its branch
    has that the remote doesn't, unless a push failed less than `push_retry_s` ago. Writes
    what a reader is told into `info`, and returns why this call's push failed."""
    clone = item.path
    branch_id = state.get("branch_id")
    want = BRANCH_PREFIX + (branch_id or "<id>")
    branch = _current_branch(clone)
    elsewhere = (f"clone on {branch or 'no branch'}, not {want}; notes written there come "
                 f"home only on {want}")
    if branch != want and branch_id and _tip(clone, f"refs/heads/{want}"):
        info["reason"] = elsewhere
        return None
    committing = commit and bool(_dirty_notes(clone))
    due = committing or (
        push and branch == want
        and (_unpushed(clone, want, info.get("pushed_tip"))[0] or 0) > 0)
    if due and not _recorded_default(clone):
        asked = info.get("default_asked")
        if not asked or time.time() - asked["at"] >= PUSH_RETRY_S:
            asked = {"at": time.time(), "why": _record_default(clone)}
        if asked["why"]:
            info["default_asked"] = asked
            info["reason"] = (f"nothing is committed or pushed here: {asked['why']}, so a "
                              "commit made by hand can't be told apart")
            return None
    info.pop("default_asked", None)
    default_ref = _default_ref(clone)
    if default_ref is None:
        return None
    if branch not in (None, want, default_ref.removeprefix("refs/remotes/origin/")):
        info["reason"] = elsewhere
        return None
    if _hand_commit_block(clone, branch or "HEAD", default_ref):
        info["reason"] = ("a hand commit on the session branch is not pushed by the "
                          "watcher (it was not scanned)")
        info["hand_commit"] = True
        return None
    if not due:
        return None
    if branch != want:
        if not branch_id:
            branch_id = state["branch_id"] = _new_branch_id()
            want = BRANCH_PREFIX + branch_id
            # On disk before the branch is: a watcher that ends here is followed by one
            # that knows the branch as its own.
            _write_state(env, state)
        for args in (["config", "--local", "--replace-all", BRANCH_ID_KEY, branch_id],
                     ["checkout", "-q", "-b", want]):
            ran = git.run(args, cwd=clone)
            if not ran.ok:
                info["reason"] = f"can't switch to {want}: {ran.line()}"
                return None
    try:
        repo_api = _repo_api()
        if repo_api is None:
            raise RuntimeError("repo is not installed")
        spec = repo_api.Spec(
            # The committer also pushes each branch whose push failed under the spec's
            # name. With the id in it, that is only ever this branch, which was checked.
            name=f"{SPEC_PREFIX}{item.name}.{branch_id}", root=Path(clone),
            paths=("notes",),
            author=(f"cloud session {branch_id}", f"{branch_id}@moxi-cloud.invalid"),
            # The committer pushes on a pass that is too early to commit as well.
            min_interval_s=0 if committing else PUSH_ONLY_INTERVAL_S,
            message=lambda changes: (f"notes: {len(changes)} paths from cloud "
                                     f"session {branch_id}"),
            prepare="moxi_cloud.watch:prepare", push="origin" if push else None,
            push_backoff_s=push_retry_s)
        result = repo_api.commit(spec, wait_s=5)
    except Exception as exc:  # noqa: BLE001
        return str(exc)
    for path, why in result.left:
        info["held"].append({"path": path, "rule": why})
    if result.status not in ("committed", "clean", "throttled"):
        info["reason"] = f"the commit failed: {result.detail or result.status}"
    if result.push_error:
        return result.push_error
    if want in result.pushed:
        info["pushed_tip"] = _tip(clone, f"refs/heads/{want}")
    if want in result.pushed or any(part[0] == want for part in result.pushed_part):
        info.pop("push_error", None)
        info.pop("push_error_since", None)
    return None


def _note_unpushed(state: dict, item, info: dict, error: str | None) -> None:
    """Write into `info` what is not pushed after a pass, and the failed push: `error`
    when the pass's own failed, else the earlier one for as long as anything waits, or as
    git can't say whether anything does."""
    dirty = _dirty_notes(item.path)
    info["dirty"] = dirty or []
    want = BRANCH_PREFIX + str(state.get("branch_id"))
    count, there = 0, False
    held = git.run(["rev-parse", "-q", "--verify", f"refs/heads/{want}"], cwd=item.path)
    if held.ok:
        count, there = _unpushed(item.path, want, info.get("pushed_tip"))
    elif held.code != 1:  # git's answer for a branch that isn't there
        count = None
    info["not_pushed_count"] = count or 0
    unknown = dirty is None or count is None
    if unknown:
        info.setdefault("reason", UNPUSHED_UNKNOWN)
    elif info.get("reason") == UNPUSHED_UNKNOWN:
        info.pop("reason")
    if error:
        info["push_error"] = error
        info.setdefault("push_error_since", _now_stamp())
    elif unknown:
        return
    elif not count and (there or not info["dirty"]):
        info.pop("push_error", None)
        info.pop("push_error_since", None)


def _may_hold_up(row: tuple) -> tuple[bool, bool, bool]:
    """The last pass's order: a clone comes later when git's index lock is there, which a
    commit waits for; when origin must be asked for its default branch; and when its last
    push failed."""
    item, info = row
    return (os.path.exists(os.path.join(item.path, ".git", "index.lock")),
            _recorded_default(item.path) is None, "push_error" in info)


def one_pass(env=None, cwd=None, *, ready_paths: set[str] | None = None,
             starter: str = "watch", last: bool = False) -> dict:
    """One watcher pass. Returns the state dict written.

    It commits the clones in `ready_paths` (None: every one) and tries each push that
    waits. The `last` pass, at a stop, commits every clone before it pushes any, and then
    tries each push once, however short ago one failed. A clone that may hold the others
    up goes after them."""
    from moxi import modules
    state = read_state(env)
    state.setdefault("since", _now_stamp())
    state["started_by"] = state.get("started_by") or starter
    # repo/secrets availability
    missing = None
    if not modules.available("repo"):
        missing = "repo is not installed"
    elif not modules.available("secrets"):
        missing = "secrets is not installed"
    present, skipped = ([], {}) if missing else _discovery(env, cwd)
    if not BRANCH_ID.fullmatch(str(state.get("branch_id"))):
        state.pop("branch_id", None)
        for held in filter(None, (_held_branch_id(item.path) for item in present)):
            state["branch_id"] = held
            break
    kept = state.get("kept") if isinstance(state.get("kept"), dict) else {}
    rows = [(item, {"path": item.path, "not_pushed": [], "held": [],
                    **(kept.get(item.path) or {})}) for item in present]
    if last:
        for _, info in rows:
            info.pop("default_asked", None)
    # In the last pass every clone is checked again before its push.
    for commit, push in ((True, False), (False, True)) if last else ((True, True),):
        if last:
            rows.sort(key=_may_hold_up)
        for item, info in rows:
            settled = ready_paths is None or os.path.realpath(item.path) in ready_paths
            error = _save_clone(env, state, item, info, commit=commit and settled,
                                push=push, push_retry_s=0 if last else PUSH_RETRY_S)
            _note_unpushed(state, item, info, error)
    clones_state = dict(skipped)
    for item, info in rows:
        clones_state[item.name] = info
        kept[item.path] = {key: info[key] for key in KEPT_KEYS if info.get(key)}
    state["kept"] = {path: row for path, row in kept.items() if row}
    state["clones"] = clones_state
    state["watching"] = len(present)
    if missing:
        state["off_reason"] = missing
    else:
        state.pop("off_reason", None)
    _write_state(env, state)
    return state


def _dirty_signature(clone: str) -> tuple:
    root = Path(clone) / "notes"
    if not root.exists():
        return ()
    out = []
    for path in sorted(root.rglob("*")):
        try:
            stat = path.lstat()
        except OSError:
            continue
        out.append((str(path.relative_to(root)), stat.st_mtime_ns, stat.st_size,
                    path.is_dir()))
    return tuple(out)


def _settled_paths(present, first_seen: dict[str, float],
                   last_change: dict[str, float], signatures: dict[str, tuple],
                   now: float) -> set[str]:
    ready = set()
    dirty_paths = set()
    for item in present:
        path = os.path.realpath(item.path)
        dirty = _dirty_notes(item.path)
        if dirty is None:
            dirty_paths.add(path)  # not known: what was seen of it before stands
            continue
        if not dirty:
            continue
        dirty_paths.add(path)
        signature = _dirty_signature(item.path)
        first_seen.setdefault(path, now)
        if signatures.get(path) != signature:
            signatures[path] = signature
            last_change[path] = now
        if (now - last_change.get(path, now) >= SETTLE_S
                or now - first_seen[path] >= SETTLE_MAX_S):
            ready.add(path)
    for path in set(first_seen) - dirty_paths:
        first_seen.pop(path, None)
        last_change.pop(path, None)
        signatures.pop(path, None)
    return ready


def _stop_pass(env, starter: str) -> None:
    """The last pass: every clone committed and every waiting push tried once, ended
    after `STOP_PASS_TIMEOUT_S` where the system has an alarm."""
    def expired(*_):
        raise _StopPassExpired

    if hasattr(signal, "SIGALRM") and hasattr(signal, "setitimer"):
        previous = signal.signal(signal.SIGALRM, expired)
        signal.setitimer(signal.ITIMER_REAL, STOP_PASS_TIMEOUT_S)
        try:
            one_pass(env, starter=starter, last=True)
        except (Exception, _StopPassExpired):  # noqa: BLE001 -- shutdown keeps ending
            pass
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
        return
    try:
        one_pass(env, starter=starter, last=True)
    except Exception:  # noqa: BLE001 -- shutdown keeps ending
        pass


def run_loop(env=None, starter: str = "script") -> int:
    from moxi import files
    env = os.environ if env is None else env
    if env.get(session.REMOTE_ENV) != "true":
        print("moxi cloud watch: runs only inside a Claude Code cloud session", file=sys.stderr)
        return 1
    lock = lock_path(env)
    lock.parent.mkdir(parents=True, exist_ok=True)
    stop = {"flag": False}
    def _sig(*_):
        stop["flag"] = True
    for sig in (signal.SIGTERM, signal.SIGINT,
                getattr(signal, "SIGHUP", None)):
        if sig is None:
            continue
        try:
            signal.signal(sig, _sig)
        except (ValueError, OSError):
            pass
    def locked_loop() -> int:
        try:
            state = read_state(env)
            state["started_by"] = starter
            state["since"] = _now_stamp()
            _write_state(env, state)
            _write_pid(env)
            first_seen: dict[str, float] = {}
            last_change: dict[str, float] = {}
            signatures: dict[str, tuple] = {}
            while not stop["flag"]:
                try:
                    present = discover(env)
                    ready = _settled_paths(present, first_seen, last_change, signatures,
                                           time.monotonic())
                    one_pass(env, ready_paths=ready, starter=starter)
                    state = read_state(env)
                    state.pop("last_error", None)
                    _write_state(env, state)
                except Exception as exc:  # noqa: BLE001 -- a later pass retries
                    state = read_state(env)
                    state["last_error"] = f"{type(exc).__name__}: {exc}"
                    _write_state(env, state)
                for _ in range(5):
                    if stop["flag"]:
                        break
                    time.sleep(1)
            _stop_pass(env, starter)
            return 0
        finally:
            _clear_pid(env)

    try:
        with files.lock(lock, timeout_s=0):
            return locked_loop()
    except files.LockTimeout:
        return 0


def start_background(env=None, starter: str = "setup", cwd=None) -> bool:
    """Start the watcher detached (its own session) when none runs."""
    if watcher_running(env):
        return False
    argv = [sys.executable, "-P", "-m", "moxi", "cloud", "watch", "--run", "--starter",
            starter]
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True,
                         cwd=cwd or os.getcwd(), env=dict(os.environ if env is None else env))
    except OSError:
        return False
    return True


def wait_for_watcher(env=None, timeout_s: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if watcher_running(env):
            return True
        time.sleep(0.05)
    return watcher_running(env)


def run_once(env=None, cwd=None, *, starter: str = "watch") -> bool:
    from moxi import files

    lock = lock_path(env)
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        with files.lock(lock, timeout_s=0):
            one_pass(env, cwd, starter=starter)
    except (RuntimeError, files.LockTimeout):
        return False
    return True


def stop_watcher(env=None, timeout_s: float = 30) -> bool:
    pid_file = _state_dir(env) / PID_FILE
    try:
        data = json.loads(pid_file.read_text(encoding="utf-8"))
        pid = int(data["pid"])
        started = float(data["started"])
    except (KeyError, OSError, TypeError, ValueError):
        return False
    from moxi import proc
    if not proc.alive(proc.ProcId(pid, started)):
        return False
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if not watcher_running(env):
            return True
        time.sleep(0.2)
    return not watcher_running(env)


def _moment(value) -> str:
    from moxi import times
    return times.moment(value) if value else "unknown"


def doctor_lines(env=None) -> list[str]:
    state = read_state(env)
    hook = read_hook(env)
    lines = []
    if state.get("off_reason"):
        lines.append(f"notes watcher: off ({state['off_reason']}); what you write under a notes clone stays in this session until a shell command, moxi cloud setup, moxi cloud notes or the next session start or resume where the hook fires starts it")
    elif watcher_running(env):
        clones = state.get("clones") or {}
        not_pushed = sum(int(v.get("not_pushed_count") or 0) + len(v.get("dirty") or []) for v in clones.values()) if isinstance(clones, dict) else 0
        lines.append(f"notes watcher: running since {_moment(state.get('since'))} (started by {state.get('started_by','unknown')}), watching {state.get('watching',0)} clones, {not_pushed} paths not pushed")
        if isinstance(clones, dict):
            for name, info in clones.items():
                if not isinstance(info, dict):
                    continue
                for held in info.get("held") or []:
                    lines.append(f"{name}: {held.get('path')} held ({held.get('rule')})")
                if info.get("push_error"):
                    since = info.get("push_error_since")
                    stale = False
                    if since:
                        try:
                            at = datetime.datetime.fromisoformat(since.replace("Z", "+00:00"))
                            stale = ((datetime.datetime.now(datetime.UTC) - at).total_seconds()
                                     >= PUSH_WARN_S)
                        except (TypeError, ValueError):
                            pass
                    if stale:
                        lines.append(f"{name}: push refused for more than five minutes: "
                                     f"{info['push_error']}")
                    else:
                        lines.append(f"{name}: push refused: {info['push_error']}")
                if info.get("reason"):
                    lines.append(f"{name}: {info['reason']}")
    else:
        lines.append("notes watcher: off (not running); what you write under a notes clone stays in this session until a shell command, moxi cloud setup, moxi cloud notes or the next session start or resume where the hook fires starts it")
    if hook.get("on"):
        if hook.get("last"):
            lines.append(f"session-start hook: on (last fired {_moment(hook['last'])}, {hook.get('source','')})")
        else:
            lines.append("session-start hook: on (never fired in this VM)")
    else:
        lines.append(f"session-start hook: off ({hook.get('reason','turns not installed')})")
    return lines


def read_hook(env=None) -> dict:
    try:
        data = json.loads((_state_dir(env) / HOOK_FILE).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    # determine on/off from turns availability
    from moxi import modules
    if not modules.available("turns"):
        return {"on": False, "reason": "turns not installed"}
    loaded = modules.load("turns", interface=2)
    if not loaded.ok:
        return {"on": False, "reason": f"turns can't be loaded: {loaded.reason}"}
    if not any(entry.name == "cloud"
               for entry in modules.extensions("moxi.turns.listeners")):
        return {"on": False, "reason": "cloud's turns listener is not registered"}
    try:
        loaded.api.launch_additions("claude", cwd=os.getcwd(), env=os.environ)
    except Exception as exc:  # noqa: BLE001 -- the hook line reports the check
        return {"on": False, "reason": f"turns' Claude plugin can't be loaded: {exc}"}
    return {"on": True}


def record_hook(env=None, source: str = "") -> None:
    data = read_hook(env)
    data.update({"on": True, "last": _now_stamp()})
    if source:
        data["source"] = source
    try:
        path = _state_dir(env) / HOOK_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        from moxi import files
        files.atomic_write(path, json.dumps(data).encode("utf-8"))
    except OSError:
        pass


__all__ = ["BRANCH_PREFIX", "HOOK_FILE", "LOCK_FILE", "PID_FILE", "SPEC_PREFIX",
           "STATE_FILE", "doctor_lines", "one_pass", "prepare", "read_hook",
           "read_state", "record_hook", "run_loop", "run_once", "start_background",
           "state_path", "stop_watcher", "wait_for_watcher", "watcher_running"]
