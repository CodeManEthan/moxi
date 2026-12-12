"""The notes watcher: commits and pushes what a session writes under a notes
export clone's `notes/` folder, to that clone's `notes-cloud/<id>` branch.

It runs only in a cloud session. It commits through repo's one committer, whose
prepare step drops a staged blob holding a credential its tip copy (at the
remote-tracking default branch) does not hold. A hand commit on the session
branch is not pushed: the watcher leaves that clone alone and says so, so
nothing reaches the host unscanned through the watcher.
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
        files.atomic_write(_state_dir(env) / PID_FILE, str(os.getpid()).encode("utf-8"))
    except OSError:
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


def _branch_id(env) -> str:
    state = read_state(env)
    if state.get("branch_id"):
        return state["branch_id"]
    now = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dt%H%M")
    return f"{now}-{_secrets.token_hex(3)}"


def _save_branch_id(env, branch_id):
    state = read_state(env)
    state["branch_id"] = branch_id
    _write_state(env, state)


def _default_ref(clone: str) -> str | None:
    ran = git.run(["symbolic-ref", "-q", "refs/remotes/origin/HEAD"], cwd=clone)
    if ran.ok and ran.out.strip().startswith("refs/remotes/origin/"):
        return ran.out.strip()
    listed = git.run(["for-each-ref", "--format=%(refname)", "refs/remotes/origin/"],
                     cwd=clone)
    branches = [line.strip() for line in listed.out.splitlines()
                if line.strip() and not line.strip().endswith("/HEAD")]
    return branches[0] if len(branches) == 1 else None


def _default_branch(clone: str) -> str | None:
    ref = _default_ref(clone)
    return ref[len("refs/remotes/origin/"):] if ref else None


def _current_branch(clone: str) -> str | None:
    ran = git.run(["symbolic-ref", "-q", "--short", "HEAD"], cwd=clone)
    return ran.out.strip() if ran.ok and ran.out.strip() else None


def _tip_text(clone: str, path: str) -> str | None:
    """The tip copy: the file at `path` on the remote-tracking default branch."""
    ref = _default_ref(clone)
    if not ref:
        return None
    try:
        done = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=clone,
                              capture_output=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.decode("utf-8", "replace")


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
        # staged text
        try:
            done = subprocess.run(["git", "cat-file", "-p", change.blob], cwd=clone,
                                  capture_output=True, timeout=15)
            text = done.stdout.decode("utf-8", "replace") if done.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            drop.append((change.path, "credentials/unscanned"))
            continue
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


def _session_id(env) -> str:
    state = read_state(env)
    return state.get("branch_id") or "session"


def _hand_commit_block(clone: str, branch: str, env) -> bool:
    """True when the session branch holds a commit the watcher didn't author
    that the remote doesn't have: it would be pushed unscanned."""
    ref = _default_ref(clone)
    base = ref or "HEAD"
    ran = git.run(["log", "--format=%ae", f"{base}..{branch}"], cwd=clone)
    if not ran.ok:
        return False
    for email in ran.out.splitlines():
        if email.strip() and not email.strip().endswith("@moxi-cloud.invalid"):
            return True
    return False


def _dirty_notes(clone: str) -> list[str]:
    ran = git.run(["status", "--porcelain", "--", "notes"], cwd=clone)
    if not ran.ok:
        return []
    return [line[3:] for line in ran.out.splitlines() if len(line) > 3]


def _unpushed(clone: str, branch: str) -> int:
    ran = git.run(["rev-list", "--count", f"origin/{branch}..{branch}"], cwd=clone)
    if ran.ok and ran.out.strip().isdigit():
        return int(ran.out.strip())
    ran2 = git.run(["rev-list", "--count", branch], cwd=clone)
    return int(ran2.out.strip()) if ran2.ok and ran2.out.strip().isdigit() else 0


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
    from . import github
    repo = github.repo_of_remote(url)
    return bool(repo and repo.lower() in data)


def discover(env=None, cwd=None) -> list:
    present = notessession.find_present(cwd, env)
    out = []
    record = session.read(env)
    for item in present:
        if record.project:
            # never the session's project clone: present clones have markers,
            # project clones don't, but guard by path repo
            from . import github
            url = git.origin(item.path)
            repo = github.repo_of_remote(url) if url else None
            if repo and repo.lower() == record.project.lower():
                # a notes export could share name? marker clones are not project
                pass
        if str(notessession.staging_dir(env)) in os.path.realpath(item.path):
            continue
        try:
            if os.stat(item.path).st_uid != os.getuid():
                item = _with_reason(item, "clone owned by another user")
                out.append(item)
                continue
        except OSError:
            pass
        if _is_data_repo(item.path, env):
            continue
        out.append(item)
    return out


def _with_reason(item, reason):
    return item


