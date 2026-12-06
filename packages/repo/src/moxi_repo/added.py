"""Read the commits or index content a push adds.

``read_added`` is the shared, policy-free read behind modules that judge additions.  It
accepts the git callable of the caller, so a hook keeps its index and environment, and
returns only data: commit headers and messages, added lines, new paths and changed blobs.
It imports no Moxi module and applies no secrets policy.

The callable is ``git(*args, stdin_data=None, binary=True)``.  It returns a completed
process and does not raise for a non-zero git status.  Every read ignores replacement refs,
renames, text conversions and external diff drivers.  A read failure raises ``ReadError``.
"""

from __future__ import annotations

import codecs
import re
from dataclasses import dataclass
from typing import Iterable

#: Git's option that makes every read use the objects a push sends, not replacement refs.
NO_REPLACE = "--no-replace-objects"
#: The common patch flags of the callers whose reads this replaces.
DIFF_FLAGS = (
    "--unified=0",
    "--no-renames",
    "--text",
    "--no-textconv",
    "--no-ext-diff",
    "--no-color",
    "--no-relative",
    "--src-prefix=a/",
    "--dst-prefix=b/",
)
#: The parts an ``Added`` batch can hold.
PARTS = frozenset({"files", "headers", "lines", "message", "paths"})

_HUNK = re.compile(rb"@@ -[0-9]+(?:,([0-9]+))? \+([0-9]+)(?:,([0-9]+))? @@")
_IDENT = re.compile(r"^(.*) <(.*)> [0-9]+ [+-][0-9]{4}$", re.DOTALL)
_ESCAPES = {
    ord("a"): 7,
    ord("b"): 8,
    ord("t"): 9,
    ord("n"): 10,
    ord("v"): 11,
    ord("f"): 12,
    ord("r"): 13,
    ord('"'): 34,
    ord("\\"): 92,
}


class ReadError(Exception):
    """A git read failed, or git returned data that cannot have the promised shape."""


#: The patch readers this replaces called the same failure ``ScanError``.
ScanError = ReadError


class FileChange:
    """One file in a patch: its path, whether it is new, and its added lines."""

    __slots__ = ("path", "new", "lines")

    def __init__(self, path: str, *, new: bool = False):
        self.path = path
        self.new = new
        self.lines: list[tuple[int, str]] = []


@dataclass(frozen=True)
class Added:
    """One commit's additions, or the index's when ``commit`` is ``None``.

    Parts outside the reader's ``want`` are empty.  ``converts`` says whether Git can
    convert the whole commit from its declared encoding, and is set when ``headers`` are
    wanted.  ``paths`` pairs a new path's place in the first diff with its name; a merge
    can therefore leave gaps.  ``files`` pairs a changed path with its new blob id, once
    for each parent against which it changed.
    """

    commit: str | None
    headers: tuple[tuple[str, str], ...] = ()
    message: str = ""
    converts: bool | None = None
    lines: tuple[tuple[str, int, str], ...] = ()
    paths: tuple[tuple[int, str], ...] = ()
    files: tuple[tuple[str, str], ...] = ()


def _unquote(data: bytes) -> bytes:
    """The first C-quoted path in ``data``, without its quotes."""
    out = bytearray()
    i = 1
    while i < len(data):
        char = data[i]
        if char == 34:
            return bytes(out)
        if char == 92:
            if i + 1 >= len(data):
                break
            nxt = data[i + 1]
            if 48 <= nxt <= 55:
                digits = data[i + 1 : i + 4]
                if len(digits) != 3 or any(c < 48 or c > 55 for c in digits):
                    break
                out.append(int(digits, 8))
                i += 4
                continue
            escaped = _ESCAPES.get(nxt)
            if escaped is None:
                break
            out.append(escaped)
            i += 2
            continue
        out.append(char)
        i += 1
    raise ReadError("a quoted path in git's diff has no closing quote")


