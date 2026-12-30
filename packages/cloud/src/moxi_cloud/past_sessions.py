"""`moxi cloud past-sessions`: list the project's past sessions held in its sessions repo,
and pull the ones asked for whole, in a cloud session.

The project's `repos` row names the repo (`sessions_repo`), the project's folders on the
computer where the sessions ran (`sessions_folders`) and the limit in days
(`sessions_days`). The repo's layout is the README's: session files under project
folders, and at the top `sessions.jsonl`, one JSON object per main session. A session
is listed when its `folder` is one of the project's folders or inside one, and its last
line (`changed`) is younger than the limit, newest first.

**The command's own clone.** All git work happens in one clone of the repo in cloud's
state folder, made by this module and by nothing else; a clone of the repo anyone else
made is never read, changed or spoken of. Nothing in it is the user's, so after every
call that ends well, whatever cut the calls before it, the clone holds exactly the
pulled paths, each with the content of the newest commit fetched, and nothing else:

1. The clone is of depth 1, without contents and without a checkout, made under another
   name (`<clone>.new`) and renamed once git ended well; each git that reaches the
   remote has `git.REMOTE_TIMEOUT_S`, a checkout that fetches a part `PART_TIMEOUT_S`.
2. One lock of its own (`moxi.files.lock` on `<clone>.lock`) stands around all its git
   work, which runs one git at a time. A second run waits for it up to `LOCK_WAIT_S`,
   then says who holds it and exits 75.
3. Under the lock each call first ends every git an earlier run started that still
   lives (each git's pid and start time is written to `<clone>.gits` while it runs),
   then removes a left `<clone>.new` and every `*.lock` file in the clone's git folder.
   While such a git can't be ended, nothing is removed and the call refuses.
   On Windows, removal waits up to `GIT_STOP_WAIT_S` in all for files still in use.
4. Then every call, a list or a pull, runs the same four steps: fetch the remote's
   default branch (depth 1, without contents); set the sparse checkout (`--no-cone`,
   each path anchored with a leading `/`) to `sessions.jsonl` and the sessions pulled,
   less their `left_out` files; `git checkout --force` of the commit fetched; `git clean
   -fdx`. A pull then adds its sessions in parts of about `PART_BYTES` by the list's
   sizes, each part a sparse set, a checkout and a clean. A step that fails for another
   reason than the network, a refusal or its time limit has the clone removed, made
   again and the steps tried once more.
5. Every git gets `-c core.longpaths=true` on Windows, so a pulled file whose path passes
   Windows' limit of 260 characters is still fetched, checked out and cleaned; no git
   setting of the user's or the system's is changed. The clone is removed through each
   path's long form (`\\\\?\\` there), and a pull names every pulled file it can't then
   open, with the reason, instead of leaving it out silently.
   Before every checkout the clone's own `.git/info/attributes` holds `NO_CONVERSION`,
   which ranks above the repo's `.gitattributes` and every git setting, so a pulled file
   holds the commit's bytes whatever the line-end settings say (`core.autocrlf=true` is
   Git for Windows' default). A clone whose file didn't hold it yet has its work tree
   emptied first, so the checkout writes each file again.
6. When the remote refuses git, it prints `attach: <owner/name> (past sessions)` and,
   on the next line, that the repo is to be attached and not cloned, and the command
   run again; it exits 3.

Which sessions are pulled is kept in `<clone>.pulled.json`, written after each part
that ended well; a pulled session is kept whatever the newest list says of it, and
pulled again with each call. Pulling adds the folder above each pulled session's project
folder to sessions' `claude.archives`, keeping what is there, so `moxi sessions read`
finds it.
"""

from __future__ import annotations

import json
import ntpath
import os
import posixpath
import re
import shutil
import subprocess
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from . import git, repos, session
from .settings import MODULE

