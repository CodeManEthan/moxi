"""`moxi memory export`: one project's past sessions, redacted again, written to a folder
that is a git clone of a private repo kept for that project.

**Which sessions.** Only sessions whose working folder was inside the project's root, so
no other project's transcripts reach the export, whatever the projects' folder names. A
session's folder is the one the session table records at ingest (`table.Row.cwd`); for a
session that ran in a linked worktree, its place in the main work tree (`main_cwd`), so a
worktree of the root's repo counts as inside, even once it is removed. A label never picks
sessions. Left out, and counted:

- a session the table records no folder for (one indexed before memory recorded it;
  `moxi memory reindex` fills them);
- a session in a nested project: one whose folder is inside another root of
  `export.dirs` that is itself inside this root (the nearest root takes it), or inside a
  git work tree nested in this root;
- a session launched as `scratch` or `child`, which default search leaves out too;
- a fork whose fork point can't be read (below);
- a session whose id can't be a file name as it stands (`SAFE_ID`), or that the
  redaction would change.

**A fork's own turns.** A session launched as a `fork` holds a copy of the turns of the
session it forked, and those keep the parent's earlier times. So a fork contributes only
the rows and tails whose `time` is at or after its own first launch: the launcher's
`fork_points` (interface 6) gives when it wrote the fork's first launch row, a resumed
fork's included, and the export compares that time, in epoch seconds, with each stored
`time`, keeping one equal to it. A row with no time is left out of a fork. The cutoff is
when the launcher wrote the row, not when the harness copied the turns, so parent turns
written between those two moments go out with the fork. With no launcher, one without
interface 6, a launch log it can't read, or a fork it no longer knows, that fork is left
out whole and counted; the export goes on. A fork made by hand inside a harness has no
launch row, records no kind, and is exported whole.

**What is written.** `sessions/<session id>.jsonl`, one JSON line per stored row: tier 1
rows (`tier`, `kind`, `text`, `time`, `harness`, `session_id`, `agent_id`, `turn_id`,
`label`, `writer`) and tier 2 tails (`tier`, `failed`, `text`, `time`, the same ids), each
`key` replaced by a digest of it, since a stored key can hold the transcript's path on
this machine. And `export.json`: the export's format (`FORMAT`), the `redact` version the
index's rows were stored under and the one the export redacted with, the sets it
redacted with, and the root folder's name. The root's full path is never written. A file
is rewritten only when its bytes change, and the file of a session that left the export
is removed, so a commit of the folder carries only what changed.

**The filter.** Every text, and every name the export writes (the root folder's name,
labels and ids), is redacted again with `export.sets`. A hit is redacted in the written
file, not refused, and counted. A set that can't run (secrets' `SetUnavailable`, such as
a `private-names` list that can't be read) stops the export before it writes anything.

**The commit and push.** The export folder is never the project's own checkout, a
folder that holds it, or anywhere in a work tree of its repo (a linked worktree, a bare
repo's worktree included), so the export never goes to the project's own repo. With
the push on, before anything is written, each push address of the folder's `origin`
(`git remote get-url --push --all`) is refused when it is an address of the project's
own repo, fetch or push. An https form and an ssh form of one address are the same,
and so are a trailing slash, a trailing `.git` and another case; a relative local path
(`../proj.git`, `proj.git`) is read, on each side, from the folder git reads it from, the
top of its work tree. It is also refused when that
address reads with no credentials, which is a public repo. The refusal names the
address without its credentials and what to do. A local path is pushed as before. When
a remote host could not be asked, or git couldn't say whether the two folders share a
repo, where `origin` pushes to or which addresses the project's remotes have, the files
are written and nothing is committed or pushed; the result is not ok, its line says why,
and the next export asks again. `--no-push` writes the files and asks nothing about
`origin`. Where nothing is pushed anyway, with `--no-push` or without repo, the export
goes on and a line says what git couldn't say.
With repo installed, the export folder must be the top of a git
work tree, and the export ends with one pass of repo's committer (`SPEC_NAME`), which
commits `export.json` and `sessions` alone and pushes to the clone's `origin`; its line,
retries, lock and doctor record are repo's. `push=False` writes the files only. Without
repo, the export writes the files and says to commit and push them, except an address
of the project's own repo, which is still refused.

The export reads the current index generation, read-only, and memory's session table
beside it; it takes no writer lock. Two exports at once wait on one lock in memory's state
directory.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

from moxi import git

from . import index, labels, links, rows, settings, table

#: The export format this memory writes and reads.
FORMAT = 1
#: The export's description file, at the top of the export folder.
MANIFEST = "export.json"
#: The folder of per-session files inside the export folder.
SESSIONS_DIR = "sessions"
#: A session id the export writes as a file name as it stands.
SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
#: The lock two exports share, in memory's state directory.
EXPORT_LOCK = "export.lock"
#: How long an export waits for another to finish, in seconds.
LOCK_WAIT_S = 60.0
#: The launch kinds an export leaves out, as default search does. A fork is kept from its
#: fork point on, and left out only when that can't be read.
LEFT_KINDS = (table.SCRATCH, table.CHILD)
#: How many characters of a digest a written key keeps.
KEY_CHARS = 32
#: The committer spec's name, and the paths it commits.
SPEC_NAME = "memory/export"
SPEC_PATHS = (MANIFEST, SESSIONS_DIR)
#: The remote the committer pushes the export to.
REMOTE = "origin"
#: The largest file the committer takes, under a git host's own file limit.
MAX_FILE_BYTES = 50 * 1024 * 1024
#: How long the export waits for another committer pass on the folder, in seconds.
COMMIT_WAIT_S = 30.0
#: The line that turns the commit and push on.
REPO_INSTALL = "moxi install memory --with repo"
_PLACEHOLDER = "[REDACTED:"


class Refused(Exception):
    """An export that can't run; the message is the line to show."""