def _diff_path(rest: bytes) -> str:
    """The one path in the two-sided name after ``diff --git``."""
    if rest.startswith(b'"'):
        name = _unquote(rest)
        if not name.startswith(b"a/"):
            raise ReadError("git's diff names a path without its a/ prefix")
        path = name[2:]
    else:
        size, odd = divmod(len(rest) - 5, 2)
        path = rest[2 : 2 + size]
        if odd or rest != b"a/" + path + b" b/" + path:
            raise ReadError("git's diff names two different paths for one file")
    return path.decode("utf-8", "surrogateescape")


def parse_patch(data: bytes) -> list[FileChange]:
    """Files and added lines from a patch made with ``DIFF_FLAGS``."""
    files: list[FileChange] = []
    current: FileChange | None = None
    records = data.split(b"\n")
    i = 0
    while i < len(records):
        line = records[i]
        i += 1
        if line.startswith(b"diff --git "):
            current = FileChange(_diff_path(line[len(b"diff --git ") :]))
            files.append(current)
            continue
        if current is None:
            continue
        if line.startswith(b"new file mode "):
            current.new = True
            continue
        hunk = _HUNK.match(line)
        if hunk is None:
            continue
        old_count = 1 if hunk.group(1) is None else int(hunk.group(1))
        number = int(hunk.group(2))
        new_count = 1 if hunk.group(3) is None else int(hunk.group(3))
        # Counts delimit the body, so header-shaped content remains content.
        while (old_count or new_count) and i < len(records):
            body = records[i]
            i += 1
            if body.startswith(b"\\"):
                continue
            if body.startswith(b"-"):
                old_count -= 1
            elif body.startswith(b"+"):
                current.lines.append(
                    (number, body[1:].decode("utf-8", "surrogateescape"))
                )
                number += 1
                new_count -= 1
            else:
                old_count -= 1
                new_count -= 1
                number += 1
    return files


def _bytes(value: bytes | str) -> bytes:
    return (
        value if isinstance(value, bytes) else value.encode("utf-8", "surrogateescape")
    )


def _error_text(value: bytes | str) -> str:
    return _bytes(value or b"").decode("utf-8", "replace")


def _checked(git, *args: str, stdin_data: bytes | str | None = None) -> bytes:
    done = git(NO_REPLACE, *args, stdin_data=stdin_data, binary=True)
    if done.returncode != 0:
        lines = [
            line.strip()
            for line in _error_text(done.stderr).splitlines()
            if line.strip()
        ]
        reason = lines[-1] if lines else str(done.returncode)
        raise ReadError(f"git {args[0]} failed: {reason}")
    return _bytes(done.stdout)


def _known(git, oid: str) -> bool:
    done = git(
        NO_REPLACE, "cat-file", "-e", f"{oid}^{{commit}}", stdin_data=None, binary=True
    )
    return done.returncode == 0


def _zero(oid: str) -> bool:
    return bool(oid) and not oid.strip("0")


def _commits_from_updates(git, remote: str, updates: Iterable) -> list[str]:
    found: dict[str, None] = {}
    for update in updates:
        local = str(update.local_sha)
        remote_tip = str(update.remote_sha)
        if _zero(local):
            continue
        if not _zero(remote_tip) and _known(git, remote_tip):
            args = ("rev-list", local, f"^{remote_tip}")
        elif remote:
            args = ("rev-list", local, "--not", f"--remotes={remote}")
        else:
            args = ("rev-list", local)
        for oid in _checked(git, *args).decode("ascii").split():
            found.setdefault(oid, None)
    return list(found)


def _source_commits(git, *, revisions, commits, remote, updates) -> list[str]:
    if revisions is not None:
        return _checked(git, "rev-list", *revisions).decode("ascii").split()
    if commits is not None:
        return [str(oid) for oid in commits]
    return _commits_from_updates(git, remote or "", updates or ())


def _patches(git, commits: list[str]) -> dict[str, tuple[list[str], list[FileChange]]]:
    if not commits:
        return {}
    out = _checked(
        git,
        "log",
        "--no-walk=unsorted",
        "--stdin",
        "-p",
        "--root",
        "--no-show-signature",
        "--format=format:%x00%H %P",
        "--diff-merges=first-parent",
        *DIFF_FLAGS,
        stdin_data="\n".join(commits) + "\n",
    )
    found: dict[str, tuple[list[str], list[FileChange]]] = {}
    for chunk in re.split(rb"(?m)^\x00", out):
        if not chunk.strip():
            continue
        first, _, patch = chunk.partition(b"\n")
        oid, *parents = first.decode("ascii").split()
        found[oid] = (parents, parse_patch(patch))
    missing = [oid for oid in commits if oid not in found]
    if missing:
        raise ReadError(f"git log returned no patch marker for {missing[0][:12]}")
    return found