#: The list file at the top of a sessions repo.
LIST_FILE = "sessions.jsonl"
#: About how many bytes of sessions one part of a pull fetches.
PART_BYTES = 200 * 1000 * 1000
#: How long one part of a pull may take, its checkout's fetch included, in seconds.
PART_TIMEOUT_S = 300.0
#: How long a run waits for another run's lock, in seconds: the time of one part.
LOCK_WAIT_S = PART_TIMEOUT_S
#: How long to wait for a git to exit, or for cleanup to remove files it held, in seconds.
GIT_STOP_WAIT_S = 10.0
#: The exit code when the remote refuses git: attach the repo and run the command again.
REFUSED_EXIT = 3
#: The folder under cloud's state folder that holds the command's own clones.
STATE_DIR_NAME = "past-sessions"
#: Who `moxi config set` records as the setter of sessions' `claude.archives`.
BY = "moxi cloud past-sessions"
#: The archives key in sessions' config.
ARCHIVES_KEY = "claude.archives"
#: The address a sessions repo is fetched from, by its `owner/name`.
URL = "https://github.com/{repo}.git"
#: What every git of the command gets on Windows, where a path may pass 260 characters.
LONG_PATHS = ("-c", "core.longpaths=true")
#: The clone's own attributes: no line-end conversion, no ident, filter or encoding.
NO_CONVERSION = "* -text -ident -filter -working-tree-encoding\n"
#: The longest path Windows opens while long paths aren't switched on for programs.
WINDOWS_PATH_LIMIT = 260
#: The words of git's error text that say the remote refused it (git runs in the C
#: locale for these, so its words are English).
REFUSED_WORDS = ("could not read username", "authentication failed", "repository not found",
                 "terminal prompts disabled", "the requested url returned error: 401",
                 "the requested url returned error: 403",
                 "the requested url returned error: 404", "permission denied",
                 "access denied", "could not read from remote repository", "not found")
#: The words of git's error text that say the network failed.
NETWORK_WORDS = ("could not resolve host", "failed to connect", "connection timed out",
                 "connection refused", "network is unreachable", "operation timed out",
                 "connection reset", "unable to access", "early eof",
                 "the remote end hung up", "ssl", "tls")


class Refused(Exception):
    """The command can't go on; its text is the line to print, `code` the exit code."""

    def __init__(self, text: str, code: int = 1):
        super().__init__(text)
        self.code = code


class GitFailed(Exception):
    """A git step failed: `kind` is `refused`, `network`, `time` or `other`."""

    def __init__(self, step: str, kind: str, words: str):
        super().__init__(f"git {step}: {words}")
        self.step = step
        self.kind = kind
        self.words = words


@dataclass(frozen=True)
class Listed:
    """One row of `sessions.jsonl` that is a main session of the project's."""

    session: str
    path: str
    folder: str  # noqa: MX3 -- the list file's field, the folder a session started in
    started: str
    changed: str
    changed_s: float
    size_bytes: int
    name: str | None = None
    left_out: tuple[str, ...] = ()

    def as_json(self) -> dict:
        return {"session": self.session, "path": self.path, "folder": self.folder,
                "started": self.started, "changed": self.changed,
                "size_bytes": self.size_bytes, "name": self.name,
                "left_out": list(self.left_out)}


@dataclass(frozen=True)
class Pulled:
    """A session in the clone: its id, its file in the repo and the files left out."""

    session: str
    path: str
    left_out: tuple[str, ...] = ()


@dataclass
class Found:
    """What a call found: the project, its row's settings, the listed sessions."""

    project: str
    repo: str
    project_dirs: tuple[str, ...]
    days: int
    clone: Path
    sessions: list[Listed] = field(default_factory=list)
    pulled: list[Pulled] = field(default_factory=list)


# -- the project's folders -------------------------------------------------------------

def _form(path: str):
    """The path module of `path`'s own system, `ntpath` for a Windows path (a drive path
    or a UNC path), `posixpath` for an absolute Linux or macOS path; None for any other."""
    if re.match(r"^[A-Za-z]:[\\/]", path) or re.match(r"^[\\/]{2}[^\\/]", path):
        return ntpath
    if path.startswith("/"):
        return posixpath
    return None


def is_absolute(path: str) -> bool:
    """Whether `path` is an absolute path of Linux, macOS or Windows."""
    return _form(path) is not None


def inside(path_dir: str, project_dirs: Iterable[str]) -> bool:
    """Whether `path_dir` is one of `project_dirs` or inside one, each compared as a path of its
    own system (Windows paths without case, `/` and `\\` alike), whatever system this
    is. A folder that only begins with the same letters is not inside."""
    form = _form(path_dir)
    if form is None:
        return False
    here = _norm(form, path_dir)
    for top in project_dirs:
        if _form(top) is not form:
            continue
        top = _norm(form, top)
        prefix = top if top.endswith(form.sep) else top + form.sep
        if here == top or here.startswith(prefix):
            return True
    return False


def _norm(form, path: str) -> str:
    return form.normcase(form.normpath(path))


# -- the list file ---------------------------------------------------------------------

def _epoch(text) -> float | None:
    from datetime import datetime

    if not isinstance(text, str) or not text:
        return None
    try:
        at = datetime.fromisoformat(text.replace("Z", "+00:00") if text.endswith("Z")
                                    else text)
    except ValueError:
        return None
    if at.tzinfo is None:
        return None
    return at.timestamp()


