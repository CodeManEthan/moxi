"""A snapshot's clones of the repos named at the cut, each cut to its last commit before
the moment.

For each folder named by `--repo-dir` or `snapshot.repo_dirs`, the cut finds that
folder's own `HEAD` (a linked worktree's, or a detached `HEAD` as it stands), walks
first parents, and takes the first commit whose committer date is strictly before the
moment. Committer date, not author date: a rebase after the moment dates the commit
then, whatever its author date. One clone per work tree goes in the snapshot's
`repos/<n>/`, through git's transport, so the clone holds that commit and its ancestors
and nothing later: no remote, reflog, stash or other ref. Uncommitted files in the live
work tree are not in it.

The objects come from `git fetch` over a `file://` URL, with upload-pack told to allow a
reachable commit. That sends only what the commit reaches, and it does not copy or hard
link the live object folder, or write any config into the live repo. A bundle of a raw
commit is empty, and a local clone would share objects and keep later commits.

At each run, `clone_into_run` copies the snapshot's clone of the repo the launch's
working folder lies in into `work/<the live folder's name>/` with `--no-hardlinks`, so a
write on an object file stays in the run, and `seat_dir` names the seat's working folder,
the matching place in that clone. A working folder in no git repository is refused, a
limit of this version, and so is one in a work tree the snapshot did not clone.

Git runs through the repo module. Without it, a named repo is refused and an empty list
freezes nothing. The cut runs on Linux, macOS and Windows. On Windows without long paths
turned on, a file in a clone whose path passes 260 characters fails the cut.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import links
from .snapshot import MANIFEST, Refused

#: The snapshot folder that holds one clone per named work tree.
REPOS_DIR = "repos"
#: The run folder that holds the run's own clone.
WORK_DIR = "work"
#: How long one git command may run, in seconds.
GIT_TIMEOUT_S = 120

_UNBORN = "moxi-snapshot-fetch"
_CUT_REF = "refs/moxi-snapshot-cut"
#: upload-pack on the live repo, for this fetch only: the reachable commit is sent, and
#: the live repo's config is not changed.
_UPLOAD_PACK = "git -c uploadpack.allowReachableSHA1InWant=true upload-pack"
_FIX = "fix each named folder, or take it off --repo-dir and snapshot.repo_dirs"


@dataclass(frozen=True)
class RepoCut:
    """One work tree to clone: its top, the commit it is cut to, and the run folder's name."""

    live: str
    commit: str
    committed_at: int
    branch: str | None
    work_name: str


@dataclass(frozen=True)
class _Problem:
    what: str
    fix: str


# -- the check, before anything is written ---------------------------------------------

def prepare(ask, config: Mapping[str, Any], *, env: Mapping[str, str] | None,
            notes_dirs: Sequence[Path], exclude: Sequence[str], markers) -> tuple[RepoCut, ...]:
    """The repos `ask` and `config` name, checked and not yet cloned. Raises `Refused`,
    having written nothing, when a named folder can't be frozen, each reason on its own."""
    texts = tuple(dict.fromkeys((*config["snapshot.repo_dirs"], *ask.repo_dirs)))
    if not texts:
        return ()
    _require_repo()
    places = _protected_places(env, notes_dirs)
    problems: list[_Problem] = []
    tops: dict[str, str] = {}
    for text in texts:
        path = Path(os.path.expanduser(text))
        if not path.is_absolute():
            problems.append(_Problem(f"--repo-dir {text} is not an absolute folder",
                                     "give the repo as an absolute path"))
            continue
        if not path.is_dir():
            problems.append(_Problem(
                f"there is no folder at {path}",
                "name a folder that exists, or take it off snapshot.repo_dirs"))
            continue
        top = _toplevel(path)
        if top is None:
            problems.append(_Problem(
                f"{path} is not in a git repository",
                "name a folder inside a git repository, or take it off --repo-dir"))
            continue
        tops.setdefault(os.path.realpath(top), top)
    plans: list[RepoCut] = []
    for top in tops.values():
        plan, found = _plan(top, at=ask.at, exclude=exclude, markers=markers, places=places)
        if plan is None:
            problems.extend(found)
        else:
            plans.append(plan)
    if problems:
        if len(problems) == 1:
            raise Refused(problems[0].what, problems[0].fix)
        raise Refused("the named repos can't be frozen", _FIX, [p.what for p in problems])
    return tuple(_with_work_names(plans))