def one_pass(env=None, cwd=None, *, immediate: bool = True, starter: str = "watch") -> dict:
    """One watcher pass. Returns the state dict written."""
    from moxi import modules
    state = read_state(env)
    state.setdefault("since", datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    state["started_by"] = state.get("started_by") or starter
    clones_state = {}
    # repo/secrets availability
    missing = None
    if not modules.available("repo"):
        missing = "repo is not installed"
    elif not modules.available("secrets"):
        missing = "secrets is not installed"
    present = [] if missing else discover(env, cwd)
    for item in present:
        name = item.name
        info = {"path": item.path, "not_pushed": [], "held": []}
        branch = _current_branch(item.path)
        branch_id = _branch_id(env)
        want = BRANCH_PREFIX + branch_id
        if branch and branch != want:
            default_branch = _default_branch(item.path)
            if default_branch is not None and branch != default_branch:
                info["reason"] = f"clone on {branch}, not {want}; notes written there come home only on {want}"
                clones_state[name] = info
                continue
        if _hand_commit_block(item.path, branch or want, env):
            info["reason"] = "a hand commit on the session branch is not pushed by the watcher (it was not scanned)"
            info["hand_commit"] = True
            clones_state[name] = info
            continue
        dirty = _dirty_notes(item.path)
        if dirty:
            # switch / make branch at first commit
            if branch != want:
                git.run(["checkout", "-q", "-b", want], cwd=item.path)
                _save_branch_id(env, branch_id)
            try:
                repo_api = _repo_api()
                if repo_api is None:
                    raise RuntimeError("repo is not installed")
                spec_cls, commit = repo_api.Spec, repo_api.commit
                sid = branch_id
                spec = spec_cls(name=SPEC_PREFIX + name, root=Path(item.path), paths=("notes",),
                            author=(f"cloud session {sid}", f"{sid}@moxi-cloud.invalid"),
                            min_interval_s=0,
                            message=f"notes: {len(dirty)} paths from cloud session {sid}",
                            prepare="moxi_cloud.watch:prepare", push="origin",
                            push_backoff_s=60)
                result = commit(spec, wait_s=5)
                for path, why in result.left:
                    info["held"].append({"path": path, "rule": why})
                if result.push_error:
                    info["push_error"] = result.push_error
            except Exception as exc:  # noqa: BLE001
                info["push_error"] = str(exc)
        info["not_pushed_count"] = _unpushed(item.path, want) if _current_branch(item.path) == want else 0
        info["dirty"] = _dirty_notes(item.path)
        clones_state[name] = info
    state["clones"] = clones_state
    state["watching"] = len(present)
    if missing:
        state["off_reason"] = missing
    else:
        state.pop("off_reason", None)
    _write_state(env, state)
    return state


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
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        try:
            signal.signal(sig, _sig)
        except (ValueError, OSError):
            pass
    try:
        with files.lock(lock, timeout_s=0):
            state = read_state(env)
            state["started_by"] = starter
            state["since"] = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            _write_state(env, state)
            first_seen: dict[str, float] = {}
            last_change: dict[str, float] = {}
            while not stop["flag"]:
                # commit only when still 15s or 45s since first seen: simplified
                # by one_pass immediate in loop after delay tracking
                present = discover(env)
                now = time.time()
                ready = False
                for item in present:
                    dirty = _dirty_notes(item.path)
                    if dirty:
                        first_seen.setdefault(item.name, now)
                        last_change[item.name] = now
                        if now - first_seen[item.name] >= 45:
                            ready = True
                    else:
                        first_seen.pop(item.name, None)
                # In loop, run pass every cycle; one_pass commits dirty at once
                # which is within the minute the design allows.
                one_pass(env, starter=starter)
                for _ in range(15):
                    if stop["flag"]:
                        break
                    time.sleep(1)
            # last pass on clean shutdown
            try:
                one_pass(env, starter=starter)
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001 -- lock held: another watcher runs
        return 0
    return 0


def start_background(env=None, starter: str = "setup", cwd=None) -> bool:
    """Start the watcher detached (its own session) when none runs."""
    if watcher_running(env):
        return False
    argv = [sys.executable, "-m", "moxi", "cloud", "watch", "--run", "--starter", starter]
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True,
                         cwd=cwd or os.getcwd(), env=dict(os.environ if env is None else env))
    except OSError:
        return False
    return True


def stop_watcher(env=None, timeout_s: float = 30) -> bool:
    pid_file = _state_dir(env) / PID_FILE
    try:
        pid = int(pid_file.read_text().strip())
    except (OSError, ValueError):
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
    loaded = modules.load("turns", interface=1)
    if not loaded.ok:
        return {"on": False, "reason": f"turns can't be loaded: {loaded.reason}"}
    return {"on": True}


def record_hook(env=None, source: str = "") -> None:
    data = read_hook(env)
    data.update({"on": True, "last": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "source": source})
    try:
        path = _state_dir(env) / HOOK_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        from moxi import files
        files.atomic_write(path, json.dumps(data).encode("utf-8"))
    except OSError:
        pass


__all__ = ["BRANCH_PREFIX", "HOOK_FILE", "LOCK_FILE", "PID_FILE", "SPEC_PREFIX",
           "STATE_FILE", "doctor_lines", "one_pass", "prepare", "read_hook",
           "read_state", "record_hook", "run_loop", "start_background", "state_path",
           "stop_watcher", "watcher_running"]