def read_list(text: str) -> list[Listed]:
    """Every main session `text`, a `sessions.jsonl`, holds in a usable row: a `session`,
    a `path` ending `.jsonl`, a `folder`, a `changed` time with a zone and a whole
    `size_bytes`. A line that isn't such a row is passed over."""
    out = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        sid, rel, start_dir = row.get("session"), row.get("path"), row.get("folder")
        size = row.get("size_bytes")
        changed_s = _epoch(row.get("changed"))
        if (not isinstance(sid, str) or not sid or not _safe_path(rel)
                or not rel.endswith(".jsonl") or not isinstance(start_dir, str)
                or changed_s is None or isinstance(size, bool) or not isinstance(size, int)):
            continue
        left = row.get("left_out") or []
        left_out = tuple(p for p in left if _safe_path(p)) if isinstance(left, list) else ()
        name = row.get("name")
        out.append(Listed(sid, rel, start_dir, row.get("started") if isinstance(
            row.get("started"), str) else "", row["changed"], changed_s, size,
            name if isinstance(name, str) else None, left_out))
    return out


def _safe_path(rel) -> bool:
    """Whether `rel` is a `/`-separated path inside the repo."""
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel:
        return False
    if any(ord(ch) < 0x20 for ch in rel):
        return False
    return all(part not in ("", ".", "..") for part in rel.split("/"))


def project_sessions(rows: Iterable[Listed], project_dirs: Iterable[str], days: int, *,
                     now: float) -> list[Listed]:
    """The rows of the project's folders whose last line is younger than `days`, newest
    first."""
    project_dirs = tuple(project_dirs)
    since = now - days * 86400
    out = [r for r in rows if r.changed_s > since and inside(r.folder, project_dirs)]
    return sorted(out, key=lambda r: (-r.changed_s, r.session))


# -- git -------------------------------------------------------------------------------

def clone_dir(repo: str, env: Mapping[str, str] | None = None) -> Path:
    """The command's own clone of `repo` in cloud's state folder."""
    from moxi.paths import Layout

    owner, _, name = repo.lower().partition("/")
    return Layout(MODULE).state_dir(env) / STATE_DIR_NAME / f"{owner}--{name}"


def remote_url(repo: str) -> str:
    """The address `repo` is fetched from."""
    return URL.format(repo=repo)


def _side(clone: Path, suffix: str) -> Path:
    return clone.with_name(clone.name + suffix)


def _git_env() -> dict[str, str]:
    from moxi import git as core_git

    return core_git.env(extra_env={"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0",
                                   "LC_ALL": "C", "LANGUAGE": "C"})


def _record_git(gits_file: Path, started) -> None:
    from moxi import files

    files.atomic_write(gits_file, json.dumps({"pid": started.pid,
                                              "started": started.started}))


def git_argv(clone: Path, args: Sequence[str], *, step: str,
             cwd: Path | None = None) -> list[str]:
    """The command line of one git for the clone `clone`, run in `cwd` (the clone when
    None); `GitFailed` when no git is on PATH."""
    from moxi import git as core_git

    program = core_git.find()
    if program is None:
        raise GitFailed(step, "other", "git is not on PATH")
    return [program, *(LONG_PATHS if _windows() else ()), "-C",
            os.fspath(cwd if cwd is not None else clone), *args]


def _windows() -> bool:
    return os.name == "nt"


def long_form(path: str | os.PathLike) -> str:
    """`path` as Windows opens it whatever its length: absolute and with the `\\\\?\\`
    prefix (`\\\\?\\UNC\\` for a share). Elsewhere `path` as it is."""
    text = os.fspath(path)
    if not _windows() or text.startswith("\\\\?\\"):
        return text
    text = ntpath.abspath(text)
    if text.startswith("\\\\"):
        return "\\\\?\\UNC\\" + text[2:]
    return "\\\\?\\" + text


def run_git(clone: Path, args: Sequence[str], *, step: str, timeout_s: float,
            stdin_data: bytes | None = None, cwd: Path | None = None) -> str:
    """Run one git for the clone `clone`, its pid written to `<clone>.gits` while it runs;
    its output, or `GitFailed`."""
    from moxi import proc

    argv = git_argv(clone, args, step=step, cwd=cwd)
    gits_file = _side(clone, ".gits")
    try:
        done = proc.run(argv, timeout_s=timeout_s, stdin_data=stdin_data, env=_git_env(),
                        no_window=True, on_start=lambda p: _record_git(gits_file, p))
    except subprocess.TimeoutExpired:
        raise GitFailed(step, "time", f"took longer than {timeout_s:g} s") from None
    except OSError as exc:
        raise GitFailed(step, "other", f"can't be run ({exc.strerror or exc})") from None
    finally:
        gits_file.unlink(missing_ok=True)
    err = (done.stderr or b"").decode("utf-8", "replace")
    if done.returncode != 0:
        words = " ".join(err.split()) or f"exited {done.returncode}"
        raise GitFailed(step, _kind(step, err), words)
    return (done.stdout or b"").decode("utf-8", "replace")


