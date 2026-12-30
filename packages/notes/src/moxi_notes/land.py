"""Landing: notes a cloud session pushed to an export's repo, written into the row's
notes folder on this machine.

A cloud session's watcher commits each notes clone on its own branch of the export's
repo, `notes-cloud/<id>`, `<id>` of `a-z`, `0-9` and `-`. `land(row)` brings those
branches home, under the row's own lock (`export_state.lock_file`, the lock an export
pass holds), tried once, so an export and a landing of one row never overlap. It never
checks the clone out and commits nothing; its work in the clone is `git ls-remote` and
fetches into `refs/moxi-land/`, which no export or push reads.

1. It lists the remote's `notes-cloud/*` branches and fetches, without tags, each whose
   tip is neither the tip last landed for it nor one skipped (step 3), with git checking
   each object it receives (`fetch.fsckObjects`). Another branch lands only when named. A
   branch git refuses to fetch fails alone; the others still land.
2. Oldest first, by the commit time of each branch's oldest commit not yet landed, ties
   by name. A branch lands whole before the next starts.
3. A branch's base is the landed tip, from any branch, that is an ancestor of its tip and
   the fewest commits back; with none, the merge base of its tip and the export's default
   branch. A base without a readable marker naming the row is not from this export: the
   branch is skipped with a line until its tip moves.
4. What the session changed is each path under `notes/` that differs between the base and
   the tip, deletions included; a path outside `notes/`, a link, a submodule and a path
   with an empty, `.`, `..` or `.git` part (as git spells `.git` on any system) are left
   out and counted. Every file landing reads, writes or deletes is checked to be inside
   the row's folder.
5. A machine file is unchanged since the export when it and the base's file are both
   absent, or when the blob id git would stage for its bytes in the notes repo (`git
   hash-object --path`, which runs the line-ending settings and attributes the snapshot's
   `git add` runs) is the base's blob and, under `action = redact`, notes' own redaction
   (`moxi_notes.filter.clean`) gives its bytes back as they are. A redaction that can't
   run reads as changed.
6. For each path, the first case that holds: the machine's file already holds the
   session's copy, so nothing; the path is one landing won't write in place (inside
   another project's or row's folder nested in the row's, through a link, into a nested
   repo, through a file where a folder should be, or a name this system can't hold), so
   the session's copy goes to `cloud-<id>/<path>` under the row's folder as a `moved`
   item; unchanged, so the session's copy is written there, or the file deleted; changed
   and the session changed it, so the copy goes beside it as `<stem>.cloud-<id>.<ext>`, a
   `conflict` item; changed and the session deleted it, so it is left as it is, a
   `deleted` item. What is written is the session's blob as git would check it out at
   that path in the notes repo (`git cat-file --filters --path`, reading the clone's
   objects), through a temporary file `.<name>.moxi-land-<6 hex>.tmp` in the target's
   folder, which notes' prepare step leaves out of a snapshot. The target's bytes are
   read again just before the rename; changed since step 5, they count as changed on the
   machine.
7. A later landing that finds a `conflict` or `moved` item of the same branch at the same
   path replaces its file while it still holds the bytes landing wrote there; otherwise
   the new copy takes the next free name (`-2`, `-3`, ...).
8. The tip is recorded as the branch's landed tip. No branch is ever deleted.

The waiting items are kept per row in its export state. One clears by itself once its
file is gone (`conflict`, `moved`) or its original is (`deleted`), checked when listed
and at each landing; `done(path)` clears one by hand.

`after_snapshot()` lands every row's branches with `export.auto_land` on, a row at most
once every `EVERY_S` seconds; `moxi_notes.snapshot` calls it after every pass. A failed
`ls-remote` or fetch leaves the doctor record `land.<name>`, which the row's next landing
that reaches the remote clears.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets as _random
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import export, export_state, exports
from . import settings as _settings

#: The prefix of a session's branch, and the id's alphabet after it.
BRANCH_PREFIX = "notes-cloud/"
_ID = re.compile(r"^[a-z0-9-]+$")
#: Git's fsck error line names the object and the message id (`hasDotdot`,
#: `duplicateEntries`), and leaves both untranslated in every locale.
_FSCK_LINE = re.compile(r"\b[0-9a-f]{40,64}: [a-z][A-Za-z0-9]*: ")
#: Where landing fetches a branch in the clone: this prefix and the branch's name.
FETCH_PREFIX = "refs/moxi-land/"
#: The snapshot cycle lands a row at most once in this many seconds.
EVERY_S = 300
#: The doctor record a failed fetch leaves: this prefix and the row's name.
RECORD_PREFIX = "land."
#: A temporary file's name: `.<target name>.moxi-land-<six hex digits>.tmp`, and the one
#: `moxi.files.atomic_write` makes beside it while it writes it (`.<that name>.<eight hex
#: digits>.tmp`).
TEMP_NAME = re.compile(r"^\..+\.moxi-land-[0-9a-f]{6}\.tmp(?:\.[0-9a-f]{8}\.tmp)?$")
KINDS = ("conflict", "moved", "deleted")
#: The rule a path outside `notes/` is left out with.
OUTSIDE = "notes/outside-notes"
#: The rule a deletion landing won't make in place is left out with.
NOT_LANDED = "notes/not-landed"
#: The rule a path with an empty, `.`, `..` or `.git` part is left out with.
UNSAFE = "notes/unsafe-path"
#: Seconds a `git ls-remote` or fetch of the export's remote may run.
REMOTE_TIMEOUT_S = 300.0
#: Landing keeps at most this many landed tips to look for a base among.
TIPS_KEPT = 500

WHAT_TO_DO = {
    "conflict": "merge the session's copy into the original, then remove the copy",
    "moved": "look at the file, and move what you keep where it belongs",
    "deleted": "the session deleted this file: remove it, or keep it",
}


class Refused(Exception):
    """Landing a row or a branch can't go on; `reason` says why."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class Failed(Exception):
    """A git call that reaches the remote failed; `reason` is git's line."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Branch:
    """One branch's landing. `state` is `done`, `planned` (a dry run), `skipped` (its
    base is not from this export), `refused` or `failed`; `written` and `deleted` hold
    notes-repo paths; `waiting` the items as dicts; `left_out` `(path, rule)` pairs, the
    path under the export's top."""

    branch: str
    tip: str
    base: str | None = None
    state: str = "done"
    reason: str = ""
    written: list = field(default_factory=list)
    deleted: list = field(default_factory=list)
    waiting: list = field(default_factory=list)
    left_out: list = field(default_factory=list)
    line: str = ""

    def as_dict(self) -> dict:
        return {"branch": self.branch, "tip": self.tip, "base": self.base,
                "written": list(self.written),
                "deleted": list(self.deleted),
                "waiting": [{"kind": w["kind"], "path": w["path"],
                             "original": w.get("original")} for w in self.waiting],
                "left_out": [{"path": p, "rule": r} for p, r in self.left_out],
                "line": self.line}