def _plan(top: str, *, at: float, exclude: Sequence[str], markers,
          places: Sequence[tuple[str, str]]) -> tuple[RepoCut | None, list[_Problem]]:
    found = _commit_before(top, at)
    if found is None:
        from moxi.times import moment

        return None, [_Problem(
            f"{top} has no commit before {moment(at)}",
            "name a moment after a commit in that folder, or take the folder off --repo-dir")]
    commit, committed_at = found
    problems: list[_Problem] = []
    for place, kind in places:
        relation = _relation(top, place)
        if relation is None:
            continue
        problems.append(_Problem(
            f"{top} {relation} {place}, a {kind} a snapshot keeps out of a repo's history",
            "a snapshot can't freeze a repo that holds notes or another protected folder"))
        break
    for path, why in _hand_test(top, commit, exclude, markers):
        problems.append(_Problem(
            f"{top} at commit {commit} holds {path}, which {why}",
            "move that material out of the repo, or name a moment before it was committed"))
    if problems:
        return None, problems
    return (RepoCut(top, commit, committed_at, _branch(top), Path(top).name or "repo"), [])


def _with_work_names(plans: Sequence[RepoCut]) -> list[RepoCut]:
    """One run folder per clone. Two work trees with the same folder name take `name` and
    `name-2`, since both would land in `work/<name>/`."""
    used: set[str] = set()
    out = []
    for plan in plans:
        chosen = plan.work_name
        n = 2
        while chosen in used:
            chosen = f"{plan.work_name}-{n}"
            n += 1
        used.add(chosen)
        out.append(plan if chosen == plan.work_name else RepoCut(
            plan.live, plan.commit, plan.committed_at, plan.branch, chosen))
    return out


def _commit_before(top: str, at: float) -> tuple[str, int] | None:
    """The first first-parent commit whose committer date is strictly before `at`."""
    done = _git(top, "log", "--first-parent", "--format=%H %ct", "HEAD")
    if done.returncode != 0:
        return None
    for line in done.stdout.splitlines():
        sha, sep, ct = line.partition(" ")
        if not sep or not ct.isdigit():
            continue
        when = int(ct)
        if when < at:
            return sha, when
    return None


def _branch(top: str) -> str | None:
    """The live branch name, or None when `HEAD` is detached."""
    done = _git(top, "rev-parse", "--abbrev-ref", "HEAD")
    if done.returncode != 0:
        return None
    name = done.stdout.strip()
    if not name or name == "HEAD":
        return None
    return name


def _hand_test(top: str, commit: str, exclude: Sequence[str], markers
               ) -> list[tuple[str, str]]:
    """Files at `commit` an exclude glob matches, that hold a marker line as fixed text,
    or that hold the prompt's opening, its words in order whatever stands between them.
    The check reads that tree, not history and not the live work tree."""
    found: list[tuple[str, str]] = []
    patterns = [_glob(pattern) for pattern in exclude]
    if patterns:
        for name in _tree_files(top, commit):
            if any(pattern.fullmatch(name) for pattern in patterns):
                found.append((name, "matches an exclude glob"))
    seen = {name for name, _why in found}
    for marker in getattr(markers, "markers", ()):
        text = getattr(marker, "text", "")
        if text:
            names, why = _grep(top, commit, text), "holds a marker line"
        elif getattr(marker, "opening", ()):
            names, why = _grep_opening(top, commit, marker), "holds the prompt's opening"
        else:
            continue
        for name in names:
            if name not in seen:
                seen.add(name)
                found.append((name, why))
    return found


def _tree_files(top: str, commit: str) -> list[str]:
    done = _git(top, "ls-tree", "-r", "-z", "--name-only", commit, binary=True)
    if done.returncode != 0:
        _failed(top, done, "list the tree")
    return [os.fsdecode(item) for item in done.stdout.split(b"\0") if item]


def _grep(top: str, commit: str, text: str) -> list[str]:
    done = _git(top, "grep", "-a", "-F", "-z", "--name-only", "-e", text, commit, binary=True)
    if done.returncode == 1:
        return []
    if done.returncode != 0:
        _failed(top, done, "search the tree")
    return _grep_names(commit, done.stdout)


def _grep_names(commit: str, stdout: bytes) -> list[str]:
    prefix = commit.encode() + b":"
    out = []
    for item in stdout.split(b"\0"):
        if item.startswith(prefix):
            item = item[len(prefix):]
        if item:
            out.append(os.fsdecode(item))
    return out