@dataclass(frozen=True)
class Exported:
    """One export's outcome.

    `ok` is false when it was refused (`refused` says why) or, with the push on, when its
    commit or push failed or was held back. `root_name` is the root folder's name as written; `to` is the
    export folder. `sessions` counts the sessions in the export, `written` and `removed`
    the session files written and removed, `redactions` the hits redacted. Left out:
    `no_cwd` (no folder recorded), `nested` (a nested project's), `scratch` (scratch or
    child launches, and forks whose fork point can't be read), `unnamed` (an id that can't be a file name). `commit` is
    repo's line for the commit and push, or None when none ran. `lines` holds every line
    to show, in order.
    """

    ok: bool
    root: str | None = None
    root_name: str | None = None
    to: str | None = None
    sessions: int = 0
    written: int = 0
    removed: int = 0
    redactions: int = 0
    no_cwd: int = 0
    nested: int = 0
    scratch: int = 0
    unnamed: int = 0
    commit: str | None = None
    refused: str | None = None
    lines: tuple[str, ...] = field(default=())

    @property
    def code(self) -> int:
        """The exit code the CLI uses: 0 done, 1 refused or failed."""
        return 0 if self.ok else 1


def _refused(text: str, **known) -> Exported:
    line = f"memory export: refused: {text}"
    return Exported(ok=False, refused=text, lines=(line,), **known)


# -- the root and the folder -----------------------------------------------------------

def _real(path: str | os.PathLike) -> str:
    return os.path.realpath(os.path.expanduser(os.fspath(path)))


def _words(answer: git.Answer) -> str:
    """Why `answer` isn't `ok`, on one line: all git wrote to stderr when it answered, since
    a refusal may end in the command that mends it (`safe.directory`), else `said`."""
    wrote = " ".join(answer.err.decode("utf-8", "replace").split())
    return wrote if answer.answered and wrote else answer.said


def git_top(start: str | os.PathLike) -> git.Answer:
    """git's answer for the top of the work tree `start` is in: `line` is that top."""
    return git.run(start, "rev-parse", "--show-toplevel", tell_no_repo=True)


def project_root(root: str | os.PathLike | None = None, *,
                 cwd: str | os.PathLike | None = None) -> str:
    """The project root an export is for: `root` resolved, else the top of the git work
    tree `cwd` (this process's folder by default) is in. A linked worktree's top stands
    for its main work tree. Raises `Refused`."""
    if root is None:
        start = os.fspath(cwd) if cwd is not None else os.getcwd()
        top = git_top(start)
        how = "run export in the project's checkout, or give --root"
        if top.state == git.NO_REPO:
            raise Refused(f"{start} is in no git work tree; {how}")
        if not top.ok:
            raise Refused(f"git can't say which work tree {start} is in ({_words(top)}); {how}")
        root = top.line
    real = _real(root)
    if not os.path.isdir(real):
        raise Refused(f"{root} is not a folder")
    return _real(labels.main_tree_cwd(real) or real)