def _intersect_patch(
    git, oid: str, parents: list[str], files: list[FileChange]
) -> tuple[tuple[tuple[str, int, str], ...], tuple[tuple[int, str], ...]]:
    lines = [(file.path, number, text) for file in files for number, text in file.lines]
    paths = [(number, file.path) for number, file in enumerate(files, 1) if file.new]
    keep_paths = {path for _, path in paths}
    for parent in parents[1:]:
        other = parse_patch(_checked(git, "diff", *DIFF_FLAGS, parent, oid, "--"))
        added = {(file.path, number) for file in other for number, _ in file.lines}
        lines = [line for line in lines if (line[0], line[1]) in added]
        keep_paths &= {file.path for file in other if file.new}
    return tuple(lines), tuple(
        (number, path) for number, path in paths if path in keep_paths
    )


def _raw_changes(data: bytes) -> tuple[tuple[str, str, str], ...]:
    """Status, path and new blob id triples from one raw ``-z`` diff."""
    records = data.split(b"\0")
    out: list[tuple[str, str, str]] = []
    i = 0
    while i < len(records):
        meta = records[i]
        if not meta:
            i += 1
            continue
        if not meta.startswith(b":"):
            # diff-tree writes the commit id before its first raw record.
            i += 1
            continue
        parts = meta[1:].decode("ascii", "replace").split()
        if len(parts) < 5:
            raise ReadError("git's raw diff has an incomplete entry")
        status, blob = parts[4][:1], parts[3]
        names = 2 if status in ("R", "C") else 1
        if i + names >= len(records):
            raise ReadError("git's raw diff has no path for an entry")
        path = records[i + names].decode("utf-8", "surrogateescape")
        i += names + 1
        out.append((status, path, blob))
    return tuple(out)


def _raw_new_paths(
    groups: list[tuple[tuple[str, str, str], ...]],
) -> tuple[tuple[int, str], ...]:
    """New paths common to each parent diff, numbered in the first diff."""
    if not groups:
        return ()
    first: list[tuple[int, str]] = []
    position = 1
    for status, path, _ in groups[0]:
        if status == "A":
            first.append((position, path))
        elif status == "T":
            # With renames disabled, a typechange is one deletion and one addition.
            first.append((position + 1, path))
            position += 1
        position += 1
    keep = {path for _, path in first}
    for group in groups[1:]:
        keep &= {path for status, path, _ in group if status in ("A", "T")}
    return tuple((number, path) for number, path in first if path in keep)


def _commit_parents(git, commits: list[str]) -> dict[str, list[str]]:
    if not commits:
        return {}
    data = _checked(
        git,
        "rev-list",
        "--parents",
        "--no-walk=unsorted",
        "--stdin",
        stdin_data="\n".join(commits) + "\n",
    )
    found: dict[str, list[str]] = {}
    for line in data.decode("ascii").splitlines():
        oid, *parents = line.split()
        found[oid] = parents
    missing = [oid for oid in commits if oid not in found]
    if missing:
        raise ReadError(f"git rev-list returned no parents for {missing[0][:12]}")
    return found