def _grep_opening(top: str, commit: str, marker) -> list[str]:
    """Files at `commit` holding the prompt's opening. `git grep` matches within a line, so
    it only finds the files holding every word of it, and each of those is read whole."""
    words: list[str] = []
    for word in marker.opening:
        words += ["-e", word]
    done = _git(top, "grep", "-a", "-F", "-z", "--name-only", "--all-match", *words, commit,
                binary=True)
    if done.returncode == 1:
        return []
    if done.returncode != 0:
        _failed(top, done, "search the tree")
    out = []
    for name in _grep_names(commit, done.stdout):
        blob = _git(top, "cat-file", "blob", f"{commit}:{name}", binary=True)
        if blob.returncode != 0:
            _failed(top, blob, "read the tree")
        if marker.opening_in(blob.stdout.decode("utf-8", errors="replace")):
            out.append(name)
    return out


def _glob(pattern: str) -> re.Pattern:
    """A glob as a regex: `**` any run of folders, `*` and `?` within one name, and a
    folder pattern matches its contents. The same reading notes uses for its excludes."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + "(?:/.*)?")


def _protected_places(env: Mapping[str, str] | None,
                      notes_dirs: Sequence[Path]) -> list[tuple[str, str]]:
    """The folders a repo must not be, hold, or lie under: the notes folders this snapshot
    freezes, and the module, transcript and history places the guard protects."""
    from .snapshot_seat import _history_files, _module_dirs, _transcript_roots

    env = os.environ if env is None else env
    out: list[tuple[str, str]] = []
    link = links.load(links.NOTES, links.NOTES_INTERFACE)
    if link.ready:
        try:
            root = Path(link.api.root())
        except Exception as exc:  # noqa: BLE001 -- notes' own error, named in the refusal
            raise Refused(f"notes can't name its root ({exc}), so a repo can't be checked "
                          "against it", "fix notes' config, or take the repo off --repo-dir"
                          ) from None
        if root.is_dir():
            out.append((str(root), "notes folder"))
    for notes_dir in notes_dirs:
        out.append((str(notes_dir), "notes folder"))
    for path in _module_dirs(env):
        out.append((path, "Moxi module folder"))
    for path in _transcript_roots(env):
        out.append((path, "transcript folder"))
    for path in _history_files(env):
        out.append((path, "harness history file"))
    return out


def _relation(repo: str, place: str) -> str | None:
    repo_real, place_real = os.path.realpath(repo), os.path.realpath(place)
    if not repo_real or not place_real:
        return None
    if repo_real == place_real:
        return "is"
    if _inside(place_real, repo_real):
        return "holds"
    if _inside(repo_real, place_real):
        return "lies under"
    return None


def _inside(child: str, parent: str) -> bool:
    return child.startswith(parent + os.sep)


# -- the clone, into the part folder ---------------------------------------------------

def write(cut, plans: Sequence[RepoCut]) -> None:
    """Clone each plan into the part folder's `repos/<n>/` and record it on the manifest."""
    entries = []
    if plans:
        (cut.part / REPOS_DIR).mkdir(mode=0o700)
    for n, plan in enumerate(plans, start=1):
        dest = cut.part / REPOS_DIR / str(n)
        _clone_cut(dest, plan)
        entry: dict[str, object] = {
            "live": plan.live, "copy": f"{REPOS_DIR}/{n}", "commit": plan.commit,
            "committed_at": plan.committed_at, "lag_s": cut.ask.at - plan.committed_at,
            "name": plan.work_name,
        }
        if plan.branch is None:
            entry["detached"] = True
        else:
            entry["branch"] = plan.branch
        entries.append(entry)
        cut.lines.append(f"repo: {plan.live}: commit {plan.commit[:12]}")
    cut.manifest["repos"] = {"held": bool(entries), "folders": entries}


def _clone_cut(dest: Path, plan: RepoCut) -> None:
    """Clone `plan` into `dest` through git's transport. The fetch ref is not the branch
    `HEAD` names while it is unborn, so git accepts it."""
    unborn = _UNBORN if plan.branch != _UNBORN else f"{_UNBORN}-2"
    _check(dest.parent, "init", "-q", "-b", unborn, dest.name)
    url = "file://" + urllib.parse.quote(plan.live, safe="/")
    ref = f"refs/heads/{plan.branch}" if plan.branch else _CUT_REF
    _check(dest, "fetch", "--no-tags", f"--upload-pack={_UPLOAD_PACK}", url,
           f"{plan.commit}:{ref}")
    if plan.branch:
        _check(dest, "checkout", "-q", plan.branch)
    else:
        _check(dest, "checkout", "-q", "--detach", plan.commit)
        _check(dest, "update-ref", "-d", _CUT_REF)
    _check(dest, "reflog", "expire", "--expire=now", "--all")
    logs = dest / ".git" / "logs"
    if logs.is_dir():
        shutil.rmtree(logs)
    (dest / ".git" / "FETCH_HEAD").unlink(missing_ok=True)
    _check(dest, "gc", "--prune=now", "-q")


