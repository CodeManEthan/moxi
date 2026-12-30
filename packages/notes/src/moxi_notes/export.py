"""The export writer: one row's notes folder, as the notes repo's `HEAD` holds it, judged
again and written into the row's clone.

`write(row)` runs a pass's first five steps for one row of the exports table:

1. It reads the row and the clone. The folder must keep the folder rule
   (`moxi_notes.exports.dir_problem`), the notes root must be a git work tree's top,
   and the clone must have an `origin` and be on its default branch, so a session's own
   pushed branch is never written over. When `origin`'s default branch is unknown (no
   `refs/remotes/origin/HEAD`), a clone of an empty repo may be on any branch while
   `origin` has no branch but that one (none before the first push, the export's own
   after it); otherwise the pass is refused with the fix.
2. It lists the folder's files from the notes repo's `HEAD` tree, less every folder
   inside it that is another project's notes folder or another row's folder, a row with
   a problem included (not counted: they are not this project's notes; a projects that
   is installed but can't be loaded or read refuses the pass), and leaves out with a
   rule: the row's `exclude`
   globs (`notes/excluded`), symbolic links (`notes/symlink`) and submodules
   (`notes/submodule`), files over `max_mib` (`notes/too-large`), files over the row's
   own limit (`notes/over-limit`: the row's `max_file_mib`, else the module key
   `export.max_file_mib`, 0 for none) and, unless the row takes them, binary files
   (`notes/binary`).
3. It judges what changed with notes' own judge, at each file's notes-repo path and
   against the notes repo's two allowlists. A file with a finding is left out with its
   rule, never its text. A file is not judged again while the fingerprint is the same and
   the row's cache holds its path and blob id as judged clean. The fingerprint covers
   every input the judge reads: notes' and secrets' versions, secrets'
   `names_fingerprint` of the private names list, `max_mib` and a digest of each
   allowlist file. One that can't be read makes it unknown, and every file is judged
   again. A set that can't run refuses the pass.
4. It writes the clone's work tree to equal the result: each new or changed file written
   under `notes/`, every other file removed (`.git` aside). A name this system can't hold
   (one Windows refuses, or one that differs from another only by case on a file system
   that ignores case) is left out as `notes/unwritable-name`.
5. It rebuilds the catalogue from every listed row, judges each of its values and the
   marker at the marker's own path, and writes the marker last. A catalogue row with a
   finding is left out of it; a finding in the marker's own fields refuses the pass. The
   marker is written again only when the files, the counts or the catalogue (made times
   aside) changed, so a pass with nothing new commits nothing.

With `inline`, a row with more than `export.inline_files` files to judge is not judged
and the pass ends `last-pushed`.

`run(row)` is the whole pass. It holds the row's own lock (`export_state.lock_file`) from
step 1 to the end, so two passes of one row never overlap, runs `write`, then:

6. It commits and pushes through repo's one committer with the spec `notes/export.<name>`
   (`export_spec`): the whole clone, the snapshot's author, no cadence, push to `origin`
   (none with `push=False`), and the prepare step `prepare`. The committer stages a
   bounded number of paths a commit, so the pass commits without a push until a commit
   finds nothing left, at most `COMMIT_PASSES` times, and only then pushes: the remote
   never holds a part of the copy under a marker that counts the whole. A pass that
   still has paths left after that many commits ends `failed`, unpushed. That step
   judges each staged blob at its notes-repo path (`notes/<p>` is `<folder>/<p>`, the
   marker at its own path) unless the row's cache holds that path and blob as judged clean under the
   current fingerprint, so what step 3 judged is not judged twice and a hand edit in the
   clone is judged before it is pushed. It drops a blob with a finding, a binary blob the
   row doesn't take, a blob under `notes/` over the row's own limit, and any path outside
   `notes/` but the marker.
7. It gives one `Ran`: its `line` (`exported <name>: <files> files, <n> left out,
   pushed`, or `clean`, `committed, not pushed`; `export <name>: refused: <reason>` or
   `failed: <reason>`), a line per file left out, and the `history:` line when the pass
   committed taking out files the clone's tip held, other than ones deleted in the
   notes folder the tip was written from (the row's state keeps it as `tip_dir`) and ones
   whose content the export still carries. Those counts are kept per remote in the row's
   state, and the time of each pass that pushed as `made`.

`after_snapshot(paths)` runs the pass of each row whose export a snapshot's commit
touched, when `export.after_snapshot` is on (`moxi_notes.snapshot` calls it).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import export_state, exports, judge, resolve
from . import settings as _settings

#: The marker's file name at the export repo's top.
MARKER = "moxi-notes-export.json"
#: The marker's format version this notes writes.
FORMAT = 1
#: The export repo's folder that holds the notes.
NOTES = "notes"

UNWRITABLE = "notes/unwritable-name"
BINARY = "notes/binary"
SYMLINK = "notes/symlink"
SUBMODULE = "notes/submodule"
EXCLUDED = "notes/excluded"
#: The rule for a file over the row's own size limit.
OVER_LIMIT = "notes/over-limit"
#: git's binary test reads this many bytes for a NUL.
BINARY_PROBE = 8000
#: The most bytes of blobs read from git at once.
READ_BATCH_BYTES = 64 * 1024 * 1024

_WINDOWS_NAMES = re.compile(r"^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(\..*)?$",
                            re.IGNORECASE)
_WINDOWS_CHARS = re.compile(r'[<>:"|?*\\\x00-\x1f]')
_GITHUB = re.compile(r"^(?:https://(?:[^@/]+@)?github\.com/|git@github\.com:|"
                     r"ssh://git@github\.com/)([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)"
                     r"(?:\.git)?/?$")


class Refusal(Exception):
    """A pass that can't go on: `state` is `refused` or `failed`, `reason` says why."""

    def __init__(self, state: str, reason: str):
        super().__init__(reason)
        self.state, self.reason = state, reason