def _commit_raw_parts(
    git, commits: list[str]
) -> tuple[
    dict[str, tuple[tuple[str, str], ...]],
    dict[str, tuple[tuple[int, str], ...]],
]:
    """Files and new paths from raw diffs that print no file content."""
    parents_by_oid = _commit_parents(git, commits)
    all_files: dict[str, tuple[tuple[str, str], ...]] = {}
    all_paths: dict[str, tuple[tuple[int, str], ...]] = {}
    for oid in commits:
        parents = parents_by_oid[oid]
        groups: list[tuple[tuple[str, str, str], ...]] = []
        if parents:
            for parent in parents:
                groups.append(
                    _raw_changes(
                        _checked(
                            git,
                            "diff",
                            "--raw",
                            "-z",
                            "--no-renames",
                            parent,
                            oid,
                            "--",
                        )
                    )
                )
        else:
            groups.append(
                _raw_changes(
                    _checked(
                        git,
                        "diff-tree",
                        "-r",
                        "-z",
                        "--raw",
                        "--root",
                        "--no-renames",
                        "--no-commit-id",
                        oid,
                    )
                )
            )
        all_files[oid] = tuple(
            (path, blob)
            for group in groups
            for status, path, blob in group
            if status != "D" and blob.strip("0")
        )
        all_paths[oid] = _raw_new_paths(groups)
    return all_files, all_paths


def _commit_files(git, commits: list[str]) -> dict[str, tuple[tuple[str, str], ...]]:
    if not commits:
        return {}
    data = _checked(
        git,
        "diff-tree",
        "--stdin",
        "-r",
        "-z",
        "--raw",
        "-m",
        "--root",
        "--no-renames",
        stdin_data="\n".join(commits) + "\n",
    )
    found: dict[str, list[tuple[str, str]]] = {oid: [] for oid in commits}
    current: str | None = None
    records = data.split(b"\0")
    i = 0
    while i < len(records):
        record = records[i]
        if not record:
            i += 1
            continue
        if not record.startswith(b":"):
            current = record.decode("ascii", "replace").strip()
            if current not in found:
                raise ReadError(
                    f"git diff-tree returned unexpected commit {current[:12]}"
                )
            i += 1
            continue
        if current is None:
            raise ReadError("git diff-tree returned a file before its commit")
        parts = record[1:].decode("ascii", "replace").split()
        if len(parts) < 5:
            raise ReadError("git's raw diff has an incomplete entry")
        status, blob = parts[4][:1], parts[3]
        names = 2 if status in ("R", "C") else 1
        if i + names >= len(records):
            raise ReadError("git's raw diff has no path for an entry")
        path = records[i + names].decode("utf-8", "surrogateescape")
        i += names + 1
        if status != "D" and blob.strip("0"):
            found[current].append((path, blob))
    return {oid: tuple(files) for oid, files in found.items()}


def _batch_objects(data: bytes, commits: list[str]) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    position = 0
    for requested in commits:
        end = data.find(b"\n", position)
        if end < 0:
            raise ReadError(f"git cat-file returned no header for {requested[:12]}")
        header = data[position:end].split()
        position = end + 1
        if len(header) != 3 or header[1] != b"commit":
            shown = data[position - (end - position + 1) : end].decode(
                "ascii", "replace"
            )
            raise ReadError(
                f"git cat-file did not return a commit for {requested[:12]}: {shown}"
            )
        try:
            size = int(header[2])
        except ValueError as exc:
            raise ReadError("git cat-file returned a non-numeric object size") from exc
        body = data[position : position + size]
        if len(body) != size:
            raise ReadError(f"git cat-file cut off commit {requested[:12]}")
        position += size
        if data[position : position + 1] != b"\n":
            raise ReadError(f"git cat-file did not end commit {requested[:12]}")
        position += 1
        out[header[0].decode("ascii")] = body
    return out


def _split_object(data: bytes) -> tuple[list[tuple[bytes, bytes]], bytes]:
    head, separator, message = data.partition(b"\n\n")
    if not separator:
        raise ReadError("a commit object has no blank line before its message")
    headers: list[tuple[bytes, bytes]] = []
    for line in head.split(b"\n"):
        if line.startswith(b" ") and headers:
            name, value = headers[-1]
            headers[-1] = (name, value + b"\n" + line[1:])
            continue
        name, space, value = line.partition(b" ")
        if not space:
            raise ReadError("a commit object has a header without a value")
        headers.append((name, value))
    return headers, message


def _encoding(headers: list[tuple[bytes, bytes]]) -> str:
    for name, value in headers:
        if name == b"encoding":
            return value.decode("ascii", "replace").strip()
    return "UTF-8"