# -- the run ---------------------------------------------------------------------------

def seat_dir(snapshot_dir: Path, run_dir: Path, work_dir: Path, *,
             caller_run_dir: Path | None = None) -> Path:
    """The seat's working folder: the place in the run's clone of the repo that `work_dir`
    has in the live work tree the snapshot cloned, a linked worktree's included. A
    working folder already in the caller's run clone, for a launch from inside a seat,
    is kept as it is. Reads, and makes nothing.

    Raises `Refused` when `work_dir` is in no git repository, a limit of this version,
    and when it is in a work tree the snapshot holds no clone of, naming `--repo-dir`
    with that work tree's top and any other worktree of its repo the snapshot holds."""
    if caller_run_dir is not None and _under_live(os.fspath(work_dir),
                                                  os.fspath(caller_run_dir / WORK_DIR)):
        return work_dir
    _require_repo()
    top = _toplevel(work_dir)
    if top is None:
        raise Refused(f"the working folder {work_dir} is in no git repository, and a seat "
                      "on a memory snapshot works in the snapshot's clone of the launch's "
                      "repo",
                      "launch from a folder in a git repository: a seat for a folder in no "
                      "git repository is a limit of this version")
    entries = _repo_entries(snapshot_dir)
    entry = _held(top, entries)
    if entry is None:
        held = _same_repo(top, entries)
        also = (f"; it holds {', '.join(held)}, another worktree of that repo with its "
                "own HEAD" if held else "")
        raise Refused(f"the memory snapshot holds no clone of the work tree {top}{also}",
                      f"cut a snapshot with --repo-dir {top}")
    rel = os.path.relpath(os.path.realpath(work_dir), os.path.realpath(top))
    return Path(os.path.normpath(run_dir / WORK_DIR / str(entry["name"]) / rel))


def clone_into_run(snapshot_dir: Path, run_dir: Path, work_dir: Path) -> None:
    """Clone the snapshot's copy of the repo `work_dir` lies in into the run's `work/`
    folder, with `--no-hardlinks`, so every object file is the run's own. A working
    folder outside that repo's live work tree, such as one in the caller's run clone,
    clones nothing."""
    entries = _repo_entries(snapshot_dir)
    if not entries:
        return
    top = _toplevel(work_dir)
    entry = None if top is None else _held(top, entries)
    if entry is None:
        return
    source = snapshot_dir / str(entry["copy"])
    dest = run_dir / WORK_DIR / str(entry["name"])
    dest.parent.mkdir(mode=0o700, exist_ok=True)
    _check(dest.parent, "clone", "--no-hardlinks", "-q", os.fspath(source), dest.name)
    done = _git(dest, "remote", "remove", "origin")
    if done.returncode != 0:
        _failed(dest, done, "drop the clone's remote")


def protected_places(snapshot_dir: Path) -> list[tuple[str, str]]:
    """`(kind, path)` for each live repo the snapshot cloned, and, outside that repo, each
    linked worktree and the common git folder, as git lists them now."""
    from .snapshot_seat import KIND_GIT, KIND_REPO, KIND_WORKTREE

    entries = _repo_entries(snapshot_dir)
    if not entries:
        return []
    _require_repo()
    out: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for entry in entries:
        live = str(entry["live"])
        _add(out, seen, KIND_REPO, live)
        for path, bare in _worktrees(live):
            if bare or _under_live(path, live):
                continue
            _add(out, seen, KIND_WORKTREE, path)
        common = _common_dir(live)
        if not _under_live(common, live):
            _add(out, seen, KIND_GIT, common)
    return out


def _repo_entries(snapshot_dir: Path) -> list[Mapping[str, object]]:
    import tomllib

    path = snapshot_dir / MANIFEST
    try:
        with open(path, "rb") as fh:
            found = tomllib.load(fh)
    except (OSError, ValueError):
        return []
    repos = found.get("repos")
    if not isinstance(repos, dict):
        return []
    listed = repos.get("folders")
    if not isinstance(listed, list):
        return []
    return [item for item in listed
            if isinstance(item, dict) and isinstance(item.get("live"), str)
            and isinstance(item.get("copy"), str) and isinstance(item.get("name"), str)]