def _dirs(config) -> dict[str, str]:
    """`export.dirs` with each root resolved, mapped to its export folder resolved."""
    return {_real(root): _real(out_dir) for root, out_dir in config["export.dirs"].items()}


def export_dir(root: str, config) -> str | None:
    """The export folder `export.dirs` gives project root `root` (resolved), or None."""
    return _dirs(config).get(root)


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _git_common_dir(start: str) -> git.Answer:
    """git's answer for the common git dir of the repo `start` is in, which every worktree
    of one repo shares: `line` is its path, from `start` when it is a relative one."""
    return git.run(start, "rev-parse", "--git-common-dir", tell_no_repo=True)


def _own_checkout(out_dir: str, root: str) -> tuple[bool, str | None]:
    """Whether export folder `out_dir` is project root `root`, holds it, is in a linked
    worktree of the root's repo at a place that is in the root or holds it, or is anywhere
    in a work tree of the root's repo (its common git dir is the root's), where a commit
    would go to the project's own repo; and, when git couldn't say whether the two share a
    repo, so that only the folders were compared, a clause that says so with git's words,
    else None."""
    if _inside(root, out_dir):
        return True, None
    unread = None
    commons = []
    for start in (out_dir, root):
        common = _git_common_dir(start)
        if not common.ok:
            if common.state != git.NO_REPO:
                unread = (f"git couldn't say whether {out_dir} is in a work tree of the "
                          f"project's repo ({_words(common)})")
            break
        commons.append(_real(os.path.join(start, common.line)))
    if len(commons) == 2 and commons[0] == commons[1]:
        return True, None
    main_place = labels.main_tree_cwd(out_dir)
    if main_place is None:
        return False, unread
    main_place = _real(main_place)
    return _inside(main_place, root) or _inside(root, main_place), unread


def _own_checkout_refusal(out_dir: str) -> str:
    return (f"{out_dir} is the project's own checkout, holds it, or is in a work tree of its "
            "repo; clone the project's private export repo in a folder of its own")


def _place(row: table.Row | None) -> str | None:
    """Where a session's folder is: its main work tree place when it ran in a linked
    worktree (recorded, or found on disk now), else its folder; None when none is
    recorded."""
    if row is None or not row.cwd or not os.path.isabs(row.cwd):
        return None
    return os.path.realpath(row.main_cwd or labels.main_tree_cwd(row.cwd) or row.cwd)


def _nested(place: str, root: str, roots: list[str]) -> bool:
    """Whether a session at `place`, inside `root`, belongs to a project nested in it:
    a nearer root of `export.dirs`, or a git work tree between the place and the root."""
    if any(other != root and _inside(other, root) and _inside(place, other)
           for other in roots):
        return True
    search_dir = place
    while search_dir != root and _inside(search_dir, root):
        if os.path.lexists(os.path.join(search_dir, ".git")):
            return True
        parent = os.path.dirname(search_dir)
        if parent == search_dir:
            break
        search_dir = parent
    return False


# -- the filter -------------------------------------------------------------------------

class _Filter:
    """Redacts with the export's sets and counts the hits."""

    def __init__(self, sets: tuple[str, ...]):
        self.sets = sets
        self.hits = 0

    def __call__(self, text):
        if not isinstance(text, str) or not text:
            return text
        done = rows.redact(text, self.sets)
        if done != text:
            self.hits += max(1, done.count(_PLACEHOLDER) - text.count(_PLACEHOLDER))
        return done


def _key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8", "surrogatepass")).hexdigest()[:KEY_CHARS]