@dataclass
class Landing:
    """One row's landing. `state` is `done` (every branch landed or planned), `clean`
    (nothing to land), `busy` (its lock was held), `refused` or `failed`; `branches` one
    `Branch` each; `lines` every line to print."""

    name: str
    state: str = "clean"
    reason: str = ""
    branches: list = field(default_factory=list)
    lines: list = field(default_factory=list)


# -- small reads ------------------------------------------------------------------------

def _git(root, extra_env=None):
    from moxi_repo.api import git

    if extra_env:
        return lambda *args, **kw: git(root, *args, extra_env=extra_env, **kw)
    return lambda *args, **kw: git(root, *args, **kw)


def _out(run, *args: str, stdin_data: bytes | None = None) -> bytes:
    from . import blobs

    return blobs.run(run, *args, stdin_data=stdin_data)


def _text(run, *args: str, stdin_data: bytes | None = None) -> str:
    return _out(run, *args, stdin_data=stdin_data).decode("utf-8", "surrogateescape")


def _try(run, *args: str) -> str | None:
    done = run(*args)
    return done.stdout.strip() if done.returncode == 0 else None


def _remote_line(done) -> str:
    lines = (done.stderr or "").strip().splitlines()
    for line in lines:
        if _FSCK_LINE.search(line):
            return line
    return lines[-1] if lines else f"git exited {done.returncode}"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())  # noqa: MX7 -- a stored UTC stamp


def branch_id(branch: str) -> str:
    """The `<id>` of a branch in beside and moved names: what follows `notes-cloud/`,
    else the whole name; lower-cased, each character outside `a-z`, `0-9` and `-` made
    `-`."""
    name = branch[len(BRANCH_PREFIX):] if branch.startswith(BRANCH_PREFIX) else branch
    return re.sub(r"[^a-z0-9-]", "-", name.lower())


def is_session_branch(branch: str) -> bool:
    """True for `notes-cloud/<id>` with `<id>` of `a-z`, `0-9` and `-`."""
    return (branch.startswith(BRANCH_PREFIX)
            and bool(_ID.match(branch[len(BRANCH_PREFIX):])))


def beside_name(name: str, ident: str) -> str:
    """`design.md` -> `design.cloud-<ident>.md`; a name with no dot (a leading dot
    aside) gets `.cloud-<ident>` at its end."""
    stem, ext = _split_ext(name)
    return f"{stem}.cloud-{ident}{ext}"


def _split_ext(name: str) -> tuple[str, str]:
    body = name.lstrip(".")
    lead = name[:len(name) - len(body)]
    if "." not in body:
        return name, ""
    stem, _, ext = body.rpartition(".")
    return lead + stem, "." + ext


def numbered(name: str, n: int) -> str:
    """`name` with `-<n>` before its extension, from 2 on."""
    if n < 2:
        return name
    stem, ext = _split_ext(name)
    return f"{stem}-{n}{ext}"


#: The code points HFS+ ignores in a name, which git strips before it compares a name
#: with `.git`.
_HFS_IGNORED = re.compile("[\u200c-\u200f\u202a-\u202e\u206a-\u206f\ufeff]")


def is_dotgit(part: str) -> bool:
    """True when `part` is `.git` to some system git runs on: in any case, with the code
    points HFS+ ignores, with NTFS's trailing dots and spaces or `:` stream, or as its
    short name `git~1`."""
    folded = _HFS_IGNORED.sub("", part).casefold()
    head = folded.split(":", 1)[0].rstrip(" .")
    return folded == ".git" or head in (".git", "git~1")


def unsafe_path(path: str) -> bool:
    """True when `path` has an empty, `.` or `..` part, or a `.git` part (`is_dotgit`)."""
    return any(part in ("", ".", "..") or is_dotgit(part) for part in path.split("/"))