def _held(top: str, entries: Sequence[Mapping[str, object]]) -> Mapping[str, object] | None:
    """The entry whose live work tree is `top`, or None."""
    real = os.path.realpath(top)
    for entry in entries:
        if os.path.realpath(str(entry["live"])) == real:
            return entry
    return None


def _same_repo(top: str, entries: Sequence[Mapping[str, object]]) -> list[str]:
    """The live work trees of `entries` that are other worktrees of `top`'s repo."""
    common = _common_or_none(top)
    if common is None:
        return []
    return [str(entry["live"]) for entry in entries
            if os.path.isdir(str(entry["live"]))
            and _common_or_none(str(entry["live"])) == common]


def _common_or_none(live: str) -> str | None:
    try:
        return os.path.realpath(_common_dir(live))
    except Refused:
        return None


def _worktrees(live: str) -> list[tuple[str, bool]]:
    """`(path, bare)` from `git worktree list --porcelain -z`."""
    done = _git(live, "worktree", "list", "--porcelain", "-z", binary=True)
    if done.returncode != 0:
        _failed(live, done, "list worktrees")
    out: list[tuple[str, bool]] = []
    path: bytes | None = None
    bare = False
    for raw in done.stdout.split(b"\0"):
        if not raw:
            if path is not None:
                out.append((os.fsdecode(path), bare))
            path, bare = None, False
            continue
        if raw.startswith(b"worktree "):
            path = raw[len(b"worktree "):]
            bare = False
        elif raw == b"bare":
            bare = True
    if path is not None:
        out.append((os.fsdecode(path), bare))
    return out


def _common_dir(live: str) -> str:
    done = _git(live, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if done.returncode != 0:
        done = _git(live, "rev-parse", "--git-common-dir")
        if done.returncode != 0:
            _failed(live, done, "name the common git folder")
        text = done.stdout.strip()
        if not os.path.isabs(text):
            text = os.path.normpath(os.path.join(live, text))
        return text
    return done.stdout.strip()


def _under_live(path: str, live: str) -> bool:
    """True when `path` is the live work tree or inside it, so the repo entry already covers it."""
    path_real, live_real = os.path.realpath(path), os.path.realpath(live)
    return path_real == live_real or _inside(path_real, live_real)


def _add(out: list[tuple[str, str]], seen: set[tuple[str, str]], kind: str, path: str) -> None:
    key = (kind, os.path.normpath(path))
    if key not in seen and key[1]:
        seen.add(key)
        out.append(key)


# -- git, through the repo module ------------------------------------------------------

def _require_repo():
    link = links.load(links.REPO, links.REPO_INTERFACE)
    if link.ready:
        return link.api
    raise Refused(f"a snapshot's repo clone needs the repo module "
                  f"({link.reason or link.state})",
                  "install repo (moxi install memory --with repo) to freeze a repo")


def _git(root: str | os.PathLike, *args: str, binary: bool = False):
    try:
        return _require_repo().git(root, *args, timeout_s=GIT_TIMEOUT_S, binary=binary)
    except OSError as exc:
        raise Refused(f"git can't run ({exc.strerror or exc})", "install git") from None
    except subprocess.TimeoutExpired:
        raise Refused(f"git in {root} did not finish within {int(GIT_TIMEOUT_S)} seconds",
                      "try again") from None


def _check(root: str | os.PathLike, *args: str) -> str:
    done = _git(root, *args)
    if done.returncode != 0:
        _failed(root, done, args[0])
    return done.stdout


def _failed(root, done, what: str) -> None:
    detail = (done.stderr or "").strip() or (done.stdout if isinstance(done.stdout, str) else "")
    detail = detail.strip()
    raise Refused(f"git could not {what} in {root}" + (f": {detail}" if detail else ""),
                  "try the cut again")


def _toplevel(path: Path) -> str | None:
    done = _git(path, "rev-parse", "--show-toplevel")
    if done.returncode != 0:
        return None
    text = done.stdout.strip()
    return text or None


__all__ = [
    # keep-sorted start
    "GIT_TIMEOUT_S",
    "REPOS_DIR",
    "RepoCut",
    "WORK_DIR",
    "clone_into_run",
    "prepare",
    "protected_places",
    "seat_dir",
    "write",
    # keep-sorted end
]
