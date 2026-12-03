"""The secrets scan of loadout's push: the added lines of the commits a push would send, and
of what a committer pass stages.

- `outgoing_lines(git, rev, tip)` reads every commit reachable from `rev` and not from
  `tip` (every commit reachable from `rev` when `tip` is None), oldest first, each with
  the lines it sends as `(path, line number, text)`: the lines it adds, then its author
  and committer lines at the path `AUTHOR` (line 1 the author, line 2 the committer, each
  `name <email>`, as notes' push gate reads them), its message at the path `MESSAGE`, a
  line each, and the path of each file it adds at the path `PATH` (line N the Nth new
  file, in git's path order). A merge's added lines and files are those it adds against
  every parent, so a merge brings in only what it wrote itself, such as a resolved
  conflict; the merged branch's own commits are read on their own.
- `staged_lines(git, pathspec, paths)` reads the lines the index adds against `HEAD`
  under one literal pathspec, and the path of each file it adds at `PATH`, keeping only
  the files in `paths`.
- `scan(lines, sets, allow, *, commit)` runs secrets' `scan_lines` over one commit's (or
  the index's) lines and gives each hit as a `Hit`: the commit, the path, the line, the
  rule and the hit's fingerprint, never the text that matched.

`git(*args, stdin_data=None)` runs git in the work tree and returns the finished process
with `stdout` as bytes; a git call that fails raises `ScanError` with git's last line.
Every read ignores `refs/replace/*` and the user's diff drivers and text conversions, so
it reads the objects a push sends.

Standard library only at import; secrets is passed in by the caller.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: The path a commit's author and committer lines are scanned at, as notes' push gate
#: scans them, so one allowlist line keeps a name in either.
AUTHOR = "@author"
#: The path a commit's message is scanned at.
MESSAGE = "@message"
#: The path the names of the files a commit adds are scanned at.
PATH = "@path"
#: git's own option that makes a read ignore `refs/replace/*`.
NO_REPLACE = "--no-replace-objects"
#: The patch every read asks for: added lines only, no renames, binary read as text.
DIFF_FLAGS = ("--unified=0", "--no-renames", "--text", "--no-textconv", "--no-ext-diff",
              "--no-color", "--no-relative", "--src-prefix=a/", "--dst-prefix=b/")

_HUNK = re.compile(rb"@@ -[0-9]+(?:,([0-9]+))? \+([0-9]+)(?:,([0-9]+))? @@")
_ESCAPES = {ord("a"): 7, ord("b"): 8, ord("t"): 9, ord("n"): 10, ord("v"): 11,
            ord("f"): 12, ord("r"): 13, ord('"'): 34, ord("\\"): 92}


class ScanError(Exception):
    """A read the scan needs failed: a git call, or text git wrote that isn't a patch."""


@dataclass(frozen=True)
class Hit:
    """One hit: `commit` is the commit's full id, or None for a staged line; `rule` is
    `<set>/<rule id>`; `fingerprint` is secrets' `sha256:` and 16 hex digits of the
    matched text, which an allowlist line takes."""

    commit: str | None
    path: str
    line: int
    rule: str
    fingerprint: str

    def words(self) -> str:
        """`<commit's 12> <path> line <n> <rule>`, or `staged <path> ...` for the index;
        `<commit's 12> author <rule>` (or `committer`), `<commit's 12> message line <n>
        <rule>` for a commit's own lines, and `<commit's 12> path <n> <rule>` (or `staged
        path <n> ...`) for the name of the Nth file it adds."""
        where = self.commit[:12] if self.commit else "staged"
        if self.path == AUTHOR:
            return f"{where} {'author' if self.line == 1 else 'committer'} {self.rule}"
        if self.path == MESSAGE:
            return f"{where} message line {self.line} {self.rule}"
        if self.path == PATH:
            return f"{where} path {self.line} {self.rule}"
        return f"{where} {self.path} line {self.line} {self.rule}"

    def as_dict(self) -> dict:
        return {"commit": self.commit, "path": self.path, "line": self.line,
                "rule": self.rule, "fingerprint": self.fingerprint}


# -- reading a patch ------------------------------------------------------------------------