def _dump(line: dict) -> str:
    return json.dumps(line, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


# -- the export -------------------------------------------------------------------------

#: An scp-form remote: an optional user, the host, then the path after the colon.
_SCP_FORM = re.compile(r"^(?:[^@\s/]+@)?([A-Za-z0-9._-]+):(?![/\\])(.+)$")


@dataclass(frozen=True)
class _PushPlace:
    """Whether an export may go where `origin` pushes to.

    `refused` is why nothing is written. `held` is why the files are written and
    nothing is committed or pushed. Both empty means the commit and push go ahead, where
    repo is there to run them. `unread` is a line for each thing git couldn't say, for an
    export that pushes nothing itself.
    """

    refused: str | None = None
    held: str | None = None
    unread: tuple[str, ...] = ()


def _host_path(url: str) -> tuple[str, str] | None:
    """The host and path of remote address `url`, or None when it names no remote host.

    The user and a password are dropped, and so is an ssh port. A trailing slash and
    one trailing `.git` are dropped. The host is lower case.
    """
    url = url.strip()
    if not url or any(ch.isspace() for ch in url):
        return None
    if "://" in url:
        scheme, rest = url.split("://", 1)
        if scheme.lower() not in ("http", "https", "ssh", "git"):
            return None
        authority, slash, path = rest.partition("/")
        if not slash or not path.strip("/"):
            return None
        host = authority.rsplit("@", 1)[-1]
        if scheme.lower() in ("ssh", "git"):
            host = host.split(":", 1)[0]
        if not host:
            return None
    else:
        if url[:1] in ("/", "\\", "~", ".") or re.match(r"^[A-Za-z]:", url):
            return None
        found = _SCP_FORM.match(url)
        if found is None:
            return None
        host, path = found.group(1), found.group(2)
    path = path.strip().strip("/")
    if path.lower().endswith(".git"):
        path = path[:-4].rstrip("/")
    if not host or not path:
        return None
    return host.lower(), path


def _shown_address(url: str) -> str:
    """`url` without its credentials, in https form when it names a remote host."""
    found = _host_path(url)
    if found is None:
        return url
    host, path = found
    return f"https://{host}/{path}"


def _rooted(text: str) -> bool:
    """Whether local path `text` is read as it stands, with no folder: an absolute path,
    a `~` one, or a Windows drive path."""
    return text[:1] in ("/", "\\", "~") or re.match(r"^[A-Za-z]:", text) is not None


def _relative(url: str) -> bool:
    """Whether git reads remote address `url` as a relative local path, from a folder: one
    with a leading dot, or one that names no `scheme://` and has no colon before its first
    slash, such as `proj.git` or `remotes/proj.git`."""
    text = url.strip().rstrip("/\\")
    if not text or _rooted(text) or "://" in text:
        return False
    return text[:1] == "." or ":" not in text.split("/", 1)[0]


def _local_key(url: str, base: str | None = None) -> str | None:
    """A local path's resolved form, a relative one read from folder `base`; None when
    `url` is not a local path, or is a relative one and `base` is None."""
    text = url.strip()
    if text.lower().startswith("file://"):
        rest = text[7:]
        if rest.lower().startswith("localhost/"):
            rest = "/" + rest.split("/", 1)[1]
        if not rest.startswith("/"):
            return None
        text = rest
    text = text.rstrip("/\\")
    if not text:
        return None
    if _rooted(text):
        return os.path.realpath(os.path.expanduser(text))
    if base is None or not _relative(text):
        return None
    return os.path.realpath(os.path.join(base, text))


def _same_address(left: tuple[str, str | None], right: tuple[str, str | None]) -> bool:
    """Whether `left` and `right`, each an address and the folder git reads it from (None
    when git couldn't say), name one repo: https and ssh forms match, and so do a trailing
    slash, a trailing `.git` and another case of the path's letters, which the large git
    hosts read as one repo. Two local paths match when they resolve to one path, a
    relative one from its own folder."""
    a, b = _host_path(left[0]), _host_path(right[0])
    if a is not None or b is not None:
        return (a is not None and b is not None
                and (a[0], a[1].casefold()) == (b[0], b[1].casefold()))
    key = _local_key(*left)
    return key is not None and key == _local_key(*right)


def _remote_lines(start: str, *args: str) -> tuple[list[str], str | None]:
    """The lines `git -C start remote args` prints, and None; or no lines and git's words
    when it couldn't say. A folder in no repository and a remote that isn't there have no
    lines by git's own answer."""
    found = git.run(start, "remote", *args, tell_no_repo=True)
    if found.ok:
        return [line.strip() for line in found.text.splitlines() if line.strip()], None
    if found.state == git.NO_REPO or found.code == 2:  # git's exit for no such remote
        return [], None
    return [], _words(found)


def _remote_base(start: str) -> tuple[str | None, str | None]:
    """The folder git reads a relative remote address of `start` from, and None; or None
    and git's words when it couldn't say. It is the top of the work tree `start` is in, and
    for a bare repo the folder git runs in, `start` itself."""
    found = git.run(start, "rev-parse", "--is-bare-repository", "--show-cdup")
    if not found.ok:
        return None, _words(found)
    bare, _, cdup = found.text.replace("\r\n", "\n").partition("\n")
    if bare.strip() == "true":
        return start, None
    return os.path.realpath(os.path.join(start, cdup.strip("\n"))), None


def _with_base(start: str, urls: list[str]) -> tuple[list[tuple[str, str | None]],
                                                      str | None]:
    """Each of `urls`, remote addresses of `start`, with the folder git reads it from,
    asked of git only when one is a relative path; and git's words when it couldn't say
    that folder, else None. Each address keeps None for a folder that wasn't read."""
    base = said = None
    if any(_relative(url) for url in urls):
        base, said = _remote_base(start)
    return [(url, base) for url in urls], said


def _origin_push_urls(out_dir: str) -> tuple[list[tuple[str, str | None]], str | None]:
    """Every push address of `origin` in `out_dir`, git's own answer, each with the folder
    git reads it from (the top of `out_dir`'s work tree, where the push starts); and git's
    words when it couldn't say them, or that folder for a relative one, else None."""
    urls, unread = _remote_lines(out_dir, "get-url", "--push", "--all", REMOTE)
    pairs, said = _with_base(out_dir, urls)
    return pairs, unread or said


def _project_urls(root: str) -> tuple[list[tuple[str, str | None]], str | None]:
    """Every fetch address and every push address of every remote of `root` that git gave,
    each with the folder git reads it from (the top of `root`'s work tree); and git's words
    when it couldn't say them all, or that folder for a relative one, else None."""
    names, unread = _remote_lines(root)
    urls: list[str] = []
    for name in names:
        for args in (("--all", name), ("--push", "--all", name)):
            found, said = _remote_lines(root, "get-url", *args)
            urls += found
            unread = unread or said
    pairs, said = _with_base(root, urls)
    return pairs, unread or said


def _compared_by_place(unread: str) -> str:
    return f"{unread}; only their folders were compared"


def _push_place(out_dir: str, root: str, *, unread: str | None,
                reader: Callable[[str], bool | None] | None) -> _PushPlace:
    """Whether the push addresses of `out_dir`'s `origin` can take this export.

    `unread` is `_own_checkout`'s. `reader` is repo's `reads_anonymously`, or None when the
    export pushes nothing itself (repo is not installed). With a `reader`, anything git
    couldn't say holds the push, and so does None from it for a remote host; a refusal goes
    before both. A local path is not an ask. The reader's own time limit bounds the ask.
    """
    unsure = [] if unread is None else [unread]
    lines = [] if unread is None else [_compared_by_place(unread)]
    by_hand = f"check that {REMOTE} isn't the project's own repo before you push"
    urls, said = _origin_push_urls(out_dir)
    if said is not None:
        unsure.append(f"git couldn't say where {REMOTE} of {out_dir} pushes to ({said})")
        lines.append(f"{unsure[-1]}; {by_hand}")
    if urls:
        own, said = _project_urls(root)
        for url in urls:
            if any(_same_address(url, one) for one in own):
                shown = _shown_address(url[0])
                return _PushPlace(refused=(
                    f"{shown} is an address of the project's own repo; point origin at a "
                    "private export repo of its own, or pass --no-push to write the files "
                    "only"))
        if said is not None:
            unsure.append("git couldn't say which addresses the project's remotes have "
                          f"({said})")
            lines.append(f"{unsure[-1]}; {by_hand}")
    if reader is None:
        return _PushPlace(unread=tuple(lines))
    unasked = None
    for url, _base in urls:
        if _host_path(url) is None:
            continue
        answer = reader(url)
        if answer is True:
            shown = _shown_address(url)
            return _PushPlace(refused=(
                f"{shown} reads with no credentials; point origin at a private repo, "
                "or pass --no-push to write the files only"))
        if answer is None and unasked is None:
            unasked = (f"{_shown_address(url)} could not be asked whether it reads with "
                       "no credentials")
    if unasked is not None:
        unsure.append(unasked)
    if not unsure:
        return _PushPlace()
    return _PushPlace(held="; ".join(unsure) + "; nothing was pushed, and the next export "
                                               "tries again")


def export(root: str | os.PathLike | None = None, *, to: str | os.PathLike | None = None,
           push: bool = True, cwd: str | os.PathLike | None = None,
           env: Mapping[str, str] | None = None) -> Exported:
    """Export one project's sessions (see the module's text). `root` is the project's
    root folder, by default the top of the git work tree `cwd` is in; `to` the export
    folder, by default the root's in `export.dirs`; `push=False` writes the files and
    runs no commit and asks nothing about `origin`. Never raises for a case it refuses:
    the refusal is in the result."""
    from moxi import files
    from moxi.config import ConfigError

    try:
        config = settings.read(env)
        real_root = project_root(root, cwd=cwd)
        out_dir = _real(to) if to is not None else export_dir(real_root, config)
        if out_dir is None:
            raise Refused(f"export.dirs names no export folder for {real_root}; set one "
                          "with moxi config memory, or give --to")
        if not os.path.isdir(out_dir):
            raise Refused(f"{out_dir} is not a folder; clone the project's private export "
                          "repo there first")
        own, unread = _own_checkout(out_dir, real_root)
        if own:
            raise Refused(_own_checkout_refusal(out_dir))
        if _inside(out_dir, real_root) and not os.path.lexists(os.path.join(out_dir, ".git")):
            raise Refused(f"{out_dir} is inside the project and is no git clone of its own")
        repo = links.repo() if push else None
        if repo is not None and repo.ready:
            top = git_top(out_dir)
            how = "clone the project's private export repo there, or give --no-push"
            if not top.ok and top.state != git.NO_REPO:
                raise Refused(f"git can't say whether {out_dir} is the top of a git clone "
                              f"({_words(top)}); {how}")
            if not top.ok or _real(top.line) != out_dir:
                raise Refused(f"{out_dir} is not the top of a git clone; {how}")
        if push:
            reader = (repo.api.reads_anonymously if repo is not None and repo.ready
                      else None)
            place = _push_place(out_dir, real_root, unread=unread, reader=reader)
            if place.refused:
                raise Refused(place.refused)
        else:
            place = _PushPlace(unread=() if unread is None else (_compared_by_place(unread),))
    except Refused as exc:
        return _refused(str(exc))
    except ConfigError as exc:
        return _refused(f"memory's config can't be used: {exc}")
    sets = tuple(config["export.sets"])
    try:
        with files.lock(settings.state_dir(env) / EXPORT_LOCK, timeout_s=LOCK_WAIT_S):
            done = _write(real_root, out_dir, sets, _dirs(config), env)
            if place.held:
                line = f"memory export: not pushed: {place.held}"
                return replace(done, ok=False, lines=(*done.lines, line))
            done = replace(done, lines=(*done.lines, *(f"memory export: {line}"
                                                       for line in place.unread)))
            if repo is not None:
                done = _commit(done, repo)
            return done
    except files.LockTimeout:
        return _refused(f"another export held its lock for {LOCK_WAIT_S:g} s; try again")
    except Refused as exc:
        return _refused(str(exc), root=real_root, to=out_dir)


def _write(root: str, out_dir: str, sets: tuple[str, ...], dirs: dict[str, str],
           env) -> Exported:
    import moxi_secrets
    from moxi import files

    from . import state

    clean = _Filter(sets)
    try:
        clean("probe")  # a set that can't run stops the export before anything is written
    except moxi_secrets.SetUnavailable as exc:
        raise Refused(f"a secrets set can't run, so nothing was written: {exc}") from None
    roots = sorted({root, *dirs})
    try:
        reader = index.open_read(env)
    except index.IndexMissing:
        raise Refused("there is no index yet; run moxi memory ingest first") from None
    except index.IndexUnreadable as exc:
        raise Refused(f"the index can't be read: {exc}") from None
    with reader:
        conn = reader.conn
        with_writer = index.has_writer(conn)
        stored_version = index.stored_redact_version(conn)
        keys = {tuple(k) for k in conn.execute(
            "SELECT DISTINCT harness, session_id FROM rows "
            "UNION SELECT DISTINCT harness, session_id FROM tails")}
        found: dict[tuple[str, str], table.Row] = {}
        if reader.attach_state("state") and _has_cwd(conn):
            for row in table.every_row(conn, "state"):
                found[(row.harness, row.session_id)] = row
        no_cwd = nested = scratch = unnamed = 0
        chosen: dict[str, list[tuple[str, str]]] = {}
        forks: list[tuple[str, str]] = []
        for key in sorted(keys):
            row = found.get(key)
            place = _place(row)
            if place is None:
                no_cwd += 1
                continue
            if not _inside(place, root):
                continue
            if _nested(place, root, roots):
                nested += 1
                continue
            if row.kind in LEFT_KINDS:
                scratch += 1
                continue
            if row.kind == table.FORK:
                forks.append(key)
                continue
            if not _nameable(key[1], clean):
                unnamed += 1
                continue
            chosen.setdefault(key[1], []).append(key)
        cutoffs = fork_cutoffs(sid for _, sid in forks)
        for key in forks:
            if key[1] not in cutoffs:
                scratch += 1
            elif not _nameable(key[1], clean):
                unnamed += 1
            else:
                chosen.setdefault(key[1], []).append(key)
        bodies: dict[str, str] = {}
        try:
            for session_id, harness_keys in sorted(chosen.items()):
                lines = []
                for harness, sid in harness_keys:
                    lines += _session_lines(conn, harness, sid, clean,
                                            with_writer=with_writer,
                                            since=cutoffs.get(sid))
                bodies[f"{session_id}.jsonl"] = "".join(lines)
            root_name = clean(os.path.basename(root) or root)
        except moxi_secrets.SetUnavailable as exc:
            raise Refused(f"a secrets set can't run, so nothing was written: {exc}") from None
    manifest = _dump({"format": FORMAT, "redact_version": stored_version,
                      "export_redact_version": rows.redact_version(), "sets": list(sets),
                      "root_name": root_name})
    sessions_dir = Path(out_dir) / SESSIONS_DIR
    written = removed = 0
    for name, body in sorted(bodies.items()):
        path = sessions_dir / name
        if _differs(path, body):
            files.atomic_write(path, body, mode=0o644)
            written += 1
    if sessions_dir.is_dir():
        for path in sorted(sessions_dir.iterdir()):
            if path.suffix == ".jsonl" and path.name not in bodies and path.is_file():
                path.unlink()
                removed += 1
    if _differs(Path(out_dir) / MANIFEST, manifest):
        files.atomic_write(Path(out_dir) / MANIFEST, manifest, mode=0o644)
    done = Exported(ok=True, root=root, root_name=root_name, to=out_dir,
                    sessions=len(bodies), written=written, removed=removed,
                    redactions=clean.hits, no_cwd=no_cwd, nested=nested, scratch=scratch,
                    unnamed=unnamed)
    return _with_lines(done)


def _nameable(session_id: str, clean: _Filter) -> bool:
    """Whether a session id can be a file name as it stands: `SAFE_ID`, and unchanged by
    the redaction."""
    import moxi_secrets

    try:
        same = clean(session_id) == session_id
    except moxi_secrets.SetUnavailable as exc:
        raise Refused(f"a secrets set can't run: {exc}") from None
    return bool(SAFE_ID.fullmatch(session_id)) and same


def epoch(created_at: str) -> float:
    """A launch row's `created_at` (ISO 8601 text; one with no zone is UTC) as epoch
    seconds, the unit of memory's stored `time`. Raises `ValueError` for text that is no
    such time."""
    moment = datetime.fromisoformat(created_at)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def fork_cutoffs(session_ids: Iterable[str]) -> dict[str, float]:
    """Each fork's cutoff, in epoch seconds, for the forks among `session_ids` whose fork
    point the launcher gives (interface 6); a fork it can't give is not in the result. An
    empty result, never an error, when the launcher is absent, offers no interface 6, or
    can't read its launch log."""
    ids = list(dict.fromkeys(session_ids))
    if not ids:
        return {}
    link = links.launcher_forks()
    if not link.ready:
        return {}
    try:
        points = link.api.fork_points(ids)
    except Exception:  # noqa: BLE001 - an unreadable launch log leaves the forks out
        return {}
    cutoffs = {}
    for sid in ids:
        point = points.get(sid) if isinstance(points, Mapping) else None
        try:
            cutoffs[sid] = epoch(point.created_at)
        except (AttributeError, TypeError, ValueError):
            continue
    return cutoffs


def _commit(done: Exported, repo: links.Link) -> Exported:
    """`done` with its commit and push run through repo's committer, or with the line
    that says why none ran."""
    if not repo.ready:
        why = (f"repo can't be loaded ({repo.reason})" if repo.state == links.FAILING
               else f"{REPO_INSTALL} turns it on")
        line = (f"memory export: not committed: {why}; commit and push {done.to} "
                "yourself")
        return replace(done, lines=(*done.lines, line))
    from moxi import paths

    api = repo.api
    spec = api.Spec(name=SPEC_NAME, root=Path(done.to), paths=SPEC_PATHS,
                    author=("moxi memory", f"memory+{paths.device_id()[:8]}@moxi.invalid"),
                    message=f"memory: export of {done.root_name}", push=REMOTE,
                    max_bytes=MAX_FILE_BYTES)
    result = api.commit(spec, wait_s=COMMIT_WAIT_S)
    line = result.line()
    return replace(done, ok=result.exit_code == 0, commit=line,
                   lines=(*done.lines, line))


def _has_cwd(conn) -> bool:
    return any(column[1] == "main_cwd"
               for column in conn.execute("PRAGMA state.table_info(sessions)"))


def _session_lines(conn, harness: str, session_id: str, clean: _Filter, *,
                   with_writer: bool, since: float | None = None) -> list[str]:
    """The session's stored rows and tails as export lines; with `since`, a fork's
    cutoff, only those whose `time` is at or after it."""
    writer = "writer" if with_writer else "NULL"
    where = "harness = ? AND session_id = ?"
    params: tuple = (harness, session_id)
    if since is not None:
        where += " AND time >= ?"
        params += (since,)
    out = []
    for key, agent, label, when, turn, kind, text, wrote in conn.execute(
            f"SELECT key, agent_id, label, time, turn_id, kind, text, {writer} FROM rows "
            f"WHERE {where} ORDER BY time, key", params):
        out.append(_dump({"tier": 1, "key": _key(key), "harness": harness,
                          "session_id": session_id, "agent_id": clean(agent),
                          "label": clean(label), "time": when, "turn_id": clean(turn),
                          "kind": kind, "text": clean(text), "writer": wrote}))
    for key, label, when, turn, failed, text in conn.execute(
            "SELECT key, label, time, turn_id, failed, text FROM tails "
            f"WHERE {where} ORDER BY time, key", params):
        out.append(_dump({"tier": 2, "key": _key(key), "harness": harness,
                          "session_id": session_id, "label": clean(label), "time": when,
                          "turn_id": clean(turn), "failed": bool(failed),
                          "text": clean(text)}))
    return out


def _differs(path: Path, body: str) -> bool:
    try:
        return path.read_bytes() != body.encode("utf-8")
    except OSError:
        return True


def _with_lines(done: Exported) -> Exported:
    head = (f"memory export: {done.root_name} to {done.to}: {done.sessions} "
            f"session{'s' if done.sessions != 1 else ''} ({done.written} written, "
            f"{done.removed} removed), {done.redactions} "
            f"redaction{'s' if done.redactions != 1 else ''}")
    lines = [head]
    left = []
    if done.no_cwd:
        left.append(f"{done.no_cwd} with no folder recorded (moxi memory reindex "
                    "records them)")
    if done.nested:
        left.append(f"{done.nested} in a nested project")
    if done.scratch:
        left.append(f"{done.scratch} launched as scratch, fork or child")
    if done.unnamed:
        left.append(f"{done.unnamed} whose id can't be a file name")
    if left:
        lines.append("memory export: left out " + "; ".join(left))
    return replace(done, lines=tuple(lines))


__all__ = ["FORMAT", "MANIFEST", "SESSIONS_DIR", "SAFE_ID", "EXPORT_LOCK", "LEFT_KINDS",
           "SPEC_NAME", "SPEC_PATHS", "REMOTE", "REPO_INSTALL",
           "Refused", "Exported", "git_top", "project_root", "export_dir", "epoch",
           "fork_cutoffs", "export"]