def _decodes(data: bytes, encoding: str) -> bool:
    """Whether Git's iconv-style encoding name can decode the whole commit."""
    # Python-only codec spellings are not names Git's iconv accepts.
    if "_" in encoding:
        return False
    try:
        codecs.lookup(encoding)
        data.decode(encoding)
    except (LookupError, UnicodeError):
        return False
    return True


def _commit_text(git, commits: list[str]) -> dict[str, tuple[tuple, str, bool]]:
    if not commits:
        return {}
    raw = _checked(git, "cat-file", "--batch", stdin_data="\n".join(commits) + "\n")
    objects = _batch_objects(raw, commits)
    out = {}
    for oid in commits:
        body = objects[oid]
        headers, message = _split_object(body)
        shown = tuple(
            (
                name.decode("ascii", "replace"),
                value.decode("utf-8", "surrogateescape"),
            )
            for name, value in headers
            if name not in (b"tree", b"parent")
        )
        out[oid] = (
            shown,
            message.decode("utf-8", "surrogateescape"),
            _decodes(body, _encoding(headers)),
        )
    return out


def identity(
    value: str, encoding: str = "UTF-8", to: str = "UTF-8", *, converts: bool
) -> str:
    """An author or committer header as Git's ``name <email>`` output.

    ``value`` is a header returned by ``read_added``.  ``encoding`` is the commit's
    declared encoding, ``to`` is Git's log output encoding, and ``converts`` comes from
    the same ``Added`` batch.  When the whole commit cannot be converted, every field
    stays as stored, as it does in Git.
    """
    match = _IDENT.match(value)
    text = f"{match.group(1)} <{match.group(2)}>" if match else value
    raw = text.encode("utf-8", "surrogateescape")
    if encoding.casefold() == to.casefold() or not converts:
        return raw.decode("utf-8", "surrogateescape")
    try:
        converted = raw.decode(encoding).encode(to)
    except (LookupError, UnicodeError):
        return raw.decode("utf-8", "surrogateescape")
    return converted.decode("utf-8", "surrogateescape")


def _head_base(git) -> str:
    done = git(
        NO_REPLACE,
        "rev-parse",
        "-q",
        "--verify",
        "HEAD^{commit}",
        stdin_data=None,
        binary=True,
    )
    if done.returncode == 0 and _bytes(done.stdout).strip():
        return _bytes(done.stdout).decode("ascii").strip()
    if done.returncode not in (0, 1):
        lines = [
            line.strip()
            for line in _error_text(done.stderr).splitlines()
            if line.strip()
        ]
        raise ReadError(
            f"git rev-parse failed: {lines[-1] if lines else done.returncode}"
        )
    return (
        _checked(git, "hash-object", "-t", "tree", "--stdin", stdin_data=b"")
        .decode("ascii")
        .strip()
    )


def _literal_paths(paths: Iterable[str]) -> tuple[str, ...]:
    return tuple(":(literal)" + str(path) for path in paths)


def _read_index(
    git, want: frozenset[str], bases: Iterable[str], paths: Iterable[str]
) -> Added:
    all_bases = (_head_base(git), *(str(base) for base in bases))
    filters = _literal_paths(paths)
    lines: tuple[tuple[str, int, str], ...] = ()
    new_paths: tuple[tuple[int, str], ...] = ()
    raw_groups: list[tuple[tuple[str, str, str], ...]] = []
    if "lines" in want:
        first = parse_patch(
            _checked(git, "diff", "--cached", *DIFF_FLAGS, all_bases[0], "--", *filters)
        )
        lines, new_paths = _intersect_patch(git, "", [], first)
        keep = {path for _, path in new_paths}
        for base in all_bases[1:]:
            other = parse_patch(
                _checked(git, "diff", "--cached", *DIFF_FLAGS, base, "--", *filters)
            )
            added = {(file.path, number) for file in other for number, _ in file.lines}
            lines = tuple(line for line in lines if (line[0], line[1]) in added)
            keep &= {file.path for file in other if file.new}
        new_paths = tuple((number, path) for number, path in new_paths if path in keep)
    elif "paths" in want:
        raw_groups = [
            _raw_changes(
                _checked(
                    git,
                    "diff-index",
                    "--cached",
                    "--raw",
                    "-z",
                    "--no-renames",
                    base,
                    "--",
                    *filters,
                )
            )
            for base in all_bases
        ]
        new_paths = _raw_new_paths(raw_groups)
    files: tuple[tuple[str, str], ...] = ()
    if "files" in want:
        if not raw_groups:
            raw_groups = [
                _raw_changes(
                    _checked(
                        git,
                        "diff-index",
                        "--cached",
                        "--raw",
                        "-z",
                        "--no-renames",
                        base,
                        "--",
                        *filters,
                    )
                )
                for base in all_bases
            ]
        files = tuple(
            (path, blob)
            for group in raw_groups
            for status, path, blob in group
            if status != "D" and blob.strip("0")
        )
    return Added(
        None,
        lines=lines if "lines" in want else (),
        paths=new_paths if "paths" in want else (),
        files=files,
    )