def _kind(step: str, err: str) -> str:
    """What a failed git's English error text says: `refused` when a clone or a fetch was
    refused, `network` when the network failed, else `other`."""
    low = err.lower()
    if step in ("clone", "fetch") and any(w in low for w in REFUSED_WORDS):
        return "refused"
    if any(w in low for w in NETWORK_WORDS):
        return "network"
    return "other"


def end_left_gits(clone: Path) -> None:
    """End the git an earlier run started for `clone` that still lives; `Refused` while
    it can't be ended."""
    from moxi import proc

    gits_file = _side(clone, ".gits")
    try:
        recorded = json.loads(gits_file.read_text(encoding="utf-8"))
        left = proc.ProcId(int(recorded["pid"]), float(recorded["started"]))
    except FileNotFoundError:
        return
    except (OSError, ValueError, KeyError, TypeError):
        gits_file.unlink(missing_ok=True)
        return
    if proc.alive(left):
        proc.end_tree(left)
        deadline = time.monotonic() + GIT_STOP_WAIT_S
        while proc.alive(left) and time.monotonic() < deadline:
            time.sleep(0.05)
        if proc.alive(left):
            raise Refused(f"a git an earlier run started (pid {left.pid}) still runs and "
                          "can't be ended; run the command again once it has ended")
    gits_file.unlink(missing_ok=True)


def clear_left(clone: Path) -> None:
    """Remove what a cut run left: the folder of an unfinished clone, and every `*.lock`
    file in the clone's git folder. Once the earlier git has ended, share one deadline
    across all these removals for files it still holds open."""
    end_left_gits(clone)
    deadline = time.monotonic() + GIT_STOP_WAIT_S
    _clear_clone_dir(_side(clone, ".new"), deadline=deadline)
    git_dir = long_form(clone / ".git")
    for top, _dirs, names in os.walk(git_dir):
        for name in names:
            if name.endswith(".lock"):
                _clear_path(Path(top, name), Path.unlink, deadline=deadline)


def _file_in_use(exc: BaseException) -> bool:
    # Windows sharing and lock violations have distinct error numbers from access denied.
    return getattr(exc, "winerror", None) in (32, 33)


def _clear_path(path: Path, remove: Callable[[Path], None], *, deadline: float) -> None:
    while True:
        try:
            remove(path)
            return
        except FileNotFoundError:
            if os.path.lexists(long_form(path)):
                raise
            return
        except PermissionError as exc:
            if not _file_in_use(exc):
                raise
            left_s = deadline - time.monotonic()
            if left_s <= 0:
                raise Refused(f"can't remove {exc.filename or path} because it is still in use; "
                              "run the command again once it is free") from None
        time.sleep(min(0.05, left_s))


def _clear_clone_dir(path: Path, *, deadline: float) -> None:
    if os.path.lexists(long_form(path)):
        _clear_path(path, _remove, deadline=deadline)


def _remove(path: Path) -> None:
    def again(func, target, exc):
        if _file_in_use(exc):
            raise exc
        os.chmod(target, 0o700)
        func(target)

    if path.is_symlink() or path.is_file():
        path.unlink()
        return
    shutil.rmtree(long_form(path), onexc=again)


def make_clone(clone: Path, repo: str) -> None:
    """Make the clone under another name and rename it once git ended well."""
    new = _side(clone, ".new")
    clone.parent.mkdir(parents=True, exist_ok=True)
    run_git(clone, ["clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout",
                    remote_url(repo), os.fspath(new)],
            step="clone", timeout_s=git.REMOTE_TIMEOUT_S, cwd=clone.parent)
    from moxi import files

    files.replace(new, clone)


def _pattern(rel: str) -> str:
    """`rel` as a sparse-checkout pattern that names that path alone."""
    escaped = re.sub(r"([\\*?\[\]!# ])", r"\\\1", rel)
    return "/" + escaped


def patterns(pulled: Iterable[Pulled]) -> str:
    """The sparse checkout's patterns: the list file, each pulled session's file and
    folder, less their left-out files."""
    lines = [_pattern(LIST_FILE)]
    out_lines = []
    for item in pulled:
        lines.append(_pattern(item.path))
        lines.append(_pattern(item.path[:-len(".jsonl")]) + "/")
        out_lines += ["!" + _pattern(p) for p in item.left_out]
    return "".join(f"{line}\n" for line in [*lines, *out_lines])