def safe_part(part: str, *, windows: bool) -> str:
    """One name made one this system holds: on Windows each refused character `_`, a
    trailing dot or space `_`, and a device name given a leading `_`."""
    if not windows:
        return part
    out = re.sub(r'[<>:"|?*\\\x00-\x1f]', "_", part)
    out = re.sub(r"[ .]$", "_", out)
    if re.match(r"^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(\..*)?$", out,
                re.IGNORECASE):
        out = "_" + out
    return out


# -- the remote and the clone -----------------------------------------------------------

def remote_branches(clone_run) -> dict[str, str]:
    """Each branch of the clone's `origin` and its tip, from one `git ls-remote`. Raises
    `Failed` with git's line."""
    try:
        done = clone_run("ls-remote", "--heads", "origin", timeout_s=REMOTE_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Failed(f"git ls-remote: {exc}") from None
    if done.returncode != 0:
        raise Failed(_remote_line(done))
    out = {}
    for line in (done.stdout or "").splitlines():
        sha, _, ref = line.partition("\t")
        if ref.startswith("refs/heads/") and len(sha.strip()) >= 40:
            out[ref[len("refs/heads/"):]] = sha.strip()
    return out


def _fetch_some(clone_run, branches):
    specs = [f"+refs/heads/{b}:{FETCH_PREFIX}{b}" for b in branches]
    try:
        return clone_run("-c", "fetch.fsckObjects=true", "fetch", "--no-tags", "--quiet",
                         "--refmap=", "origin", *specs, timeout_s=REMOTE_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Failed(f"git fetch: {exc}") from None


def fetch(clone_run, branches) -> tuple[dict[str, str], dict[str, str]]:
    """Fetch each of `branches` into `refs/moxi-land/<branch>` without tags, with git
    checking every object it receives (`fetch.fsckObjects`), and with no remote-tracking
    branch updated (`--refmap=`), so the export's default-branch check sees `origin` as it
    was. When the fetch of them all fails, each is fetched alone. Returns each fetched
    branch's tip, and git's line for each branch that failed alone while another was
    fetched. Raises `Failed` with git's line when none was fetched."""
    branches = list(branches)
    if not branches:
        return {}, {}
    done = _fetch_some(clone_run, branches)
    refused = {}
    if done.returncode != 0:
        if len(branches) == 1:
            raise Failed(_remote_line(done))
        for b in branches:
            one = _fetch_some(clone_run, [b])
            if one.returncode != 0:
                refused[b] = _remote_line(one)
        if len(refused) == len(branches):
            raise Failed(_remote_line(done))
    out = {}
    for b in branches:
        if b in refused:
            continue
        tip = _try(clone_run, "rev-parse", "-q", "--verify", f"{FETCH_PREFIX}{b}^{{commit}}")
        if tip:
            out[b] = tip
    return out, refused


def _default_ref(clone_run) -> str:
    for ref in ("refs/remotes/origin/HEAD",):
        if _try(clone_run, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}"):
            return ref
    branch = _try(clone_run, "symbolic-ref", "-q", "--short", "HEAD")
    if branch and _try(clone_run, "rev-parse", "-q", "--verify",
                       f"refs/remotes/origin/{branch}^{{commit}}"):
        return f"refs/remotes/origin/{branch}"
    return "HEAD"


def _existing(clone_run, ids) -> list[str]:
    """The ids of `ids` the clone holds as commits."""
    ids = list(dict.fromkeys(ids))
    if not ids:
        return []
    data = _text(clone_run, "cat-file", "--batch-check=%(objectname) %(objecttype)",
                 stdin_data=("\n".join(ids) + "\n").encode("ascii"))
    out = []
    for line in data.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == "commit":
            out.append(parts[0])
    return out


def _first_unlanded_time(clone_run, tip: str, landed: list, default: str) -> int:
    revs = [tip] + [f"^{t}" for t in landed]
    if _try(clone_run, "rev-parse", "-q", "--verify", f"{default}^{{commit}}"):
        revs.append(f"^{default}")
    data = _text(clone_run, "log", "--reverse", "--format=%ct", "--stdin",
                 stdin_data=("\n".join(revs) + "\n").encode("ascii"))
    first = data.split()[:1]
    if first and first[0].isdigit():
        return int(first[0])
    own = _try(clone_run, "log", "-1", "--format=%ct", tip)
    return int(own) if own and own.isdigit() else 0


def find_base(clone_run, tip: str, landed: list, default: str) -> str | None:
    """Step 3's base for `tip`: the landed tip that is its ancestor the fewest commits
    back, else the merge base of `tip` and `default`, else None."""
    ancestors = set(_text(clone_run, "rev-list", tip).split())
    best, best_n = None, None
    for cand in landed:
        if cand not in ancestors:
            continue
        n = int(_text(clone_run, "rev-list", "--count", f"{cand}..{tip}").strip() or 0)
        if best_n is None or n < best_n:
            best, best_n = cand, n
    if best is not None:
        return best
    return _try(clone_run, "merge-base", tip, default)


def _marker_names_row(clone_run, base: str, name: str) -> bool:
    done = clone_run("show", f"{base}:{export.MARKER}")
    if done.returncode != 0:
        return False
    try:
        data = json.loads(done.stdout)
    except ValueError:
        return False
    return isinstance(data, dict) and data.get("name") == name


@dataclass(frozen=True)
class Change:
    """One path the session changed: `path` under `notes/`, its base and tip blob and
    mode (`blob` None for a deletion)."""

    path: str
    old_blob: str | None
    blob: str | None
    mode: str


def changes(clone_run, base: str, tip: str) -> tuple[list[Change], list]:
    """Step 4: the paths under `notes/` that differ between `base` and `tip`, and
    `(path, rule)` for each path left out."""
    data = _out(clone_run, "diff-tree", "-r", "--raw", "--no-renames", "--no-abbrev", "-z",
                base, tip)
    fields = data.split(b"\0")
    out, left = [], []
    prefix = export.NOTES + "/"
    i = 0
    while i < len(fields):
        meta = fields[i]
        if not meta.startswith(b":") or i + 1 >= len(fields):
            i += 1
            continue
        old_mode, new_mode, old_blob, new_blob, status = (
            meta[1:].decode("ascii", "replace").split()[:5])
        path = os.fsdecode(fields[i + 1])
        i += 2
        if not path.startswith(prefix):
            left.append((path, OUTSIDE))
            continue
        if unsafe_path(path[len(prefix):]):
            left.append((path, UNSAFE))
            continue
        deleted = status.startswith("D") or not new_blob.strip("0")
        if not deleted and new_mode == "120000":
            left.append((path, export.SYMLINK))
            continue
        if not deleted and new_mode == "160000":
            left.append((path, export.SUBMODULE))
            continue
        old = old_blob if old_blob.strip("0") and old_mode not in ("120000", "160000") \
            else None
        out.append(Change(path[len(prefix):], old, None if deleted else new_blob,
                          new_mode))
    return out, left


# -- the machine's files ----------------------------------------------------------------

class Machine:
    """What step 5 and step 6 read and write in the notes repo for one row."""

    def __init__(self, places, rel_dir: str, clone: str, *, nested, windows: bool,
                 fold_case: bool):
        from . import judge
        from .setup import where

        self.root = Path(places.root)
        self.row_dir = self.root.joinpath(*rel_dir.split("/"))
        self.rel_dir = rel_dir
        self.nested = nested
        self.windows = windows
        self.fold_case = fold_case
        objects = _try(_git(clone), "rev-parse", "--path-format=absolute", "--git-path",
                       "objects")
        if not objects:
            raise Refused(f"the clone {clone} is no git repo")
        self.notes_run = _git(self.root)
        self.reading_run = _git(self.root, {"GIT_ALTERNATE_OBJECT_DIRECTORIES": objects})
        self.redact = places.settings["action"] == "redact"
        self.filter_state = None
        if self.redact:
            from . import filter as _filter

            found = where(places.root)
            allow, problem = judge.allowlist(places.root, found.common_dir)
            self.filter_state = (None if problem else _filter.State(
                allow=allow, cap=judge.max_bytes(places.settings), redact=True))

    def rel(self, p: str) -> str:
        return f"{self.rel_dir}/{p}"

    def path(self, rel: str) -> Path:
        """`rel`, a notes-repo path, on disk. Raises `OSError` when it is not inside the
        row's folder once its `.` and `..` parts are resolved."""
        full = self.root.joinpath(*rel.split("/"))
        inside = os.path.normpath(full)
        top = os.path.normpath(self.row_dir)
        if os.path.commonpath([inside, top]) != top or inside == top:
            raise OSError(0, "outside the row's folder", str(full))
        return full

    def read(self, rel: str) -> bytes | None:
        """The file's bytes, or None when nothing is there. Raises `IsADirectoryError`
        for a link, a folder or anything else that is not a plain file."""
        full = self.path(rel)
        if not os.path.lexists(full):
            return None
        if full.is_symlink() or not full.is_file():
            raise IsADirectoryError(str(full))
        return full.read_bytes()

    def staged_blob(self, rel: str, data: bytes) -> str:
        """The blob id git would stage for `data` at `rel` in the notes repo."""
        return _text(self.notes_run, "hash-object", f"--path={rel}", "--stdin",
                     stdin_data=data).strip()

    def stages_as(self, data: bytes, staged: str | None, blob: str | None) -> bool:
        """True when `git add` would stage `blob` for `data`, whose `staged_blob` is
        `staged`: it is `blob`, or `data` holds a CR and is `blob`'s bytes as they are.
        `hash-object --path` converts line endings that `git add` keeps where the index's
        copy holds a CR, so a CRLF note committed before `core.autocrlf` was set would
        otherwise read as changed."""
        if blob is None or staged is None:
            return False
        if staged == blob:
            return True
        if b"\r" not in data:
            return False
        return _text(self.notes_run, "hash-object", "--no-filters", "--stdin",
                     stdin_data=data).strip() == blob

    def nothing_only_on_disk(self, rel: str, data: bytes) -> bool:
        if not self.redact:
            return True
        if self.filter_state is None:
            return False
        from . import filter as _filter

        status, out = _filter.clean(data, rel, self.filter_state)
        return status == "success" and out == data

    def checkout_bytes(self, rel: str, blob: str) -> bytes:
        """The session's blob, read from the clone's objects, as git would check it out
        at `rel` in the notes repo."""
        return _out(self.reading_run, "cat-file", "--filters", f"--path={rel}", blob)

    def in_place_problem(self, p: str) -> str | None:
        """Why the session's `p` (a path under the row's folder) can't be written in
        place, or None."""
        if any(p == d or p.startswith(d + "/") for d in self.nested):
            return "another project's or row's folder"
        parts = p.split("/")
        if self.windows and export.windows_refuses(p):
            return "a name this system can't hold"
        here = self.row_dir
        for i, part in enumerate(parts):
            here = here / part
            last = i == len(parts) - 1
            if self.fold_case and os.path.lexists(here.parent) and here.parent.is_dir():
                try:
                    names = os.listdir(here.parent)
                except OSError:
                    names = []
                for name in names:
                    if name != part and name.casefold() == part.casefold():
                        return "a name this system can't hold"
            if here.is_symlink():
                return "a link"
            if not os.path.lexists(here):
                return None
            if last:
                return None if here.is_file() else "not a file"
            if not here.is_dir():
                return "a file where a folder should be"
            if os.path.lexists(here / ".git"):
                return "a nested repo"
        return None


def _writable_dirs(machine: Machine, rel: str) -> None:
    """Make the folders `rel` needs below the row's folder; raise `OSError` when one is a
    link or a file."""
    target = machine.path(rel)
    here = machine.row_dir
    for part in target.relative_to(machine.row_dir).parts[:-1]:
        here = here / part
        if here.is_symlink() or (os.path.lexists(here) and not here.is_dir()):
            raise OSError(0, "a link or a file is in the way", str(here))
        if not here.exists():
            here.mkdir()


def _temp_for(target: Path) -> Path:
    return target.parent / f".{target.name}.moxi-land-{_random.token_hex(3)}.tmp"


def _write_checked(machine: Machine, name: str, rel: str, data: bytes,
                   expect: bytes | None, mode: int) -> bool:
    """Write `data` at `rel` through a temporary file, but only while the target holds
    `expect` (None: nothing there). True when written; False when the target changed."""
    from moxi import files

    _writable_dirs(machine, rel)
    target = machine.path(rel)
    temp = _temp_for(target)
    temp_rel = f"{rel.rpartition('/')[0]}/{temp.name}" if "/" in rel else temp.name
    _add_temp(name, temp_rel)
    try:
        files.atomic_write(temp, data, mode=mode)
        try:
            now = machine.read(rel)
        except IsADirectoryError:
            now = b"\0changed"
        if now != expect:
            temp.unlink(missing_ok=True)
            return False
        files.replace(temp, target)
        return True
    finally:
        if temp.exists():
            temp.unlink(missing_ok=True)
        _drop_temp(name, temp_rel)


def _add_temp(name: str, rel: str) -> None:
    state = export_state.read(name)
    export_state.update(name, temps=[*state["temps"], rel])


def _drop_temp(name: str, rel: str) -> None:
    state = export_state.read(name)
    export_state.update(name, temps=[t for t in state["temps"] if t != rel])


def glob_escape(name: str) -> str:
    """`name` with `*`, `?` and `[` taken literally by `Path.glob`."""
    return re.sub(r"([*?\[])", r"[\1]", name)


def remove_left_temps(name: str, places) -> list[str]:
    """Remove each temporary file a cut-off landing of row `name` left, and the one
    `moxi.files.atomic_write` was writing it through; the paths removed."""
    root = Path(places.root)
    gone = []
    for rel in export_state.read(name)["temps"]:
        full = root.joinpath(*rel.split("/"))
        if full.parent.is_dir() and not full.parent.is_symlink():
            for inner in full.parent.glob(f".{glob_escape(full.name)}.*.tmp"):
                if TEMP_NAME.match(inner.name) and inner.is_file() and not inner.is_symlink():
                    inner.unlink(missing_ok=True)
        if TEMP_NAME.match(full.name) and full.is_file() and not full.is_symlink():
            try:
                full.unlink()
                gone.append(rel)
            except OSError:
                continue
        elif not os.path.lexists(full):
            gone.append(rel)
    if gone:
        state = export_state.read(name)
        export_state.update(name, temps=[t for t in state["temps"] if t not in gone])
    return gone


# -- waiting items ----------------------------------------------------------------------

def item_open(item: dict, root) -> bool:
    """True while an item still waits: its file is there (`conflict`, `moved`) or its
    original is (`deleted`)."""
    rel = item["original"] if item["kind"] == "deleted" else item["path"]
    full = Path(root).joinpath(*str(rel or "").split("/"))
    return bool(rel) and os.path.lexists(full)


def clear_closed(name: str, places) -> list[dict]:
    """Drop row `name`'s items that no longer wait; the items still open."""
    state = export_state.read(name)
    still = [item for item in state["waiting"] if item_open(item, places.root)]
    if len(still) != len(state["waiting"]):
        export_state.update(name, waiting=still)
    return still


def waiting(name: str, places=None) -> list[dict]:
    """Row `name`'s open items, oldest first, after clearing those that closed."""
    places = places or _settings.read()
    return clear_closed(name, places)


def done(names, path: str, places=None) -> tuple[str, dict] | None:
    """Clear the item of one of rows `names` at `path`, a notes-repo path, one under the
    row's folder or a path on disk; `(row name, item)`, or None when no item is there."""
    places = places or _settings.read()
    root = Path(places.root)
    want = path.replace("\\", "/").strip("/")
    absolute = None
    try:
        absolute = Path(os.path.abspath(path))
    except (OSError, ValueError):
        absolute = None
    for name in names:
        row = exports.find(name, places=places)
        rel_dir = None
        if row is not None and not row.problem:
            row_dir, _ = exports.notes_dir_of(row, places)
            rel_dir = exports.relative(row_dir, places) if row_dir is not None else None
        state = export_state.read(name)
        for item in state["waiting"]:
            forms = {item["path"]}
            if rel_dir and item["path"].startswith(rel_dir + "/"):
                forms.add(item["path"][len(rel_dir) + 1:])
            on_disk = root.joinpath(*item["path"].split("/"))
            if want in forms or (absolute is not None and absolute == Path(
                    os.path.abspath(on_disk))):
                export_state.update(name, waiting=[i for i in state["waiting"]
                                                   if i is not item])
                return name, item
    return None


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _holds(machine: Machine, rel: str, digest: str | None) -> bytes | None:
    """The file's bytes at `rel` when they hash to `digest`, else None."""
    try:
        data = machine.read(rel)
    except (IsADirectoryError, OSError):
        return None
    if data is None or digest is None or _digest(data) != digest:
        return None
    return data


def _free_target(machine: Machine, name: str, kind: str, branch: str, session_path: str,
                 first: str) -> tuple[str, bytes | None, dict | None]:
    """Where a `conflict` or `moved` copy goes: the earlier item's file of the same branch
    and path while it holds what landing wrote (its bytes as the expected ones), else the
    first free name from `first` on."""
    state = export_state.read(name)
    for item in reversed(state["waiting"]):
        if (item["kind"] == kind and item.get("branch") == branch
                and item.get("session_path") == session_path):
            held = _holds(machine, item["path"], item.get("digest"))
            if held is not None:
                return item["path"], held, item
            break
    parent_dir, _, leaf = first.rpartition("/")
    n = 1
    while True:
        cand = leaf if n == 1 else numbered(leaf, n)
        rel = f"{parent_dir}/{cand}" if parent_dir else cand
        if not os.path.lexists(machine.path(rel)):
            return rel, None, None
        n += 1


def _keep_item(name: str, item: dict, replaces: dict | None) -> None:
    state = export_state.read(name)
    items = [i for i in state["waiting"] if replaces is None or i != replaces]
    items = [i for i in items if not (i["kind"] == item["kind"] and i["path"] == item["path"])]
    items.append(item)
    export_state.update(name, waiting=items)


# -- one branch -------------------------------------------------------------------------

def _mode_for(change: Change, target: Path) -> int:
    try:
        if target.is_file() and not target.is_symlink():
            return target.stat().st_mode & 0o777
    except OSError:
        pass
    return 0o755 if change.mode == "100755" else 0o644


def land_branch(machine: Machine, name: str, branch: Branch, change_list, *,
                apply: bool) -> None:
    """Steps 5 to 7 for one branch's changes, into `branch`. Raises `OSError` or
    `blobs.GitError` when a write or a read fails."""
    ident = branch_id(branch.branch)
    for change in change_list:
        rel = machine.rel(change.path)
        problem = machine.in_place_problem(change.path)
        if problem is not None:
            if change.blob is None:
                branch.left_out.append((f"{export.NOTES}/{change.path}", NOT_LANDED))
                continue
            _moved(machine, name, branch, change, ident, apply=apply)
            continue
        try:
            disk = machine.read(rel)
        except IsADirectoryError:
            _moved(machine, name, branch, change, ident, apply=apply)
            continue
        staged = machine.staged_blob(rel, disk) if disk is not None else None
        if (change.blob is None and disk is None) or (
                disk is not None and machine.stages_as(disk, staged, change.blob)):
            continue
        unchanged = ((disk is None and change.old_blob is None)
                     or (disk is not None and machine.stages_as(disk, staged, change.old_blob)
                         and machine.nothing_only_on_disk(rel, disk)))
        if unchanged:
            if change.blob is None:
                if not apply:
                    branch.deleted.append(rel)
                    continue
                if _delete_checked(machine, rel, disk):
                    branch.deleted.append(rel)
                    continue
            else:
                if not apply:
                    branch.written.append(rel)
                    continue
                data = machine.checkout_bytes(rel, change.blob)
                if _write_checked(machine, name, rel, data, disk,
                                  _mode_for(change, machine.path(rel))):
                    branch.written.append(rel)
                    continue
        if change.blob is None:
            item = {"kind": "deleted", "path": rel, "original": rel,
                    "session_path": change.path, "branch": branch.branch,
                    "commit": branch.tip, "at": _now(), "digest": None}
            if apply:
                _keep_item(name, item, None)
            branch.waiting.append(item)
            continue
        _conflict(machine, name, branch, change, ident, apply=apply)


def _delete_checked(machine: Machine, rel: str, expect: bytes | None) -> bool:
    try:
        now = machine.read(rel)
    except IsADirectoryError:
        return False
    if now != expect:
        return False
    machine.path(rel).unlink()
    return True


def _conflict(machine, name, branch, change, ident, *, apply: bool) -> None:
    rel = machine.rel(change.path)
    parent_dir, _, leaf = rel.rpartition("/")
    first = f"{parent_dir}/{beside_name(leaf, ident)}" if parent_dir else beside_name(leaf, ident)
    _copy_as(machine, name, branch, change, "conflict", first, rel, apply=apply)


def _moved(machine, name, branch, change, ident, *, apply: bool) -> None:
    parts = [safe_part(p, windows=machine.windows) for p in change.path.split("/")]
    first = machine.rel("/".join([f"cloud-{ident}", *parts]))
    _copy_as(machine, name, branch, change, "moved", first, None, apply=apply)


def _copy_as(machine, name, branch, change, kind, first, original, *, apply: bool) -> None:
    rel, expect, replaces = _free_target(machine, name, kind, branch.branch, change.path,
                                         first)
    item = {"kind": kind, "path": rel, "original": original, "session_path": change.path,
            "branch": branch.branch, "commit": branch.tip, "at": _now(), "digest": None}
    if not apply:
        branch.waiting.append(item)
        return
    data = machine.checkout_bytes(original or rel, change.blob)
    for _ in range(100):
        if _write_checked(machine, name, rel, data, expect, 0o644):
            item["path"] = rel
            item["digest"] = _digest(data)
            _keep_item(name, item, replaces)
            branch.waiting.append(item)
            return
        rel, expect, replaces = _free_target(machine, name, kind, branch.branch,
                                             change.path, first)
    raise OSError(0, "no free name for the session's copy", rel)


# -- one row ----------------------------------------------------------------------------

def land(row, *, branch: str | None = None, apply: bool = True, places=None, rows=None,
         windows: bool | None = None, fold_case: bool | None = None) -> Landing:
    """Land row `row`'s session branches, or only `branch` (any name), under the row's
    lock, tried once. Without `apply` it writes nothing in the notes folder and keeps no
    state, but still fetches. Never raises for the row's own failure."""
    from moxi import files
    from moxi.config import ConfigError

    from . import blobs

    landing = Landing(name=row.name)
    lock = export_state.lock_file(row.name)
    held = False
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
        with files.lock(lock, timeout_s=0):
            held = True
            _land(row, landing, branch=branch, apply=apply, places=places, rows=rows,
                  windows=windows, fold_case=fold_case)
    except (files.LockTimeout, RuntimeError) as exc:
        landing.state = "failed" if held else "busy"
        landing.reason = (str(exc) if held
                          else f"an export or landing of {row.name} is running")
    except blobs.GitError as exc:
        landing.state, landing.reason = "failed", f"git: {exc}"
    except ConfigError as exc:
        landing.state, landing.reason = "failed", f"notes' config can't be read: {exc}"
    except Refused as exc:
        landing.state, landing.reason = "refused", exc.reason
    except Failed as exc:
        landing.state, landing.reason = "failed", exc.reason
        if apply:
            _leave_record(row.name, exc.reason,
                          problem="Landing the notes that cloud sessions pushed failed")
    except export.Refusal as exc:
        landing.state, landing.reason = exc.state, exc.reason
    except OSError as exc:
        landing.state = "failed"
        landing.reason = f"{exc.filename or 'a file'}: {exc.strerror}"
    if landing.state in ("refused", "failed") and not any(
            b.state == "failed" for b in landing.branches):
        landing.lines.insert(0, f"land {row.name}: {landing.state}: {landing.reason}")
    if apply and held:
        _keep_result(row.name, landing)
    return landing


def _keep_result(name: str, landing: Landing) -> None:
    if landing.state == "clean":
        line = "nothing to land"
    elif landing.branches:
        line = "; ".join(b.line for b in landing.branches)
    else:
        line = f"{landing.state}: {landing.reason}"
    try:
        export_state.update(name, land={"at": _now(), "ok": landing.state in ("done", "clean"),
                                        "line": line})
    except OSError:
        pass


def _land(row, landing: Landing, *, branch, apply, places, rows, windows,
          fold_case) -> None:
    from . import blobs
    from .setup import where

    places = places or _settings.read()
    rows = exports.rows(places=places) if rows is None else rows
    if apply:
        export_state.update(row.name, land_tried=time.time())
    if row.problem:
        raise Refused(row.problem)
    row_dir, why = exports.notes_dir_of(row, places)
    if row_dir is None:
        raise Refused(why)
    problem = exports.dir_problem(row_dir, places)
    if problem:
        raise Refused(problem)
    if not where(places.root).is_top:
        raise Refused(f"the notes root {places.root} is no git work tree's top")
    if not Path(row_dir).is_dir() or Path(row_dir).is_symlink():
        raise Refused(f"the folder {row_dir} is not a folder on disk")
    rel_dir = exports.relative(row_dir, places)
    clone_run = _git(row.clone)
    if _try(clone_run, "config", "--get", "remote.origin.url") is None:
        raise Refused(f"the clone {row.clone} has no origin remote")
    if apply:
        remove_left_temps(row.name, places)
        clear_closed(row.name, places)
    state = export_state.read(row.name)
    remote = remote_branches(clone_run)
    if branch is not None:
        if branch not in remote:
            raise Refused(f"origin has no branch {branch}")
        wanted = [branch]
    else:
        wanted = [b for b, tip in sorted(remote.items())
                  if is_session_branch(b) and tip != state["landed"].get(b)
                  and tip != state["skipped"].get(b)]
    tips, refused_fetch = fetch(clone_run, wanted)
    if apply:
        if refused_fetch:
            _leave_record(row.name, "; ".join(f"{b}: {why}"
                                              for b, why in sorted(refused_fetch.items())),
                          problem="Notes could not fetch some branches that cloud "
                                  "sessions pushed, so their notes have not landed")
        else:
            _clear_record(row.name)
    for b, why in sorted(refused_fetch.items()):
        one = Branch(branch=b, tip=remote[b], state="failed", reason=f"git fetch: {why}")
        one.line = f"land {row.name}: failed: {b}: {one.reason}"
        landing.branches.append(one)
        landing.lines.append(one.line)
        landing.state, landing.reason = "failed", one.reason
    if not tips:
        return
    nested = export.other_dirs(row, row_dir, places, rows)
    machine = Machine(places, rel_dir, row.clone, nested=nested,
                      windows=os.name == "nt" if windows is None else windows,
                      fold_case=export.ignores_case(where(places.root).common_dir)
                      if fold_case is None else fold_case)
    default = _default_ref(clone_run)
    landed = _existing(clone_run, state["tips"])
    order = sorted(tips.items(),
                   key=lambda bt: (_first_unlanded_time(clone_run, bt[1], landed, default),
                                   bt[0]))
    refused = []
    for name, tip in order:
        one = Branch(branch=name, tip=tip, state="done" if apply else "planned")
        landing.branches.append(one)
        landed = _existing(clone_run, export_state.read(row.name)["tips"])
        base = find_base(clone_run, tip, landed, default)
        if base is None or not _marker_names_row(clone_run, base, row.name):
            one.state, one.base = "skipped", base
            one.reason = "its base is not from this export"
            one.line = f"land {row.name}: skipped {name}: {one.reason}"
            landing.lines.append(one.line)
            if apply:
                skipped = dict(export_state.read(row.name)["skipped"])
                skipped[name] = tip
                export_state.update(row.name, skipped=skipped)
            refused.append(name)
            continue
        one.base = base
        try:
            change_list, left = changes(clone_run, base, tip)
            one.left_out += left
            land_branch(machine, row.name, one, change_list, apply=apply)
        except (OSError, blobs.GitError) as exc:
            one.state = "failed"
            one.reason = (f"{exc.filename or 'a file'}: {exc.strerror}"
                          if isinstance(exc, OSError) else f"git: {exc}")
            one.line = f"land {row.name}: failed: {name}: {one.reason}"
            landing.lines.append(one.line)
            landing.state, landing.reason = "failed", one.reason
            break
        if apply:
            _mark_landed(row.name, name, tip)
        one.line = _branch_line(row.name, one, apply=apply)
        landing.lines.append(one.line)
        landing.lines += [f"  left out: {p} ({r})" for p, r in one.left_out]
        landing.lines += [f"  waiting: {w['kind']} {w['path']}" for w in one.waiting]
    if landing.state != "failed":
        landing.state = "done"
        if refused and branch is not None:
            landing.state, landing.reason = "refused", f"{branch}'s base is not from this export"


def _mark_landed(name: str, branch: str, tip: str) -> None:
    state = export_state.read(name)
    landed = dict(state["landed"])
    landed[branch] = tip
    tips = [t for t in state["tips"] if t != tip] + [tip]
    skipped = {b: t for b, t in state["skipped"].items() if b != branch}
    export_state.update(name, landed=landed, tips=tips[-TIPS_KEPT:], skipped=skipped)


def _branch_line(name: str, one: Branch, *, apply: bool) -> str:
    head = "landed" if apply else "would land"
    line = (f"{head} {name} from {one.branch}: {len(one.written)} written, "
            f"{len(one.deleted)} deleted, {len(one.waiting)} waiting")
    if one.left_out:
        line += f", {len(one.left_out)} left out"
    return line


def exit_code(landings) -> int:
    """1 when a row or branch failed, 3 when one was refused or skipped, else 0."""
    states = {lg.state for lg in landings} | {b.state for lg in landings
                                               for b in lg.branches}
    if "failed" in states or "busy" in states:
        return 1
    return 3 if states & {"refused", "skipped"} else 0


# -- on the snapshot cycle --------------------------------------------------------------

def after_snapshot(*, places=None, now: float | None = None) -> list[Landing]:
    """With `export.auto_land` on, land each row whose export has pushed, a row at most
    once every `EVERY_S` seconds. Never raises: notes' config or the table that can't be
    read lands nothing."""
    from moxi.config import ConfigError

    try:
        places = places or _settings.read()
        if not places.settings["export.auto_land"]:
            return []
        rows = exports.rows(places=places)
    except ConfigError:
        return []
    now = time.time() if now is None else now
    out = []
    for row in rows:
        if row.problem:
            continue
        state = export_state.read(row.name)
        if state["made"] is None:
            continue
        tried = state["land_tried"]
        if tried is not None and 0 <= now - tried < EVERY_S:
            continue
        out.append(land(row, places=places, rows=rows))
    return out


def _leave_record(name: str, reason: str, *, problem: str) -> None:
    from moxi import doctor

    doctor.record(_settings.MODULE, f"landing {name}'s cloud session branches failed: "
                                    f"{reason}", key=RECORD_PREFIX + name,
                  problem=problem,
                  fix_words="See what landing would do, then run it again with --apply "
                            "to land",
                  fix_command=["moxi", "notes", "export", "land", name])


def _clear_record(name: str) -> None:
    from moxi import doctor

    try:
        doctor.clear(_settings.MODULE, RECORD_PREFIX + name)
    except OSError:
        pass


__all__ = ["BRANCH_PREFIX", "FETCH_PREFIX", "EVERY_S", "REMOTE_TIMEOUT_S", "RECORD_PREFIX", "TEMP_NAME",
           "KINDS", "OUTSIDE", "NOT_LANDED", "UNSAFE", "WHAT_TO_DO", "Refused", "Failed", "Branch",
           "Landing", "Change", "Machine", "branch_id", "is_session_branch", "beside_name",
           "numbered", "is_dotgit", "unsafe_path", "safe_part", "remote_branches", "fetch",
           "find_base", "changes", "land_branch", "land", "exit_code", "after_snapshot",
           "item_open", "clear_closed", "waiting", "done", "remove_left_temps"]