def read_added(
    git,
    *,
    revisions: Iterable[str] | None = None,
    commits: Iterable[str] | None = None,
    remote: str | None = None,
    updates: Iterable | None = None,
    index: bool = False,
    bases: Iterable[str] = (),
    paths: Iterable[str] = (),
    want: Iterable[str] = PARTS,
) -> list[Added]:
    """Read additions from exactly one source.

    The source is ``revisions`` (arguments passed to ``rev-list`` in the given order),
    ``commits`` (an exact ordered list), ``remote`` plus ``updates`` (a pre-push hook's
    ref updates), or ``index=True``.  Index mode compares with HEAD, or the empty tree on
    an unborn branch, and every further ``base``; ``paths`` are literal path filters.

    ``want`` selects ``headers``, ``message``, ``lines``, ``paths`` and ``files``.  A
    part outside it is not read.  Paths use raw diff metadata when lines are not wanted,
    so reading names alone never reads file content.  Every git failure raises
    ``ReadError``.
    """
    wanted = frozenset(want)
    unknown = wanted - PARTS
    if unknown:
        raise ValueError(f"read_added does not know part {sorted(unknown)[0]!r}")
    sources = sum(
        (
            revisions is not None,
            commits is not None,
            updates is not None,
            index,
        )
    )
    if sources != 1:
        raise ValueError("read_added needs exactly one source")
    if index:
        return [_read_index(git, wanted, bases, paths)]
    if tuple(bases) or tuple(paths):
        raise ValueError("bases and paths are only for the index source")
    ordered = _source_commits(
        git, revisions=revisions, commits=commits, remote=remote, updates=updates
    )
    patches = _patches(git, ordered) if "lines" in wanted else {}
    text = _commit_text(git, ordered) if wanted & {"headers", "message"} else {}
    raw_paths: dict[str, tuple[tuple[int, str], ...]] = {}
    if "paths" in wanted and "lines" not in wanted:
        raw_files, raw_paths = _commit_raw_parts(git, ordered)
        files = raw_files if "files" in wanted else {}
    else:
        files = _commit_files(git, ordered) if "files" in wanted else {}
    batches: list[Added] = []
    for oid in ordered:
        lines: tuple[tuple[str, int, str], ...] = ()
        new_paths: tuple[tuple[int, str], ...] = ()
        if patches:
            parents, patch = patches[oid]
            lines, new_paths = _intersect_patch(git, oid, parents, patch)
        headers, message, converts = text.get(oid, ((), "", False))
        if raw_paths:
            new_paths = raw_paths[oid]
        batches.append(
            Added(
                oid,
                headers=headers if "headers" in wanted else (),
                message=message if "message" in wanted else "",
                converts=converts if "headers" in wanted else None,
                lines=lines if "lines" in wanted else (),
                paths=new_paths if "paths" in wanted else (),
                files=files.get(oid, ()),
            )
        )
    return batches


__all__ = [
    "Added",
    "DIFF_FLAGS",
    "FileChange",
    "NO_REPLACE",
    "PARTS",
    "ReadError",
    "ScanError",
    "identity",
    "parse_patch",
    "read_added",
]