@dataclass
class Written:
    """What steps 1 to 5 did for one row. `state` is `written`, `last-pushed`, `refused`
    or `failed`; `rel_dir` is the row's folder relative to the notes root; `left_out`
    holds `(path, rule)` per file left out, paths relative to that folder; `history` the
    paths the clone's tip held that the pass took out while the notes folder the tip was
    written from still holds them, less any whose content the export still carries;
    `lines` what the pass has to say beyond its files."""

    name: str
    state: str
    reason: str = ""
    rel_dir: str = ""
    source: str = ""
    files: int = 0
    left_out: list = field(default_factory=list)
    history: list = field(default_factory=list)
    changed: bool = False
    lines: list = field(default_factory=list)
    to_judge: int = 0


# -- small reads ------------------------------------------------------------------------

def _git(root):
    from moxi_repo.api import git

    return lambda *args, **kw: git(root, *args, **kw)


def _out(run, *args: str, stdin_data: bytes | None = None) -> bytes:
    from . import blobs

    return blobs.run(run, *args, stdin_data=stdin_data)


def _try(run, *args: str) -> str | None:
    done = run(*args)
    return done.stdout.strip() if done.returncode == 0 else None


def strip_credentials(url: str) -> str:
    """`url` with any `user:password@` taken out of an `https://` or `http://` URL."""
    return re.sub(r"^(https?://)[^@/]+@", r"\1", url)


def github_repo(url: str | None) -> str | None:
    """The `owner/name` of a GitHub remote URL, or None."""
    if not url:
        return None
    found = _GITHUB.match(url.strip())
    return f"{found.group(1)}/{found.group(2)}" if found else None


def origin_url(checkout) -> str | None:
    """The `origin` remote's URL of the git checkout `checkout`, or None. One local
    read."""
    try:
        return _try(_git(checkout), "config", "--get", "remote.origin.url")
    except OSError:
        return None


def session_url(row, origin: str | None) -> str | None:
    """The HTTPS URL a session clones an own-server export from, credentials out; None
    for a GitHub export or when there is none."""
    if github_repo(origin):
        return None
    url = row.url or (origin if origin and origin.startswith("https://") else "")
    return strip_credentials(url) if url else None


# -- the fingerprint --------------------------------------------------------------------

def _version(dist: str) -> str | None:
    from importlib import metadata

    try:
        return metadata.version(dist)
    except metadata.PackageNotFoundError:
        return None


def _file_digest(path: str) -> str | None:
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except FileNotFoundError:
        return "absent"
    except OSError:
        return None


def fingerprint(root, common_dir, settings) -> str | None:
    """One digest of every input the judge reads, or None when one can't be read.
    Raises `SetUnavailable` when the private names list won't load."""
    from moxi_secrets import names_fingerprint

    inputs = {
        "notes": _version("moxi-notes"),
        "secrets": _version("moxi-secrets"),
        "names": names_fingerprint(),
        "max_mib": settings["max_mib"],
        "public": _file_digest(os.path.join(os.fspath(root), judge.PUBLIC)),
        "private": _file_digest(os.path.join(os.fspath(common_dir), judge.PRIVATE)),
    }
    if any(value is None for value in inputs.values()):
        return None
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode("utf-8")).hexdigest()


# -- the folder's files -----------------------------------------------------------------

@dataclass(frozen=True)
class Entry:
    path: str
    mode: str
    kind: str
    blob: str
    size: int | None


def list_tree(run, treeish: str) -> list[Entry]:
    """Every entry of `git ls-tree -r -l -z <treeish>`. Raises `blobs.GitError`."""
    out = []
    for item in _out(run, "ls-tree", "-r", "-l", "-z", treeish).split(b"\0"):
        if not item:
            continue
        meta, _, name = item.partition(b"\t")
        mode, kind, blob, size = meta.decode("ascii").split(None, 3)
        out.append(Entry(os.fsdecode(name), mode, kind, blob,
                         int(size) if size.strip().isdigit() else None))
    return out


def glob_regex(pattern: str) -> re.Pattern:
    """A glob under the folder as a regex: `**` any run of folders, `*` and `?` within
    one name."""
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


def other_dirs(row, row_dir, places, rows) -> list[str]:
    """The folders inside `row_dir` that are another project's notes folder or another
    row's folder, a row with a problem included, each relative to `row_dir`. Raises
    `Refusal` when projects is installed but can't be loaded or read."""
    found: list = []
    for other in rows:
        if other.name == row.name:
            continue
        other_abs = exports.claimed_dir(other, places)
        if other_abs is not None:
            found.append(other_abs)
    import moxi.modules

    if moxi.modules.available("projects"):
        loaded = moxi.modules.load("projects", interface=1)
        if not loaded.ok:
            raise Refusal("refused", f"projects can't be loaded, so other projects' "
                                     f"folders can't be left out: {loaded.reason}")
        try:
            for project in loaded.api.list_projects():
                notes = exports.project_notes(project)
                if notes is not None:
                    found.append(notes)
        except loaded.api.Unreadable as exc:
            raise Refusal("refused", f"projects can't be read, so other projects' "
                                     f"folders can't be left out: {exc}") from None
    out = set()
    for other_abs in found:
        parts = resolve.below(other_abs, row_dir)
        if parts:
            out.add("/".join(parts))
    return sorted(out)


def _inside(path: str, row_dirs) -> bool:
    return any(path == f or path.startswith(f + "/") for f in row_dirs)


# -- names a system can't hold ----------------------------------------------------------

def windows_refuses(path: str) -> bool:
    """True when Windows can't hold one of `path`'s names."""
    for part in path.split("/"):
        if (_WINDOWS_CHARS.search(part) or part.endswith((" ", "."))
                or _WINDOWS_NAMES.match(part)):
            return True
    return False


def ignores_case(probe_dir) -> bool:
    """True when the file system holding `probe_dir` treats names that differ only by case
    as one."""
    from moxi import files

    probe = Path(probe_dir) / f"moxi-notes-case-{os.getpid()}"
    try:
        files.atomic_write(probe, b"")
        try:
            return (Path(probe_dir) / probe.name.upper()).exists()
        finally:
            probe.unlink()
    except OSError:
        return os.name == "nt" or os.uname().sysname == "Darwin"