def fetch(clone: Path) -> str:
    """Fetch the default branch, depth 1 and without contents; the commit fetched."""
    run_git(clone, ["fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", "HEAD"],
            step="fetch", timeout_s=git.REMOTE_TIMEOUT_S)
    return run_git(clone, ["rev-parse", "--verify", "FETCH_HEAD^{commit}"], step="fetch",
                   timeout_s=git.LOCAL_TIMEOUT_S).strip()


def hold_bytes(clone: Path) -> None:
    """Have git leave every file of the clone as the commit holds it: write
    `NO_CONVERSION` into the clone's `.git/info/attributes`. When the file didn't hold it
    yet, first empty the work tree, so the next checkout writes each file again and none
    keeps the line ends an earlier checkout gave it."""
    from moxi import files

    attributes = Path(long_form(clone / ".git" / "info" / "attributes"))
    try:
        if attributes.read_bytes() == NO_CONVERSION.encode("ascii"):
            return
    except OSError:
        pass
    for entry in Path(long_form(clone)).iterdir():
        if entry.name != ".git":
            _remove(entry)
    files.atomic_write(attributes, NO_CONVERSION)


def place(clone: Path, commit: str, pulled: Iterable[Pulled]) -> None:
    """Set the sparse checkout to `pulled`, check `commit` out with force, and clean;
    each file with the commit's bytes."""
    hold_bytes(clone)
    run_git(clone, ["sparse-checkout", "set", "--no-cone", "--stdin"], step="sparse-checkout",
            timeout_s=PART_TIMEOUT_S, stdin_data=patterns(pulled).encode("utf-8"))
    run_git(clone, ["checkout", "-q", "--force", "--detach", commit], step="checkout",
            timeout_s=PART_TIMEOUT_S)
    run_git(clone, ["clean", "-fdxq"], step="clean", timeout_s=git.LOCAL_TIMEOUT_S)


def refresh(clone: Path, repo: str, pulled: list[Pulled]) -> str:
    """Bring the clone to the newest commit with `pulled` checked out: make it when
    missing, run the four steps, and once more from a new clone when a step failed for
    another reason than the network, a refusal or its time limit. The commit."""
    for attempt in (1, 2):
        try:
            if not (clone / ".git").is_dir():
                _clear_clone_dir(clone, deadline=time.monotonic() + GIT_STOP_WAIT_S)
                make_clone(clone, repo)
            commit = fetch(clone)
            place(clone, commit, pulled)
            return commit
        except GitFailed as exc:
            if exc.kind != "other" or attempt == 2:
                raise
            deadline = time.monotonic() + GIT_STOP_WAIT_S
            _clear_clone_dir(_side(clone, ".new"), deadline=deadline)
            _clear_clone_dir(clone, deadline=deadline)
    raise AssertionError("unreachable")


# -- what is pulled --------------------------------------------------------------------