def _unquote(data: bytes) -> bytes:
    """Git's C-quoted name at the start of `data`, without its quotes."""
    out = bytearray()
    i = 1
    while i < len(data):
        c = data[i]
        if c == 34:
            return bytes(out)
        if c == 92 and i + 1 < len(data):
            nxt = data[i + 1]
            if 48 <= nxt <= 55:
                out.append(int(data[i + 1:i + 4], 8))
                i += 4
                continue
            if nxt not in _ESCAPES:
                break
            out.append(_ESCAPES[nxt])
            i += 2
            continue
        out.append(c)
        i += 1
    raise ScanError("a quoted path in git's diff has no closing quote")


def _diff_path(rest: bytes) -> str:
    """The path of a `diff --git a/P b/P` line, from what follows `diff --git `. Renames
    are off, so both sides name the same path; that is how an unquoted name with spaces
    splits."""
    if rest.startswith(b'"'):
        name = _unquote(rest)
        if not name.startswith(b"a/"):
            raise ScanError("git's diff names a path without its a/ prefix")
        path = name[2:]
    else:
        size, odd = divmod(len(rest) - 5, 2)
        path = rest[2:2 + size]
        if odd or rest != b"a/" + path + b" b/" + path:
            raise ScanError("git's diff names two different paths for one file")
    return path.decode("utf-8", "surrogateescape")