def unwritable(paths, *, windows: bool, fold_case: bool) -> set[str]:
    """The paths of `paths` this system can't write: a name Windows refuses (`windows`),
    and with `fold_case` each path whose spelling of a folder or name differs only by case
    from one an earlier path (in sorted order) took."""
    out = set()
    spelled: dict[str, str] = {}
    for path in sorted(paths):
        if windows and windows_refuses(path):
            out.add(path)
            continue
        if not fold_case:
            continue
        parts = path.split("/")
        clash = False
        for i in range(1, len(parts) + 1):
            prefix = "/".join(parts[:i])
            seen = spelled.get(prefix.casefold())
            if seen is not None and seen != prefix:
                clash = True
                break
        if clash:
            out.add(path)
            continue
        for i in range(1, len(parts) + 1):
            prefix = "/".join(parts[:i])
            spelled.setdefault(prefix.casefold(), prefix)
    return out


# -- step 1 -----------------------------------------------------------------------------

def check_clone(clone: str) -> str:
    """The branch the clone is on. Raises `Refusal` when it has no `origin` or isn't on
    `origin`'s default branch, or, with that unknown, `origin` has another branch."""
    run = _git(clone)
    if _try(run, "config", "--get", "remote.origin.url") is None:
        raise Refusal("refused", f"the clone {clone} has no origin remote; clone the "
                                 "export's private repo there")
    head = _try(run, "symbolic-ref", "-q", "HEAD")
    if not head or not head.startswith("refs/heads/"):
        raise Refusal("refused", f"the clone {clone} is on no branch; check out origin's "
                                 "default branch")
    branch = head[len("refs/heads/"):]
    default = _try(run, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")
    if default:
        want = default[len("refs/remotes/origin/"):]
        if want != branch:
            raise Refusal("refused", f"the clone {clone} is on {branch}, not origin's "
                                     f"default branch {want}; check out {want}")
        return branch
    remote = _try(run, "for-each-ref", "--format=%(refname)", "refs/remotes/origin/")
    if remote and remote.split() != [f"refs/remotes/origin/{branch}"]:
        raise Refusal("refused", f"origin's default branch is unknown in the clone "
                                 f"{clone}; run git remote set-head origin --auto there")
    return branch


# -- the pass ---------------------------------------------------------------------------

@dataclass
class _Judged:
    keep: dict           # path -> blob, the files to export
    left: list           # (path, rule)
    contents: dict       # blob -> bytes, the blobs read


def _batches(entries, sizes):
    batch, total = [], 0
    for e in entries:
        size = sizes.get(e.blob, 0)
        if batch and total + size > READ_BATCH_BYTES:
            yield batch
            batch, total = [], 0
        batch.append(e)
        total += size
    if batch:
        yield batch


def _judge(run, entries, rel_dir: str, *, cache: dict, binary: set, take_binaries: bool,
           allow, cap: int, inline_limit: int | None, written: Written) -> _Judged | None:
    """Step 3 over `entries` (already less step 2's rules). Returns None when `inline`
    finds too many to judge."""
    from . import blobs

    keep: dict = {}
    left: list = []
    pending = []
    for e in entries:
        if not take_binaries and e.blob in binary:
            left.append((e.path, BINARY))
        elif cache.get(f"{rel_dir}/{e.path}") == e.blob:
            keep[e.path] = e.blob
        else:
            pending.append(e)
    written.to_judge = len(pending)
    if inline_limit is not None and len(pending) > inline_limit:
        return None
    contents: dict = {}
    sizes = {e.blob: e.size or 0 for e in pending}
    for batch in _batches(pending, sizes):
        got = blobs.contents(run, [e.blob for e in batch])
        for e in batch:
            data = got.get(e.blob, b"")
            is_binary = b"\0" in data[:BINARY_PROBE]
            if is_binary:
                binary.add(e.blob)
                if not take_binaries:
                    left.append((e.path, BINARY))
                    continue
            notes_path = f"{rel_dir}/{e.path}"
            hits = judge.scan(blobs.text(data), notes_path, allow)
            if hits:
                left.append((e.path, hits[0].rule))
                continue
            cache[notes_path] = e.blob
            keep[e.path] = e.blob
            contents[e.blob] = data
    return _Judged(keep, left, contents)


def _catalogue(places, rows, allow, written: Written) -> list[dict]:
    """Step 5's catalogue: every listed row, each value judged at the marker's path."""
    out = []
    for row in rows:
        if not row.listed or row.problem:
            continue
        state = export_state.read(row.name)
        origin = origin_url(row.clone)
        entry = {"name": row.name, "repo": github_repo(origin),
                 "url": session_url(row, origin), "project": state["project"],
                 "made": state["made"]}
        bad = None
        for key in ("name", "repo", "url", "project"):
            value = entry[key]
            if value:
                hits = judge.scan(value, MARKER, allow)
                if hits:
                    bad = (key, hits[0].rule)
                    break
        if bad:
            written.lines.append(f"catalogue: row {row.name} left out: its {bad[0]} holds "
                                 f"{bad[1]}")
            continue
        out.append(entry)
    return out


def _same_marker(old: dict | None, new: dict) -> bool:
    if old is None:
        return False

    def plain(marker):
        out = {k: v for k, v in marker.items() if k not in ("made", "source")}
        out["catalogue"] = [{k: v for k, v in row.items() if k != "made"}
                            for row in marker.get("catalogue") or ()
                            if isinstance(row, dict)]
        return out

    return plain(old) == plain(new)


def _read_marker(clone: str) -> dict | None:
    try:
        data = json.loads(Path(clone, MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _tracked(clone_run) -> dict[str, str]:
    """The clone's index: path -> blob id."""
    out = {}
    for item in _out(clone_run, "ls-files", "-s", "-z").split(b"\0"):
        if not item:
            continue
        meta, _, name = item.partition(b"\t")
        out[os.fsdecode(name)] = meta.decode("ascii").split()[1]
    return out


def _modified(clone_run) -> set[str]:
    data = _out(clone_run, "diff-files", "--name-only", "-z")
    return {os.fsdecode(x) for x in data.split(b"\0") if x}


def _tip_files(clone_run) -> dict[str, str]:
    """The clone's tip under `notes/`: path relative to `notes/` -> blob id."""
    if _try(clone_run, "rev-parse", "-q", "--verify", "HEAD^{commit}") is None:
        return {}
    prefix = NOTES + "/"
    return {e.path[len(prefix):]: e.blob for e in list_tree(clone_run, "HEAD")
            if e.path.startswith(prefix)}


def _history(tip: dict, keep: dict, held: set, tip_dir: str, rel_dir: str) -> list[str]:
    """The paths the clone's tip held that the pass took out while the notes folder they
    were written from still holds them, less any whose content the export still
    carries. A tip path is still carried when the notes-repo file it was written from
    (`tip_dir/p`) is one the pass keeps (`rel_dir/q`)."""
    def at(base_dir: str, p: str) -> str:
        return f"{base_dir}/{p}" if base_dir else p

    carried = {at(rel_dir, q) for q in keep}
    kept = set(keep.values())
    return sorted(p for p, blob in tip.items()
                  if at(tip_dir, p) not in carried and p in held and blob not in kept)


def _write_tree(clone: str, keep: dict, modes: dict, contents: dict, notes_run,
                clone_run) -> bool:
    """Step 4: the clone's work tree made to equal `keep` (plus the marker, left as it
    is). True when anything was written or removed."""
    from moxi import files

    from . import blobs

    changed = False
    want = {f"{NOTES}/{p}" for p in keep} | {MARKER}
    top = Path(clone)
    for here, dirs, names in os.walk(top, topdown=True):
        rel_here = os.path.relpath(here, top).replace(os.sep, "/")
        rel_here = "" if rel_here == "." else rel_here + "/"
        if not rel_here:
            dirs[:] = [d for d in dirs if d != ".git"]
            names = [n for n in names if n != ".git"]
        for d in list(dirs):
            full = Path(here, d)
            if full.is_symlink():
                full.unlink()
                dirs.remove(d)
                changed = True
        for n in names:
            if rel_here + n not in want:
                Path(here, n).unlink()
                changed = True
    for here, dirs, names in os.walk(top, topdown=False):
        if Path(here) == top or ".git" in Path(here).relative_to(top).parts[:1]:
            continue
        if not os.listdir(here):
            os.rmdir(here)
    tracked = _tracked(clone_run)
    modified = _modified(clone_run)
    need = []
    for path, blob in sorted(keep.items()):
        target = f"{NOTES}/{path}"
        full = top.joinpath(*target.split("/"))
        if (tracked.get(target) == blob and target not in modified
                and full.is_file() and not full.is_symlink()):
            continue
        need.append((path, blob, full))
    missing = [blob for _, blob, _ in need if blob not in contents]
    if missing:
        contents = dict(contents)
        contents.update(blobs.contents(notes_run, missing))
    for path, blob, full in need:
        parent = full.parent
        for anc in reversed([parent, *parent.parents]):
            if anc == top or top not in anc.parents:
                continue
            if anc.is_symlink() or (anc.exists() and not anc.is_dir()):
                anc.unlink()
        parent.mkdir(parents=True, exist_ok=True)
        if full.is_dir() and not full.is_symlink():
            import shutil

            shutil.rmtree(full)
        files.atomic_write(full, contents[blob],
                           mode=0o755 if modes.get(path) == "100755" else 0o644)
        changed = True
    return changed


def write(row, *, rows=None, places=None, inline: bool = False,
          windows: bool | None = None, fold_case: bool | None = None) -> Written:
    """Steps 1 to 5 for `row` (an `exports.Row`). Never raises for the row's own
    failure: a `Written` in state `refused` or `failed` says why."""
    from moxi_secrets import SetUnavailable

    from . import blobs

    written = Written(name=row.name, state="written")
    try:
        _write(row, written, rows=rows, places=places, inline=inline, windows=windows,
               fold_case=fold_case)
    except Refusal as exc:
        written.state, written.reason = exc.state, exc.reason
    except SetUnavailable as exc:
        written.state, written.reason = "refused", f"a set notes judges with can't run: {exc}"
    except blobs.GitError as exc:
        written.state, written.reason = "failed", f"git: {exc}"
    except OSError as exc:
        written.state, written.reason = "failed", f"{exc.filename or 'a file'}: {exc.strerror}"
    return written


def _write(row, written: Written, *, rows, places, inline, windows, fold_case) -> None:
    from . import blobs
    from .setup import where

    places = places or _settings.read()
    settings = places.settings
    rows = exports.rows(places=places) if rows is None else rows
    # Step 1.
    if row.problem:
        raise Refusal("refused", row.problem)
    row_dir, why = exports.notes_dir_of(row, places)
    if row_dir is None:
        raise Refusal("refused", why)
    problem = exports.dir_problem(row_dir, places)
    if problem:
        raise Refusal("refused", problem)
    found = where(places.root)
    if not found.is_top:
        raise Refusal("refused", f"the notes root {places.root} is no git work tree's top, "
                                 "so it has no snapshots to export")
    rel_dir = exports.relative(row_dir, places)
    written.rel_dir = rel_dir
    check_clone(row.clone)
    notes_run = _git(places.root)
    clone_run = _git(row.clone)
    source = _try(notes_run, "rev-parse", "-q", "--verify", "HEAD^{commit}")
    if not source:
        raise Refusal("refused", "the notes repo has no commit yet; take a snapshot first")
    written.source = source
    # Step 2.
    try:
        entries = list_tree(notes_run, f"{source}:{rel_dir}")
    except Exception:  # noqa: BLE001 - git names no tree there
        raise Refusal("refused", f"the folder {rel_dir} is not in the notes repo's last "
                                 "snapshot") from None
    nested = other_dirs(row, row_dir, places, rows)
    globs = [glob_regex(g) for g in row.exclude]
    cap = judge.max_bytes(settings)
    limit_bytes = exports.max_file_bytes(row, settings)
    left: list = []
    candidates = []
    modes = {}
    for e in entries:
        if _inside(e.path, nested):
            continue
        if any(g.fullmatch(e.path) for g in globs):
            left.append((e.path, EXCLUDED))
        elif e.mode == "120000":
            left.append((e.path, SYMLINK))
        elif e.mode == "160000" or e.kind != "blob":
            left.append((e.path, SUBMODULE))
        elif e.size is not None and e.size > cap:
            left.append((e.path, judge.TOO_LARGE))
        elif limit_bytes is not None and e.size is not None and e.size > limit_bytes:
            left.append((e.path, OVER_LIMIT))
        else:
            candidates.append(e)
            modes[e.path] = e.mode
    # Step 3.
    fp = fingerprint(places.root, found.common_dir, settings)
    state = export_state.read(row.name)
    cache = dict(state["clean"]) if fp is not None and state["fingerprint"] == fp else {}
    binary = set(state["binary"])
    allow, problem = judge.allowlist(places.root, found.common_dir)
    if problem:
        written.lines.append(f"judged with no allowances, since {problem}")
    if fp is None:
        written.lines.append("an input of the judge's fingerprint can't be read, so every "
                             "file is judged again")
    limit = int(settings["export.inline_files"]) if inline else None
    judged = _judge(notes_run, candidates, rel_dir, cache=cache, binary=binary,
                    take_binaries=exports.takes_binaries(row, settings), allow=allow,
                    cap=cap, inline_limit=limit, written=written)
    if judged is None:
        written.state = "last-pushed"
        written.reason = (f"{written.to_judge} files to judge, over export.inline_files; "
                          f"run moxi notes export {row.name}")
        return
    left += judged.left
    keep = judged.keep
    # Step 4.
    bad = unwritable(keep, windows=os.name == "nt" if windows is None else windows,
                     fold_case=ignores_case(Path(row.clone, ".git")) if fold_case is None
                     else fold_case)
    for path in sorted(bad):
        left.append((path, UNWRITABLE))
        del keep[path]
    tip_dir = state["tip_dir"] or rel_dir
    if tip_dir == rel_dir:
        held = {e.path for e in entries}
    else:
        try:
            held = {e.path for e in list_tree(notes_run, f"{source}:{tip_dir}")}
        except blobs.GitError:
            held = set()
    written.history = _history(_tip_files(clone_run), keep, held, tip_dir, rel_dir)
    changed = _write_tree(row.clone, keep, modes, judged.contents, notes_run, clone_run)
    export_state.update(row.name, fingerprint=fp,
                        clean={f"{rel_dir}/{p}": b for p, b in keep.items()
                               if cache.get(f"{rel_dir}/{p}") == b},
                        binary=sorted(b for b in binary
                                      if b in {e.blob for e in candidates}))
    written.files = len(keep)
    written.left_out = sorted(left)
    # Step 5.
    catalogue = _catalogue(places, rows, allow, written)
    marker = {"format": FORMAT, "name": row.name, "made": _now(), "source": source,
              "files": len(keep), "left_out": len(left),
              "include_binaries": exports.takes_binaries(row, settings),
              "catalogue": catalogue}
    for key in ("name",):
        hits = judge.scan(marker[key], MARKER, allow)
        if hits:
            raise Refusal("refused", f"the marker's {key} holds {hits[0].rule}; rename the "
                                     "row")
    text = json.dumps(marker, indent=1) + "\n"
    hits = judge.scan(text, MARKER, allow)
    if hits:
        raise Refusal("refused", f"the marker holds {hits[0].rule} line {hits[0].line}")
    export_state.save_catalogue(catalogue)
    if changed or not _same_marker(_read_marker(row.clone), marker):
        from moxi import files

        files.atomic_write(Path(row.clone, MARKER), text.encode("utf-8"))
        changed = True
    written.changed = changed


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())  # noqa: MX7 -- a stored UTC stamp


# -- steps 6 and 7 ----------------------------------------------------------------------

#: A row's committer spec is named this prefix and the row's name.
SPEC_PREFIX = "notes/export."
#: The export's prepare step.
PREPARE = "moxi_notes.export:prepare"
#: Seconds a pass waits for the committer's lock on the clone; the row's lock is held.
COMMIT_WAIT_S = 30.0
#: The most commits one pass makes before its push: repo's committer stages a bounded
#: number of paths a commit, and the rest waits for the next.
COMMIT_PASSES = 100
#: The `Ran` states: what `export` and `--json` report per row.
STATES = ("done", "clean", "last-pushed", "refused", "failed")


@dataclass
class Ran:
    """One row's whole pass. `state` is one of `STATES`; `left_out` holds `(path, rule)`
    per file left out, paths relative to the folder (a path the committer dropped outside
    `notes/` keeps its clone path); `history` the files this pass took out that stay in
    the remote's history; `repo` and `url` what a session reaches when the remote holds a
    pushed export, else None; `committer_ran` True once repo's committer ran the pass
    (so its records hold a failure); `line` the one line, `lines` every line after it."""

    name: str
    state: str = "failed"
    reason: str = ""
    repo: str | None = None
    url: str | None = None
    files: int = 0
    left_out: list = field(default_factory=list)
    history: int = 0
    commit: str | None = None
    pushed: bool = False
    committer_ran: bool = False
    line: str = ""
    lines: list = field(default_factory=list)

    def as_dict(self) -> dict:
        out = dict(self.__dict__)
        for key in ("reason", "pushed", "committer_ran", "lines"):
            del out[key]
        out["left_out"] = [{"path": p, "rule": r} for p, r in self.left_out]
        return out


def export_spec(row, settings, *, push: bool = True):
    """Row `row`'s committer spec: the whole clone, the snapshot's author, no cadence, a
    push to `origin` on every pass that is ahead (or none), files capped at `max_mib`."""
    from moxi_repo.api import Spec

    from . import spec as _spec

    return Spec(name=SPEC_PREFIX + row.name, root=Path(row.clone), paths=(".",),
                author=_spec.author(settings), min_interval_s=0, prepare=PREPARE,
                push="origin" if push else None, push_backoff_s=0,
                max_bytes=int(settings["max_mib"]) * judge.MIB)


def exit_code(rans) -> int:
    """1 when a row failed, 3 when one was refused, else 0."""
    states = {r.state for r in rans}
    if "failed" in states:
        return 1
    return 3 if "refused" in states else 0


def remote_name(row, origin: str | None) -> str:
    """How a line names the export's remote: its GitHub `owner/name`, else its URL with
    credentials out."""
    return github_repo(origin) or strip_credentials(origin or row.url or row.clone)


def run(row, *, push: bool = True, inline: bool = False, rows=None, places=None,
        wait_s: float = 0, own_root=None, windows: bool | None = None,
        fold_case: bool | None = None) -> Ran:
    """The whole pass for `row` under its own lock, waiting `wait_s` for it. Never raises
    for the row's own failure: a `Ran` in state `refused` or `failed` says why.

    Before the pass it records the row's `project`, the GitHub `owner/name` of the code
    repo it serves, when the row is a checkout's own export: `own_root`'s when given (the
    caller found the row by that checkout), else the project's root's when the row's name
    is a projects key whose notes folder is the row's folder. A row run as a pick is
    never given the session's checkout."""
    from moxi import files
    from moxi.config import ConfigError

    ran = Ran(name=row.name)
    lock = export_state.lock_file(row.name)
    held = False
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
        with files.lock(lock, timeout_s=wait_s):
            held = True
            _run(row, ran, push=push, inline=inline, rows=rows, places=places,
                 windows=windows, fold_case=fold_case, own_root=own_root)
    except (files.LockTimeout, RuntimeError) as exc:
        ran.state = "failed"
        ran.reason = str(exc) if held else f"another export of {row.name} is running"
    except ConfigError as exc:
        ran.state, ran.reason = "failed", f"notes' config can't be read: {exc}"
    except OSError as exc:
        ran.state, ran.reason = "failed", f"{exc.filename or 'a file'}: {exc.strerror}"
    if row.clone and not row.problem:
        _reach(ran, row, origin_url(row.clone))
    ran.line = _head(ran)
    if ran.state in ("done", "clean"):
        _clear_record(row.name)
    return ran


def _run(row, ran: Ran, *, push, inline, rows, places, windows, fold_case,
         own_root) -> None:
    from moxi_repo.api import commit

    places = places or _settings.read()
    if own_root is not None:
        export_state.update(row.name, project=github_repo(origin_url(own_root)))
    else:
        checkout = project_checkout(row, places)
        if checkout is not None:
            export_state.update(row.name, project=github_repo(origin_url(checkout)))
    written = write(row, rows=rows, places=places, inline=inline, windows=windows,
                    fold_case=fold_case)
    ran.files, ran.left_out = written.files, list(written.left_out)
    ran.lines += [f"left out: {p} ({r})" for p, r in written.left_out]
    ran.lines += written.lines
    origin = origin_url(row.clone)
    if written.state != "written":
        ran.state = written.state
        ran.reason = written.reason
        return
    spec = export_spec(row, places.settings, push=push)
    author = _author_problem(spec.author, places)
    if author:
        ran.state, ran.reason = "refused", author
        return
    ran.committer_ran = True
    dropped: set = set()
    committed = False
    result = None
    # Every pass but the last commits without a push; the push goes with the pass that
    # found nothing left, so the remote never holds a part of the copy.
    for _ in range(COMMIT_PASSES):
        result = commit(export_spec(row, places.settings, push=False),
                        wait_s=COMMIT_WAIT_S)
        _take_left(ran, result, dropped)
        if result.status != "committed":
            break
        committed = True
        ran.commit = result.sha
    if result.status == "committed":
        ran.state = "failed"
        ran.reason = (f"paths were still left to commit after {COMMIT_PASSES} commits, so "
                      f"nothing was pushed; run moxi notes export {row.name} again")
        return
    if result.status == "clean" and push:
        result = commit(spec, wait_s=COMMIT_WAIT_S)
        _take_left(ran, result, dropped)
        if result.status == "committed":
            committed = True
            ran.commit = result.sha
    ran.pushed = bool(result.pushed)
    if result.status in ("committed", "clean"):
        export_state.update(row.name, tip_dir=written.rel_dir)
        if result.push_error:
            ran.state, ran.reason = "failed", f"push: {result.push_error}"
        elif committed or result.pushed:
            ran.state = "done"
        else:
            ran.state = "clean"
    elif result.status == "refused":
        ran.state, ran.reason = "refused", result.detail or "the committer refused"
    else:
        ran.state = "failed"
        ran.reason = f"{result.status}: {result.detail}" if result.detail else result.status
    if ran.pushed:
        export_state.update(row.name, made=_now())
    if committed and written.history:
        _keep_history(row.name, origin, len(written.history))
        ran.history = len(written.history)
        ran.lines.append(f"history: {ran.history} files taken out now stay in "
                         f"{remote_name(row, origin)}'s history")


def _take_left(ran: Ran, result, dropped: set) -> None:
    """Add the paths the committer's pass `result` left out to `ran`, each once however
    many passes named it."""
    prefix = NOTES + "/"
    for path, why in result.left:
        if path in dropped:
            continue
        dropped.add(path)
        short = path[len(prefix):] if path.startswith(prefix) else path
        why = why.removeprefix("dropped: ")
        ran.left_out.append((short, why))
        ran.lines.append(f"left out: {short} ({why})")
        if path.startswith(prefix):
            ran.files -= 1


def _author_problem(author, places) -> str | None:
    """Why the snapshot author can't sign an export: a private name in it."""
    from .setup import where

    found = where(places.root)
    allow, _ = judge.allowlist(places.root, found.common_dir)
    hits = judge.scan_names(f"{author[0]} <{author[1]}>", allow)
    if hits:
        return (f"the snapshot author holds {hits[0].rule}; set snapshot.author_name and "
                "snapshot.author_email")
    return None


def _keep_history(name: str, origin: str | None, n: int) -> None:
    remote = strip_credentials(origin or "")
    old = export_state.read(name)["history"] or {}
    files = n + (int(old.get("files") or 0) if old.get("remote") == remote else 0)
    export_state.update(name, history={"remote": remote, "files": files})


def _reach(ran: Ran, row, origin: str | None) -> None:
    """`repo` and `url` when the clone's tracking branch holds a pushed marker."""
    try:
        clone_run = _git(row.clone)
        branch = _try(clone_run, "symbolic-ref", "-q", "--short", "HEAD")
        held = bool(branch) and _try(clone_run, "rev-parse", "-q", "--verify",
                                     f"refs/remotes/origin/{branch}:{MARKER}") is not None
    except OSError:
        held = False
    if held:
        ran.repo, ran.url = github_repo(origin), session_url(row, origin)


def _head(ran: Ran) -> str:
    if ran.state in ("refused", "failed", "last-pushed"):
        word = "last pushed" if ran.state == "last-pushed" else ran.state
        return f"export {ran.name}: {word}: {ran.reason}"
    if ran.pushed:
        tail = "pushed"
    elif ran.state == "done":
        tail = "committed, not pushed"
    else:
        tail = "clean"
    return f"exported {ran.name}: {ran.files} files, {len(ran.left_out)} left out, {tail}"


# -- the rows as a reader sees them -----------------------------------------------------

@dataclass(frozen=True)
class Export:
    """One row as a reader sees it. `folder` is relative to the notes root (a projects
    row's as projects gives it now, or as set when it can't be found); `remote` the
    clone's `origin` URL with any credentials taken out; `repo` its GitHub `owner/name`;
    `url` the HTTPS URL a session clones an own-server export from; `made` the last
    pushed export's time; `problem` what is wrong with the row, or None."""

    name: str
    folder: str  # noqa: MX3 -- interface 2's field, named as the row key it shows
    clone: str
    remote: str | None
    repo: str | None
    url: str | None
    include_binaries: bool
    exclude: tuple[str, ...]
    listed: bool
    made: str | None
    problem: str | None

    def as_dict(self) -> dict:
        out = dict(self.__dict__)
        out["exclude"] = list(self.exclude)
        return out


def describe(row, places) -> Export:
    """`row` (an `exports.Row`) as an `Export`. Never raises for the row's own faults."""
    problem = row.problem
    rel_dir = row.folder
    row_dir, why = exports.notes_dir_of(row, places) if not problem else (None, None)
    if row_dir is not None:
        rel_dir = exports.relative(row_dir, places) or str(row_dir)
    elif why and not problem:
        problem = why
    origin = origin_url(row.clone) if row.clone else None
    return Export(name=row.name, folder=rel_dir, clone=row.clone,
                  remote=strip_credentials(origin) if origin else None,
                  repo=github_repo(origin), url=session_url(row, origin),
                  include_binaries=exports.takes_binaries(row, places.settings),
                  exclude=tuple(row.exclude), listed=row.listed,
                  made=export_state.read(row.name)["made"], problem=problem)


def project_checkout(row, places):
    """The root of the project whose projects key is `row`'s name and whose notes folder
    is the row's folder, or None (no projects, no such key, another folder)."""
    import moxi.modules

    if row.problem or not moxi.modules.available("projects"):
        return None
    loaded = moxi.modules.load("projects", interface=1)
    if not loaded.ok:
        return None
    try:
        project = loaded.api.get(row.name)
    except (loaded.api.NotFound, loaded.api.Unreadable):
        return None
    notes = exports.project_notes(project)
    row_dir, _ = exports.notes_dir_of(row, places)
    if notes is None or row_dir is None or not resolve.same(notes, row_dir):
        return None
    return project.root


@dataclass(frozen=True)
class Exported:
    """One row of an `export` call: `own` is True for the session's own row; `state` one
    of `STATES`; `repo` and `url` what a session reaches when the remote holds a pushed
    export, else None; `left_out` the `(path, rule)` pairs."""

    name: str
    own: bool
    state: str
    repo: str | None
    url: str | None
    line: str
    files: int
    left_out: tuple
    commit: str | None


def export(names=(), *, own_root=None, push: bool = True, inline: bool = False,
           wait_s: float = 0) -> list[Exported]:
    """Run the pass of the row `row_for(own_root)` gives, as the own row, then of each of
    `names`, in order, a name that is the own row once. An unknown name is `refused`.
    Never raises for one row's failure; notes' config or the table that can't be read
    raises `moxi.config.ConfigError`."""
    places = _settings.read()
    rows = exports.rows(places=places)
    by_name = {row.name: row for row in rows}
    order: list = []
    own = None
    if own_root is not None:
        own = row_for(own_root, rows, places)
        if own is not None:
            order.append((own, True))
    for name in dict.fromkeys(names):
        if own is not None and name == own.name:
            continue
        order.append((by_name.get(name) or name, False))
    out = []
    for row, is_own in order:
        if isinstance(row, str):
            reason = f"no export row is named {row}"
            out.append(Exported(row, is_own, "refused", None, None,
                                f"export {row}: refused: {reason}", 0, (), None))
            continue
        ran = run(row, push=push, inline=inline, rows=rows, places=places, wait_s=wait_s,
                  own_root=own_root if is_own else None)
        out.append(Exported(row.name, is_own, ran.state, ran.repo, ran.url, ran.line,
                            ran.files, tuple(ran.left_out), ran.commit))
    return out


# -- after a snapshot -------------------------------------------------------------------

#: The doctor record a pass run after a snapshot leaves when it ends refused or failed
#: before repo's committer ran: `export.<name>`. A later pass of the row that ends done or
#: clean clears it.
RECORD_PREFIX = "export."


def touched_rows(paths, rows, places) -> list:
    """The rows whose export can hold one of `paths`, notes-repo paths `/` separated: a
    path under the row's folder and under no other row's folder inside it, a row with a
    problem included (`exports.claimed_dir`). A row with a problem is never one."""
    row_dirs = []
    for row in rows:
        row_dir = exports.claimed_dir(row, places)
        rel_dir = exports.relative(row_dir, places) if row_dir is not None else None
        if rel_dir:
            row_dirs.append((row, rel_dir))
    out = []
    for row, rel_dir in row_dirs:
        if row.problem:
            continue
        nested = [other for _, other in row_dirs if other.startswith(rel_dir + "/")]
        if any(_inside(path, [rel_dir]) and not _inside(path, nested) for path in paths):
            out.append(row)
    return out


def after_snapshot(paths, *, places=None, wait_s: float = COMMIT_WAIT_S) -> list[Ran]:
    """With `export.after_snapshot` on, the pass of each row `touched_rows` gives for
    `paths`, the paths a snapshot's commit touched, one after another, each waiting up to
    `wait_s` for the row's lock. A pass that ends refused or failed before repo's
    committer ran leaves the doctor record `export.<name>`; one the committer ran leaves
    repo's own records. Never raises: notes' config or the table that can't be read gives
    no pass."""
    from moxi.config import ConfigError

    try:
        places = places or _settings.read()
        if not places.settings["export.after_snapshot"]:
            return []
        rows = exports.rows(places=places)
    except ConfigError:
        return []
    rans = []
    for row in touched_rows(list(paths), rows, places):
        ran = run(row, rows=rows, places=places, wait_s=wait_s)
        if ran.state in ("refused", "failed") and not ran.committer_ran:
            _leave_record(row.name, ran)
        rans.append(ran)
    return rans


def _leave_record(name: str, ran: Ran) -> None:
    from moxi import doctor

    refused = ("Notes refused to export a notes folder after a snapshot, so its copy "
               "is behind")
    failed = "The export of a notes folder after a snapshot failed, so its copy is behind"
    doctor.record(_settings.MODULE, f"the export of {name} after a snapshot ended "
                                    f"{ran.state}: {ran.reason}",
                  key=RECORD_PREFIX + name,
                  problem=refused if ran.state == "refused" else failed,
                  fix_words="Run the export by hand, which says what stops it",
                  fix_command=["moxi", "notes", "export", name])


def _clear_record(name: str) -> None:
    from moxi import doctor

    try:
        doctor.clear(_settings.MODULE, RECORD_PREFIX + name)
    except OSError:
        pass


def remote_label(remote: str | None) -> str:
    """A remote as `list` shows it: GitHub's `owner/name`, else the host, else the path."""
    if not remote:
        return "no origin"
    repo = github_repo(remote)
    if repo:
        return repo
    found = re.match(r"^[a-z][a-z0-9+.-]*://(?:[^@/]+@)?([^/:]+)", remote)
    if found:
        return found.group(1)
    found = re.match(r"^(?:[^@/]+@)?([^/:]+):", remote)
    if found and len(found.group(1)) > 1:
        return found.group(1)
    return remote


def row_for(path, rows, places, *, override=None):
    """The row whose folder is the notes directory notes gives for `path`, or None."""
    from .resolve import notes_dir

    found = notes_dir(path, override=override).dir
    if found is None:
        return None
    for row in rows:
        if row.problem:
            continue
        row_dir, _ = exports.notes_dir_of(row, places)
        if row_dir is not None and resolve.same(row_dir, found):
            return row
    return None


def prepare(ctx):
    """The export's prepare step for a `moxi_repo` `PrepareContext` of the spec
    `notes/export.<name>`; a `Prepared`. It refuses the pass when it can judge nothing:
    no such row, notes' config unreadable, a set that can't run, a git call that fails."""
    from moxi.config import ConfigError
    from moxi_repo.api import Prepared
    from moxi_secrets import SetUnavailable

    from . import blobs

    name = ctx.spec[len(SPEC_PREFIX):] if ctx.spec.startswith(SPEC_PREFIX) else ""
    try:
        drop, problem = _prepared(ctx, name)
    except Refusal as exc:
        return Prepared(refuse=exc.reason)
    except SetUnavailable as exc:
        return Prepared(refuse=f"a set notes judges with can't run: {exc}")
    except ConfigError as exc:
        return Prepared(refuse=f"notes' config can't be read: {exc}")
    except blobs.GitError as exc:
        return Prepared(refuse=f"the staged files could not be judged: {exc}")
    tail = f"; judged with no allowances, since {problem}" if problem else ""
    return Prepared(drop=[(path, why + tail) for path, why in drop])


def _prepared(ctx, name: str):
    from . import blobs
    from .setup import where

    places = _settings.read()
    row = exports.find(name, places=places) if name else None
    if row is None:
        raise Refusal("refused", f"no export row is named {name or ctx.spec}")
    if row.problem:
        raise Refusal("refused", row.problem)
    row_dir, why = exports.notes_dir_of(row, places)
    if row_dir is None:
        raise Refusal("refused", why)
    rel_dir = exports.relative(row_dir, places)
    settings = places.settings
    found = where(places.root)
    fp = fingerprint(places.root, found.common_dir, settings)
    state = export_state.read(name)
    cache = state["clean"] if fp is not None and state["fingerprint"] == fp else {}
    allow, problem = judge.allowlist(places.root, found.common_dir)
    take = exports.takes_binaries(row, settings)
    cap = judge.max_bytes(settings)
    limit_bytes = exports.max_file_bytes(row, settings)
    drop: list = []
    pending = []
    prefix = NOTES + "/"
    for change in ctx.changes:
        if not change.blob:
            continue
        if change.path == MARKER:
            notes_path = MARKER
        elif change.path.startswith(prefix):
            notes_path = f"{rel_dir}/{change.path[len(prefix):]}"
            if cache.get(notes_path) == change.blob:
                continue
        else:
            drop.append((change.path, "notes/not-exported"))
            continue
        pending.append((change.path, notes_path, change.blob))
    got, big = blobs.read(ctx.git, [blob for _, _, blob in pending], max_bytes=cap)
    for path, notes_path, blob in pending:
        if blob in big:
            drop.append((path, judge.too_large(big[blob], cap).words()))
            continue
        data = got.get(blob)
        if data is None:
            drop.append((path, "notes/not-a-file"))
            continue
        if not take and b"\0" in data[:BINARY_PROBE]:
            drop.append((path, BINARY))
            continue
        if limit_bytes is not None and path != MARKER and len(data) > limit_bytes:
            drop.append((path, OVER_LIMIT))
            continue
        hits = judge.scan(blobs.text(data), notes_path, allow)
        if hits:
            drop.append((path, judge.words(hits)))
    return drop, problem


__all__ = ["MARKER", "FORMAT", "NOTES", "UNWRITABLE", "BINARY", "SYMLINK", "SUBMODULE",
           "EXCLUDED", "OVER_LIMIT", "Refusal", "Written", "write", "fingerprint", "check_clone",
           "github_repo", "strip_credentials", "origin_url", "session_url", "glob_regex",
           "unwritable", "windows_refuses", "ignores_case", "list_tree", "other_dirs",
           "SPEC_PREFIX", "PREPARE", "COMMIT_WAIT_S", "COMMIT_PASSES", "STATES", "Ran",
           "export_spec", "exit_code", "remote_name", "run", "prepare", "Export",
           "describe", "remote_label", "row_for", "project_checkout", "Exported", "export",
           "RECORD_PREFIX", "touched_rows", "after_snapshot"]