def read_pulled(clone: Path) -> list[Pulled]:
    """The sessions pulled into `clone`, as `<clone>.pulled.json` holds them."""
    try:
        data = json.loads(_side(clone, ".pulled.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for item in data if isinstance(data, list) else []:
        if (isinstance(item, dict) and isinstance(item.get("session"), str)
                and _safe_path(item.get("path"))):
            left = item.get("left_out") or []
            out.append(Pulled(item["session"], item["path"],
                              tuple(p for p in left if _safe_path(p))
                              if isinstance(left, list) else ()))
    return out


def write_pulled(clone: Path, pulled: Iterable[Pulled]) -> None:
    from moxi import files

    files.atomic_write(_side(clone, ".pulled.json"), json.dumps(
        [{"session": p.session, "path": p.path, "left_out": list(p.left_out)}
         for p in pulled], indent=1))


def _as_pulled(row: Listed) -> Pulled:
    return Pulled(row.session, row.path, row.left_out)


def _merge(pulled: list[Pulled], listed: Iterable[Listed]) -> list[Pulled]:
    """`pulled`, each taking the newest list's row for its session where it has one."""
    by_id = {r.session: r for r in listed}
    return [_as_pulled(by_id[p.session]) if p.session in by_id else p for p in pulled]


# -- a call ----------------------------------------------------------------------------

def _find_project(env: Mapping[str, str], cwd: str) -> str:
    known = session.read(env).project
    if known:
        return known
    from moxi.paths import home

    from . import clones, settings, setup

    found, _skipped = clones.find(clones.roots(cwd, home(env)))
    project = setup.work_out_project(found, settings.read(env), repos.rows(env), env)
    if project.repo is None:
        raise Refused(f"this session's project isn't known ({project.why}); run moxi cloud "
                      "setup first")
    return project.repo


def _row(env: Mapping[str, str], cwd: str) -> tuple[str, repos.Row]:
    from moxi.config import ConfigError

    try:
        project = _find_project(env, cwd)
        row = repos.find(project, env)
    except (ConfigError, OSError, ValueError) as exc:
        raise Refused(f"cloud's config in this session can't be read: {exc}") from None
    if row is None or not row.sessions_repo:
        raise Refused(f"the repos row for {project} sets no sessions_repo")
    if row.problem:
        raise Refused(f"the repos row for {project} {row.problem}")
    if not row.sessions_folders:
        raise Refused(f"the repos row for {project} sets no sessions_folders, the "
                      "project's folders on the computer where its sessions ran")
    return project, row


def _attach_lines(repo: str) -> list[str]:
    return [f"attach: {repo} (past sessions)",
            f"{repo} is only to be attached, not cloned, whatever the attach tool "
            "answers; run this same command again once it is attached"]


def _locked(found: Found, work: Callable[[], object]):
    from moxi import files

    lock_file = _side(found.clone, ".lock")
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        with files.lock(lock_file, timeout_s=LOCK_WAIT_S):
            clear_left(found.clone)
            return work()
    except files.LockTimeout as exc:
        who = f"pid {exc.holder}" if exc.holder else "another process"
        raise Refused(f"another moxi cloud past-sessions ({who}) is working on "
                      f"{found.repo}'s sessions; run the command again once it has ended",
                      code=exc.exit_code) from None
    except GitFailed as exc:
        if exc.kind == "refused":
            raise Refused("\n".join(_attach_lines(found.repo)), code=REFUSED_EXIT) from None
        if exc.kind == "network":
            raise Refused(f"{found.repo} can't be reached ({exc}); run the command again "
                          "later") from None
        raise Refused(f"{found.repo}'s sessions can't be fetched ({exc})") from None


def _read_listed(found: Found, *, now: float) -> list[Listed]:
    """Read the clone's list file into `found.sessions`; every usable row of it."""
    try:
        text = (found.clone / LIST_FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise Refused(f"{found.repo} holds no {LIST_FILE} at its top; the README of "
                      "moxi-cloud gives the layout") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"{found.repo}'s {LIST_FILE} can't be read: {exc}") from None
    rows = read_list(text)
    found.sessions = project_sessions(rows, found.project_dirs, found.days, now=now)
    return rows


def list_sessions(env: Mapping[str, str] | None = None, *, cwd: str | None = None,
                  now: float | None = None) -> Found:
    """Bring the clone to the newest state and list the project's sessions within the
    limit; `Refused` when the command can't."""
    env = os.environ if env is None else env
    found = _start(env, cwd)
    now = time.time() if now is None else now

    def work():
        pulled = read_pulled(found.clone)
        refresh(found.clone, found.repo, pulled)
        everything = _read_listed(found, now=now)
        merged = _merge(pulled, everything)
        if merged != pulled:
            place(found.clone, _head(found.clone), merged)
            write_pulled(found.clone, merged)
        found.pulled = merged

    _locked(found, work)
    return found


@dataclass
class Pull:
    """What a pull did: the sessions it asked for, each part's line, the archive folders
    sessions reads them from, the line that says why those weren't set, if any, and each
    pulled file that can't be opened here with its reason."""

    found: Found
    asked: list[Listed] = field(default_factory=list)
    parts: list[str] = field(default_factory=list)
    archives: list[str] = field(default_factory=list)
    archives_why: str = ""
    unopened: list[tuple[str, str]] = field(default_factory=list)


def resolve(asked: Sequence[str], rows: Sequence[Listed], listed: Sequence[Listed],
            *, project_dirs: Sequence[str], days: int) -> list[Listed]:
    """The listed rows `asked` names, each an id or a start of one that fits only one
    row of the list file, in the order asked and each once; `Refused` with every reason
    when one fits none, fits two, belongs to another project or is older than the
    limit."""
    from moxi import times

    allowed = {r.session for r in listed}
    out: list[Listed] = []
    why = []
    for text in asked:
        exact = [r for r in rows if r.session == text]
        fits = exact or [r for r in rows if r.session.startswith(text)]
        if not text or not fits:
            why.append(f"{text or 'an empty id'} is no session in the repo's list")
        elif len({r.session for r in fits}) > 1:
            why.append(f"{text} is the start of more than one session: "
                       + ", ".join(sorted({r.session for r in fits})))
        elif fits[0].session not in allowed:
            row = fits[0]
            if not inside(row.folder, project_dirs):
                why.append(f"{row.session} is another project's: it was started outside "
                           "this project's sessions_folders")
            else:
                why.append(f"{row.session} is older than the limit of {days} days (its last "
                           f"line is from {times.moment(row.changed)}); sessions_days in "
                           "the project's repos row sets the limit")
        elif fits[0].session not in {r.session for r in out}:
            out.append(next(r for r in listed if r.session == fits[0].session))
    if why:
        raise Refused("; ".join(why))
    return out


def parts_of(rows: Sequence[Listed], part_bytes: int) -> list[list[Listed]]:
    """`rows` in parts of about `part_bytes` by their sizes, in order; a session larger
    than a part is a part alone."""
    out: list[list[Listed]] = []
    size = 0
    for row in rows:
        if out and size + row.size_bytes <= part_bytes:
            out[-1].append(row)
            size += row.size_bytes
        else:
            out.append([row])
            size = row.size_bytes
    return out


def archive_dirs(clone: Path, pulled: Iterable[Pulled]) -> list[str]:
    """The folders above the project folders of `pulled`, each once, in order."""
    out = []
    for item in pulled:
        parts = item.path.split("/")[:-2]
        path = os.fspath(clone.joinpath(*parts)) if parts else os.fspath(clone)
        if path not in out:
            out.append(path)
    return out


def _why_unopened(path: str, exc: OSError) -> str:
    why = exc.strerror or str(exc)
    if _windows() and len(path) >= WINDOWS_PATH_LIMIT:
        why += (f"; its path has {len(path)} characters, and Windows opens one of "
                f"{WINDOWS_PATH_LIMIT} or more only with long paths switched on")
    return why


def unopened(clone: Path, rows: Iterable[Listed]) -> list[tuple[str, str]]:
    """Each file of `rows`' sessions in the clone that can't be opened by its path as
    `moxi sessions read` opens it, with the reason, in order."""
    out: list[tuple[str, str]] = []

    def note(path: str, exc: OSError) -> None:
        out.append((path, _why_unopened(path, exc)))

    for row in rows:
        files_now = [os.fspath(clone.joinpath(*row.path.split("/")))]
        beside_dir = os.fspath(clone.joinpath(*row.path[:-len(".jsonl")].split("/")))
        walked = long_form(beside_dir)
        if os.path.isdir(walked):
            for top, _dirs, names in os.walk(walked, onerror=lambda e: note(
                    beside_dir + (e.filename or walked)[len(walked):], e)):
                files_now += [os.path.join(beside_dir + top[len(walked):], name)
                              for name in sorted(names)]
        for path in files_now:
            try:
                with open(path, "rb") as fh:
                    fh.read(1)
            except OSError as exc:
                note(path, exc)
    return out


def add_archives(paths: Sequence[str]) -> tuple[list[str], str]:
    """Add `paths` to sessions' `claude.archives`, keeping what is there; the folders it
    then holds, and the reason when it couldn't be set."""
    from moxi import config, modules

    found = modules.load("sessions")
    if not found.ok:
        return [], (f"sessions is {found.state} ({found.reason}), so moxi sessions read "
                    "can't open them; the setup script installs it")
    try:
        held_now = list(config.load("sessions", config.schema_for(found))[ARCHIVES_KEY])
        wanted = held_now + [p for p in paths if p not in held_now]
        if wanted != held_now:
            config.set_value("sessions", ARCHIVES_KEY, wanted, by=BY)
    except Exception as exc:  # noqa: BLE001 -- any failure is said, the pull stands
        return [], f"sessions' {ARCHIVES_KEY} can't be set: {exc}"
    return wanted, ""


def pull(asked: Sequence[str] = (), *, every: bool = False,
         env: Mapping[str, str] | None = None, cwd: str | None = None,
         now: float | None = None, say: Callable[[str], object] | None = None) -> Pull:
    """Bring the clone to the newest state, then pull the sessions `asked` names (with
    `every`, each listed one) whole in parts, each part's line said as it is done, and
    add their folders to sessions' archives. `Refused` when the command can't, an id
    refused naming why; nothing is pulled then."""
    env = os.environ if env is None else env
    found = _start(env, cwd)
    now = time.time() if now is None else now
    done = Pull(found)

    def work():
        pulled = read_pulled(found.clone)
        commit = refresh(found.clone, found.repo, pulled)
        rows = _read_listed(found, now=now)
        pulled = _merge(pulled, rows)
        done.asked = (list(found.sessions) if every
                      else resolve(asked, rows, found.sessions,
                                   project_dirs=found.project_dirs, days=found.days))
        have = {p.session for p in pulled}
        wanted = [r for r in done.asked if r.session not in have]
        parts = parts_of(wanted, PART_BYTES)
        if not parts:
            place(found.clone, commit, pulled)
            write_pulled(found.clone, pulled)
        for number, part in enumerate(parts, 1):
            pulled = pulled + [_as_pulled(r) for r in part]
            place(found.clone, commit, pulled)
            write_pulled(found.clone, pulled)
            line = (f"part {number} of {len(parts)}: done ({len(part)} "
                    f"{'session' if len(part) == 1 else 'sessions'}, "
                    f"{size_text(sum(r.size_bytes for r in part))})")
            done.parts.append(line)
            if say is not None:
                say(line)
        found.pulled = pulled
        done.unopened = unopened(found.clone, done.asked)

    _locked(found, work)
    done.archives, done.archives_why = add_archives(archive_dirs(found.clone, found.pulled))
    return done


def pull_lines(done: Pull) -> list[str]:
    """The lines a pull prints after its parts' lines."""
    out = []
    for row in done.asked:
        out.append(f"moxi sessions read {row.session}")
        out += [f"left out of {row.session}: {p} (the repo holds it back)"
                for p in row.left_out]
    out += [f"can't be opened here: {path} ({why})" for path, why in done.unopened]
    if done.archives_why:
        out.append(f"archives: skipped ({done.archives_why})")
    if not done.asked:
        out.append(f"no session of {done.found.project} from the last {done.found.days} "
                   "days to pull")
    return out


def pull_json(done: Pull) -> dict:
    return {"project": done.found.project, "repo": done.found.repo,
            "days": done.found.days, "parts": done.parts,
            "pulled": [{"session": r.session, "path": r.path,
                        "read": f"moxi sessions read {r.session}",
                        "left_out": list(r.left_out)} for r in done.asked],
            "archives": done.archives, "archives_skipped": done.archives_why or None,
            "unopened": [{"path": path, "reason": why} for path, why in done.unopened]}


def _head(clone: Path) -> str:
    return run_git(clone, ["rev-parse", "--verify", "HEAD^{commit}"], step="rev-parse",
                   timeout_s=git.LOCAL_TIMEOUT_S).strip()


def _start(env: Mapping[str, str], cwd: str | None) -> Found:
    if env.get(session.REMOTE_ENV) != "true":
        raise Refused(f"runs only inside a Claude Code cloud session ({session.REMOTE_ENV} "
                      "is not true here)")
    project, row = _row(env, cwd or os.getcwd())
    return Found(project, row.sessions_repo, row.sessions_folders, repos.days(row),
                 clone_dir(row.sessions_repo, env))


def size_text(size_bytes: int) -> str:
    """`size_bytes` for a person: `812 KB`, `1.4 MB`, `3.1 GB`."""
    for unit, amount in (("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if size_bytes >= amount:
            value = size_bytes / amount
            return f"{value:.1f} {unit}" if value < 10 else f"{value:.0f} {unit}"
    return f"{size_bytes} B"


def list_lines(found: Found) -> list[str]:
    """The lines the plain call prints: one per session, then how many."""
    from moxi import times

    pulled = {p.session for p in found.pulled}
    out = []
    for row in found.sessions:
        mark = " (pulled)" if row.session in pulled else ""
        out.append(f"{times.moment(row.changed)}  started {times.moment(row.started)}  "
                   f"{size_text(row.size_bytes):>7}  {row.session}  "
                   f"{row.name or '-'}{mark}")
    count = len(found.sessions)
    out.append(f"{count} {'session' if count == 1 else 'sessions'} of {found.project} "
               f"from the last {found.days} days; pull one with moxi cloud past-sessions "
               "ID, or every one with --all")
    return out


def as_json(found: Found) -> dict:
    pulled = {p.session for p in found.pulled}
    return {"project": found.project, "repo": found.repo, "days": found.days,
            "sessions": [{**row.as_json(), "pulled": row.session in pulled}
                         for row in found.sessions]}


__all__ = [
    "ARCHIVES_KEY",
    "BY",
    "Found",
    "Pull",
    "GitFailed",
    "LIST_FILE",
    "LOCK_WAIT_S",
    "Listed",
    "PART_BYTES",
    "PART_TIMEOUT_S",
    "Pulled",
    "REFUSED_EXIT",
    "Refused",
    "STATE_DIR_NAME",
    "URL",
    "add_archives",
    "archive_dirs",
    "as_json",
    "clear_left",
    "clone_dir",
    "end_left_gits",
    "git_argv",
    "inside",
    "is_absolute",
    "list_lines",
    "list_sessions",
    "make_clone",
    "parts_of",
    "patterns",
    "place",
    "project_sessions",
    "pull",
    "pull_json",
    "pull_lines",
    "read_list",
    "read_pulled",
    "refresh",
    "remote_url",
    "resolve",
    "run_git",
    "size_text",
    "write_pulled",
]