def parse_patch(data: bytes) -> list[tuple[str, int, str]]:
    """The added lines of a patch made with `DIFF_FLAGS`, as `(path, line number, text)`.
    Lines outside a file's patch are passed over."""
    out: list[tuple[str, int, str]] = []
    path: str | None = None
    lines = data.split(b"\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if line.startswith(b"diff --git "):
            path = _diff_path(line[len(b"diff --git "):])
            continue
        if path is None:
            continue
        hunk = _HUNK.match(line)
        if hunk is None:
            continue
        old = 1 if hunk.group(1) is None else int(hunk.group(1))
        number = int(hunk.group(2))
        new = 1 if hunk.group(3) is None else int(hunk.group(3))
        # The counts say how many lines follow, so a line whose text looks like a header
        # is still read as text.
        while (old or new) and i < len(lines):
            body = lines[i]
            i += 1
            if body.startswith(b"\\"):
                continue
            if body.startswith(b"-"):
                old -= 1
            elif body.startswith(b"+"):
                out.append((path, number, body[1:].decode("utf-8", "surrogateescape")))
                number += 1
                new -= 1
            else:
                old, new, number = old - 1, new - 1, number + 1
    return out


def new_paths(data: bytes) -> list[str]:
    """The paths of the files a patch made with `DIFF_FLAGS` adds, in its order. A patch's
    body lines each start with a mark, so no body line reads as a header."""
    out: list[str] = []
    path: str | None = None
    for line in data.split(b"\n"):
        if line.startswith(b"diff --git "):
            path = _diff_path(line[len(b"diff --git "):])
        elif path is not None and line.startswith(b"new file mode "):
            out.append(path)
            path = None
        elif line.startswith(b"@@ "):
            path = None
    return out


def path_lines(paths, keep=None) -> list[tuple[str, int, str]]:
    """Each of `paths` at `PATH`, line N the Nth; those `keep` lacks left out, their
    numbers kept."""
    return [(PATH, n, path) for n, path in enumerate(paths, 1)
            if keep is None or path in keep]


# -- what a push sends ----------------------------------------------------------------------

def _checked(git, *args: str, stdin_data: str | None = None) -> bytes:
    done = git(NO_REPLACE, *args, stdin_data=stdin_data)
    if done.returncode != 0:
        err = done.stderr if isinstance(done.stderr, str) else (done.stderr or b"").decode(
            "utf-8", "replace")
        last = [x.strip() for x in err.splitlines() if x.strip()]
        raise ScanError(f"git {args[0]} failed: {last[-1] if last else done.returncode}")
    return done.stdout


def outgoing(git, rev: str, tip: str | None) -> list[str]:
    """The commits reachable from `rev` and not from `tip`, oldest first."""
    out = _checked(git, "rev-list", "--reverse", rev, *([f"^{tip}"] if tip else []))
    return out.decode("ascii").split()


def commit_lines(git, commits) -> dict[str, list[tuple[str, int, str]]]:
    """Each commit's author and committer lines at `AUTHOR` and message lines at
    `MESSAGE`, by commit id."""
    if not commits:
        return {}
    out = _checked(git, "log", "--no-walk=unsorted", "--stdin", "-z", "--no-show-signature",
                   "--encoding=UTF-8", "--format=%H%x00%an <%ae>%x00%cn <%ce>%x00%B",
                   stdin_data="\n".join(commits) + "\n")
    fields = out.decode("utf-8", "surrogateescape").split("\0")
    found: dict[str, list[tuple[str, int, str]]] = {}
    for i in range(0, len(fields) - 3, 4):
        sha, author_line, committer_line, message = fields[i:i + 4]
        found[sha.strip()] = [(AUTHOR, 1, author_line), (AUTHOR, 2, committer_line),
                              *((MESSAGE, n, text) for n, text in
                                enumerate(message.rstrip("\n").split("\n"), 1))]
    missing = [sha for sha in commits if sha not in found]
    if missing:
        raise ScanError(f"git log gave no author or message for {missing[0][:12]}")
    return found


def outgoing_lines(git, rev: str, tip: str | None) -> list[tuple[str, list]]:
    """Each outgoing commit's id with the lines it sends. See the module's docs."""
    commits = outgoing(git, rev, tip)
    if not commits:
        return []
    out = _checked(git, "log", "--no-walk=unsorted", "--stdin", "-p", "--root",
                   "--no-show-signature", "--format=format:%x00%H %P",
                   "--diff-merges=first-parent", *DIFF_FLAGS,
                   stdin_data="\n".join(commits) + "\n")
    per_commit: dict[str, tuple[list[str], list, list[str]]] = {}
    for chunk in re.split(rb"(?m)^\x00", out):
        if not chunk.strip():
            continue
        first, _, patch = chunk.partition(b"\n")
        sha, *parents = first.decode("ascii").split()
        per_commit[sha] = (parents, parse_patch(patch), new_paths(patch))
    done = []
    for sha in commits:
        parents, lines, paths = per_commit.get(sha, ([], [], []))
        keep = set(paths)
        for parent in parents[1:]:
            diff = _checked(git, "diff", *DIFF_FLAGS, parent, sha, "--")
            added = {(path, n) for path, n, _ in parse_patch(diff)}
            lines = [t for t in lines if (t[0], t[1]) in added]
            keep &= set(new_paths(diff))
        done.append((sha, [*lines, *path_lines(paths, keep)]))
    own = commit_lines(git, commits)
    return [(sha, [*lines, *own[sha]]) for sha, lines in done]


def staged_lines(git, pathspec: str, paths) -> list[tuple[str, int, str]]:
    """The lines the index adds against `HEAD` (the empty tree on an unborn branch) under
    the literal `pathspec`, then the path of each file it adds at `PATH`, for the files in
    `paths` alone."""
    keep = set(paths)
    out = _checked(git, "diff", "--cached", *DIFF_FLAGS, "--", pathspec)
    return [*(t for t in parse_patch(out) if t[0] in keep), *path_lines(new_paths(out), keep)]


def scan(lines, sets, allow, *, commit: str | None, scan_lines) -> list[Hit]:
    """The hits in one commit's (or the index's) added lines that `allow` doesn't keep.
    `scan_lines` is secrets' function; it raises `SetUnavailable` when a set can't run and
    `ValueError` for a set name it doesn't know."""
    if not lines:
        return []
    return [Hit(commit, h.path, h.line, f"{h.hit.set}/{h.hit.rule}", h.hit.fingerprint)
            for h in scan_lines(lines, sets, allow=allow)]


__all__ = ["AUTHOR", "MESSAGE", "PATH", "NO_REPLACE", "DIFF_FLAGS", "ScanError", "Hit",
           "parse_patch", "new_paths", "path_lines", "outgoing", "commit_lines",
           "outgoing_lines", "staged_lines", "scan"]
