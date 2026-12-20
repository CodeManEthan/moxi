"""The file kit, interface 5: the path rules, the safe read, the walk and the word search
every provider that lets the chat read files uses, one copy for all of them.

A provider reaches it as `filekit` on the provider interface
(`moxi.modules.load("connector", interface=5).api.filekit`). It is standard library only
at import, and imports nothing of secrets: the provider passes it the two calls of
secrets' it needs, `chat_redact` and `is_secret_path`, unchanged (`Secrets`). Any
exception either raises becomes `RedactionOff`, so a read stays closed while secrets
can't run.

**A root** (`Root`, made by `open_root`) is a folder resolved strictly, every link and
junction followed, with its identity (device and inode, as `os.path.samestat` compares
them) and the blocked test that applies below it: `names(parts, is_dir=...)`, a test of the
path's spelling below that root. A call judges against one root, the one it names, and
the other roots that block (`Rules`). A path the chat gives is judged in this order, and
the first rule it fails names the refusal:

1. **Relative.** Empty (where a file is asked for), absolute, starting with `~`, holding
   a NUL or a backslash, or with a `..` part: `bad-path`. On Windows only, also a part
   holding `:` (a drive letter, a stream), a part ending in `.` or a space (which Windows
   drops), or a part whose name before its first `.` is a device name (`DEVICE_NAMES`,
   case ignored): each is a spelling Windows reads as some other file. Empty parts are
   dropped, so `a//b/` is `a/b`.
2. **Blocked parts.** A part that starts with `.`, a spelling the root's `names` test
   blocks, a path `is_secret_path` names, or a path the chat redaction would change:
   `blocked`.
3. **Links followed, then judged.** The path is resolved strictly
   (`os.path.realpath(..., strict=True)`); a path that can't be fully resolved (missing,
   a dangling link, a loop, no permission) is `not-found`. It lies inside the root when
   it, or a folder above it, is the root's folder by identity (`outside-root`
   otherwise), and rule 2 runs again on its spelling below every blocking root that holds
   it, the call's own root included, so every spelling is judged by every root it lies
   in.
4. **Plain files, one link.** A regular file (`not-a-file`), with one hard link
   (`blocked` otherwise: a second link could be a secret file from elsewhere).
5. **Size and kind.** At most the caller's cap (`too-large`). A NUL in the first 8 KiB,
   or first bytes of `%PDF-`, mean `not-text`.
6. **The file read is the file judged.** The open uses `O_NOFOLLOW`, `O_NONBLOCK`,
   `O_CLOEXEC` and `O_BINARY` where the system has them; `fstat` on the open file must
   show the device and inode judged, a regular file of one link (`changed` otherwise).
   Where there is no `O_NOFOLLOW` (Windows), this check refuses a link swapped in after
   the judging.
7. **Folders.** `judge_dir` applies rules 1 to 3, and `Rules.entry` judges each entry by
   rules 2 to 4, so a list never offers a path a read refuses.
8. **The walk** (`walk`) never follows a link or a junction, never enters a folder a
   test in force blocks, and keeps rule 2 without its redaction test, then rules 4 to 6,
   for every file it opens. It takes the blocked test of every root that holds the
   walked root, and of every blocking root it enters, and judges each entry by all of
   them on the spelling below each. The redaction test on paths runs at the search's
   confirming step. Link counts and identities come from `os.stat`, never
   `DirEntry.stat()`, which on Windows gives 0 for all three. The deadline is checked at
   every entry it looks at, skipped ones included.

The search (`search`) cuts and folds words as memory's index does (`fold`), matches
whole words in each walked file's path and raw text, ranks path hits first, then newest,
and confirms each candidate on its redacted text before it becomes a hit.

The default blocked names of a code tree are constants here (`KEY_NAMES`,
`DEPENDENCY_DIRS`, `BUILD_DIRS`), with the glob form a provider's own blocked list
is matched by (`code_tree`).

A judged path that fails raises `Refused` with its code; the provider words its text. A
chat redaction that can't run raises `RedactionOff`.
"""

from __future__ import annotations

import os
import re
import sqlite3
import stat
import threading
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from time import monotonic

#: How many leading bytes are checked for a NUL.
SNIFF_BYTES = 8192
#: What a PDF opens with; it is refused like any file that isn't text.
PDF_MAGIC = b"%PDF-"
#: What the chat redaction returns for a text secrets couldn't scan.
UNSCANNED = "[REDACTED:unscanned]"
#: Whether rule 1's Windows spellings are refused here.
ON_WINDOWS = os.name == "nt"
#: The names Windows keeps for devices, with or without an extension.
DEVICE_NAMES = frozenset({"con", "prn", "aux", "nul", "conin$", "conout$",
                          *(f"com{n}" for n in range(10)),
                          *(f"lpt{n}" for n in range(10))})
#: The refusal codes a rule raises.
CODES = ("bad-path", "blocked", "outside-root", "not-found", "not-a-file", "not-a-folder",
         "not-text", "too-large", "changed", "no-root")

#: A code tree's default blocks, matched on each part after NFC and case folding: the key
#: names (globs), the dependency folders and the build-output folders.
KEY_NAMES = ("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "id_ecdsa_sk", "id_ed25519_sk",
             "*.key", "*.kdbx", "*.tfstate", "*.tfstate.backup", "*.tfvars", "*.ovpn")
DEPENDENCY_DIRS = frozenset({"node_modules", "__pycache__", "site-packages", "venv"})
BUILD_DIRS = frozenset({"dist", "build", "target"})
#: The defaults a provider may lift inside one root: never a dot name, a key name or a
#: secret path.
LIFTABLE = DEPENDENCY_DIRS | BUILD_DIRS

#: The search's largest file, its walk's and its confirming's seconds from the call's
#: start, its most words and its shown line's length.
SEARCH_CAP_BYTES = 1 << 20
WALK_S = 6.0
CONFIRM_S = 16.0
WORDS_MAX = 8
SHOWN_CHARS = 300

#: memory's tokenizer (`moxi_memory.index.TOKENIZER`) without its stemmer.
TOKENIZER = "unicode61 remove_diacritics 2"
#: What a separator folds to.
_SEPARATOR = " "


class Refused(Exception):
    """A path a rule refuses: `code`, one of `CODES`. `text`, when the raiser gave one;
    else the provider words it from `code`. `rel` is the path as given once rule 2 let
    it through (so it names no secret), else None. `cap_bytes` is the cap a `too-large`
    refusal broke."""

    def __init__(self, code: str, text: str | None = None, *, rel: str | None = None,
                 unscanned: bool = False, cap_bytes: int | None = None):
        super().__init__(code)
        self.code = code
        self.text = text
        self.rel = rel
        self.unscanned = unscanned
        self.cap_bytes = cap_bytes


class RedactionOff(Exception):
    """The chat redaction can't run, so nothing may be read."""


class Secrets:
    """secrets' two calls as the provider passes them: `chat_redact(text)` and
    `is_secret_path(rel)`. Any exception either raises becomes `RedactionOff`."""

    def __init__(self, *, chat_redact: Callable[[str], str],
                 is_secret_path: Callable[[str], bool]):
        self._redact = chat_redact
        self._is_secret = is_secret_path

    def redact(self, text: str) -> str:
        """`text` through the chat redaction. Raises `RedactionOff`."""
        try:
            return self._redact(text)
        except Exception as exc:  # noqa: BLE001 - any failure of secrets keeps the read closed
            raise RedactionOff(f"{type(exc).__name__}: {exc}") from exc

    def is_secret(self, rel: str) -> bool:
        """Whether secrets names `rel` a file whose content must not be read. Raises
        `RedactionOff`."""
        try:
            return bool(self._is_secret(rel))
        except Exception as exc:  # noqa: BLE001 - as above
            raise RedactionOff(f"{type(exc).__name__}: {exc}") from exc


# -- a code tree's blocked test ------------------------------------------------------------

def folded(text: str) -> str:
    """`text` NFC-normalised and case-folded, as every blocked test compares it."""
    return unicodedata.normalize("NFC", text).casefold()


@dataclass(frozen=True)
class Glob:
    """One blocked glob, split by its form: `pattern` folded, `dir_only` (it ended in
    `/`), `anchored` (it began with `/`) and `whole` (it holds a `/` once those are
    dropped, or is anchored, so it matches the whole spelling, not the last part)."""

    pattern: str
    dir_only: bool
    anchored: bool
    whole: bool

    @classmethod
    def of(cls, glob: str) -> Glob:
        text = folded(glob)
        dir_only = text.endswith("/")
        text = text.rstrip("/") if dir_only else text
        anchored = text.startswith("/")
        text = text[1:] if anchored else text
        return cls(text, dir_only, anchored, anchored or "/" in text)

    def matches(self, parts: tuple[str, ...], *, is_dir: bool) -> bool:
        """Whether this glob matches the spelling `parts` itself (a folder when
        `is_dir`), the parts already folded."""
        if self.dir_only and not is_dir:
            return False
        target = "/".join(parts) if self.whole else parts[-1]
        return fnmatchcase(target, self.pattern)


def code_tree(globs: Iterable[str] = (), lifted: Iterable[str] = (), *,
              build_blocked: bool = True) -> Callable[..., bool]:
    """A root's `names` test for a code tree: the key names, the dependency folders and
    (with `build_blocked`) the build-output folders, less the `lifted` ones of
    `LIFTABLE`, and the root's own `globs`. A glob blocks a path when it matches the path
    or any folder above it: ending in `/` it matches only a folder; beginning with `/` it
    is anchored at the root and matches the whole spelling; with no `/` left it matches a
    spelling's last part; else the whole spelling."""
    keys = tuple(folded(g) for g in KEY_NAMES)
    lift = {folded(n) for n in lifted} & LIFTABLE
    blocked_dirs = (DEPENDENCY_DIRS | (BUILD_DIRS if build_blocked else frozenset())) - lift
    compiled = tuple(Glob.of(g) for g in globs)

    def names(parts: tuple[str, ...], *, is_dir: bool) -> bool:
        low = tuple(folded(p) for p in parts)
        for p in low:
            if p in blocked_dirs or any(fnmatchcase(p, k) for k in keys):
                return True
        if not compiled:
            return False
        for n in range(1, len(low) + 1):
            here_dir = is_dir or n < len(low)
            if any(g.matches(low[:n], is_dir=here_dir) for g in compiled):
                return True
        return False

    return names


# -- rule 1 --------------------------------------------------------------------------------

def _windows_misread(part: str) -> bool:
    """Whether Windows reads the name `part` as some other file or a stream."""
    if ":" in part or part.endswith((".", " ")):
        return True
    return part.split(".", 1)[0].lower() in DEVICE_NAMES


def parts_of(path: object, *, allow_empty: bool) -> tuple[str, ...]:
    """Rule 1: `path`'s parts, or `Refused` (`bad-path`)."""
    if not isinstance(path, str):
        raise Refused("bad-path")
    if path.startswith(("/", "~")) or "\x00" in path or "\\" in path:
        raise Refused("bad-path")
    parts = tuple(p for p in path.split("/") if p)
    if ".." in parts or (not parts and not allow_empty):
        raise Refused("bad-path")
    if ON_WINDOWS and any(_windows_misread(p) for p in parts):
        raise Refused("bad-path")
    return parts


# -- roots ---------------------------------------------------------------------------------

def _never(parts: tuple[str, ...], *, is_dir: bool) -> bool:
    return False


@dataclass(frozen=True)
class Root:
    """A folder resolved strictly (`path`), its identity (`st_dev`, `st_ino`), the blocked
    test that applies below it (`names`, beyond dot parts, secret paths and the
    redaction) and the provider's `label` for it."""

    path: str
    identity: tuple[int, int]
    names: Callable[..., bool] = _never
    label: str = ""


def identity_of(st: os.stat_result) -> tuple[int, int]:
    """What `os.path.samestat` compares: the device and the inode."""
    return st.st_dev, st.st_ino


def open_root(path: str, *, names: Callable[..., bool] = _never,
              label: str = "") -> Root:
    """The root at `path`, resolved strictly; `Refused` (`no-root`) when it can't be
    fully resolved or isn't a folder."""
    try:
        resolved = os.path.realpath(path, strict=True)
        st = os.stat(resolved)
    except (OSError, ValueError):
        raise Refused("no-root") from None
    if not stat.S_ISDIR(st.st_mode):
        raise Refused("no-root")
    return Root(resolved, identity_of(st), names, label)


# -- a call's rules ------------------------------------------------------------------------

@dataclass(frozen=True)
class Placed:
    """A path rule 3 let through: `resolved`, where it leads; `below`, its spelling below
    the call's root; `st`, what `os.stat` saw."""

    resolved: str
    below: tuple[str, ...]
    st: os.stat_result


@dataclass(frozen=True)
class Judged:
    """A file rules 1 to 5 let through (but its bytes): `rel`, the path as given (empty
    parts dropped); `resolved`, where it leads; `st`, what `os.stat` saw."""

    rel: str
    resolved: str
    st: os.stat_result


@dataclass(frozen=True)
class Entry:
    """One entry a list may offer: `name`, `kind` (`folder` or `file`), `size_bytes`
    (None for a folder) and `mtime`, seconds since the epoch."""

    name: str
    kind: str
    size_bytes: int | None
    mtime: float


class Rules:
    """The rules for one call: `secrets`' two calls, the `root` the call names, and the
    `others` that block wherever their root holds a path. One per call: it keeps the
    identities it has looked up."""

    def __init__(self, secrets: Secrets, root: Root, others: Sequence[Root] = ()):
        self.secrets = secrets
        self.root = root
        self.others = tuple(r for r in others if r is not root)
        self._by_identity: dict[tuple[int, int], list[Root]] = {}
        for r in (root, *self.others):
            self._by_identity.setdefault(r.identity, []).append(r)
        self._seen: dict[str, tuple[int, int] | None] = {}

    def _identity(self, path: str) -> tuple[int, int] | None:
        if path not in self._seen:
            try:
                self._seen[path] = identity_of(os.stat(path))
            except (OSError, ValueError):
                self._seen[path] = None
        return self._seen[path]

    def holders(self, resolved: str, *, st: os.stat_result | None = None
                ) -> list[tuple[Root, tuple[str, ...]]]:
        """Every root of the call that holds the resolved path `resolved` (it is that
        root's folder, or a folder above it is), each with `resolved`'s spelling below it,
        nearest first. `st` is `resolved`'s own stat, when the caller has it."""
        out: list[tuple[Root, tuple[str, ...]]] = []
        below: list[str] = []
        current = resolved
        own = identity_of(st) if st is not None else None
        while True:
            ident = own if own is not None and current == resolved else self._identity(current)
            for r in self._by_identity.get(ident, ()) if ident is not None else ():
                out.append((r, tuple(reversed(below))))
            parent, name = os.path.split(current)
            if parent == current or not name:
                return out
            below.append(name)
            current = parent

    def names_block(self, root: Root, parts: tuple[str, ...], *, is_dir: bool) -> bool:
        """Rule 2 without the redaction and the secret-path test: a dot part, or what
        `root`'s `names` test blocks, on the spelling `parts` below it."""
        if not parts:
            return False
        return any(p.startswith(".") for p in parts) or bool(root.names(parts, is_dir=is_dir))

    def judge(self, root: Root, parts: tuple[str, ...], *, is_dir: bool) -> tuple[bool, bool]:
        """Rule 2 on the spelling `parts` below `root`: whether it is blocked, and whether
        an unscannable path blocked it. Raises `RedactionOff`."""
        if not parts:
            return False, False
        if self.names_block(root, parts, is_dir=is_dir):
            return True, False
        rel = "/".join(parts)
        if self.secrets.is_secret(rel):
            return True, False
        redacted = self.secrets.redact(rel)
        return redacted != rel, redacted == UNSCANNED

    def check(self, parts: tuple[str, ...], *, is_dir: bool) -> None:
        """Rule 2 on the spelling the chat gave, below the call's root: `Refused`
        (`blocked`) when it fails."""
        is_blocked, unscanned = self.judge(self.root, parts, is_dir=is_dir)
        if is_blocked:
            raise Refused("blocked", unscanned=unscanned)

    def resolve(self, parts: tuple[str, ...], *, given_dir: bool) -> Placed:
        """Rule 3 for the path `parts` below the call's root, given judged as a folder
        when `given_dir`: where it leads, every spelling of it judged."""
        try:
            resolved = os.path.realpath(os.path.join(self.root.path, *parts), strict=True)
            st = os.stat(resolved)
        except (OSError, ValueError):
            raise Refused("not-found") from None
        is_dir = stat.S_ISDIR(st.st_mode)
        holders = self.holders(resolved, st=st)
        own = next((below for r, below in holders if r is self.root), None)
        if own is None:
            raise Refused("outside-root")
        for r, below in holders:
            if r is self.root and below == parts and is_dir == given_dir:
                continue                        # the spelling rule 2 judged already
            is_blocked, unscanned = self.judge(r, below, is_dir=is_dir)
            if is_blocked:
                raise Refused("blocked", unscanned=unscanned)
        return Placed(resolved, own, st)

    def judge_file(self, path: object, *, cap_bytes: int) -> Judged:
        """Rules 1 to 5 (but the bytes) for the file `path` below the call's root."""
        parts = parts_of(path, allow_empty=False)
        self.check(parts, is_dir=False)
        rel = "/".join(parts)
        try:
            placed = self.resolve(parts, given_dir=False)
            plain(placed.st, cap_bytes)
        except Refused as exc:
            exc.rel = rel
            raise
        return Judged(rel, placed.resolved, placed.st)

    def judge_dir(self, path: object) -> tuple[str, str]:
        """Rules 1 to 3 for the folder `path` (empty for the root): `(rel, resolved)`."""
        parts = parts_of(path, allow_empty=True)
        self.check(parts, is_dir=True)
        placed = self.resolve(parts, given_dir=True)
        if not stat.S_ISDIR(placed.st.st_mode):
            raise Refused("not-a-folder")
        return "/".join(parts), placed.resolved

    def entry(self, rel: str, dir_entry: os.DirEntry) -> tuple[Entry | None, bool]:
        """The entry `dir_entry` of the folder `rel`, and whether its path was
        unscannable. The entry is None when rules 2 to 4 refuse it: a blocked spelling
        below any root that holds it, a link out of the root, or anything not a folder or
        a one-link file."""
        parts = tuple(p for p in rel.split("/") if p) + (dir_entry.name,)
        try:
            try:
                given_dir = dir_entry.is_dir()
            except OSError:
                given_dir = False
            self.check(parts, is_dir=given_dir)
            placed = self.resolve(parts, given_dir=given_dir)
        except Refused as exc:
            return None, exc.unscanned
        st = placed.st
        if stat.S_ISDIR(st.st_mode):
            return Entry(dir_entry.name, "folder", None, st.st_mtime), False
        if stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
            return Entry(dir_entry.name, "file", st.st_size, st.st_mtime), False
        return None, False


# -- a file's bytes ------------------------------------------------------------------------

def plain(st: os.stat_result, cap_bytes: int) -> None:
    """Rule 4 and rule 5's size: a regular file of one link, at most `cap_bytes`."""
    if not stat.S_ISREG(st.st_mode):
        raise Refused("not-a-file")
    if st.st_nlink != 1:
        raise Refused("blocked")
    if st.st_size > cap_bytes:
        raise Refused("too-large", cap_bytes=cap_bytes)


def not_text(head: bytes) -> bool:
    """Rule 5's kind: whether a file whose first bytes are `head` isn't text."""
    return b"\x00" in head[:SNIFF_BYTES] or head.startswith(PDF_MAGIC)


def read_judged(resolved: str, st: os.stat_result, *, cap_bytes: int) -> bytes:
    """Rules 6 and 5 for a file judged as `st`: its bytes, read through a descriptor
    opened with the system's available protections and checked against `st`."""
    from moxi import files

    try:
        data, _ = files.read_checked(resolved, cap_bytes=cap_bytes, expected=st,
                                     follow_symlinks=False, link_count=1)
    except OSError:
        raise Refused("changed") from None
    except files.ReadError as exc:
        if exc.reason == "too-large":
            raise Refused("too-large", cap_bytes=cap_bytes) from None
        raise Refused("changed") from None
    if not_text(data):
        raise Refused("not-text")
    return data


def decode(data: bytes) -> str:
    """A file's bytes as text: UTF-8, a bad byte read as a replacement character."""
    return data.decode("utf-8", errors="replace")


# -- the walk ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Walked:
    """A file the walk may open: `rel` below the walked root, its absolute `path`, `st`,
    and `spellings`, its spelling below every root whose test was in force for it."""

    rel: str
    path: str
    st: os.stat_result
    spellings: tuple[str, ...] = ()


def _is_link(item: os.DirEntry) -> bool:
    if item.is_symlink():
        return True
    is_junction = getattr(item, "is_junction", None)
    return bool(is_junction()) if is_junction is not None else False


class Walk:
    """Every file below the root of `rules` the search may open, in name order, each
    folder's files before its subfolders (rule 8). Iterate it once; `cut` is True when it
    stopped because `clock()` passed `until`. `skips` are folder names it never enters
    besides what the tests in force block."""

    def __init__(self, rules: Rules, *, cap_bytes: int, until: float | None = None,
                 clock: Callable[[], float] = monotonic,
                 skips: frozenset[str] = frozenset()):
        self.rules = rules
        self.cap_bytes = cap_bytes
        self.until = until
        self.clock = clock
        self.skips = skips
        self.cut = False

    def _late(self) -> bool:
        if self.until is not None and self.clock() > self.until:
            self.cut = True
        return self.cut

    def _inner(self) -> dict[tuple[int, int], list[Root]]:
        """The other roots that lie below the walked root, by identity. The walk takes
        `os.stat` of each folder it enters only when there is one."""
        root = self.rules.root
        inner: dict[tuple[int, int], list[Root]] = {}
        for other in self.rules.others:
            if other.identity == root.identity:
                continue
            if any(r is root for r, _ in self.rules.holders(other.path)):
                inner.setdefault(other.identity, []).append(other)
        return inner

    def __iter__(self) -> Iterator[Walked]:
        rules = self.rules
        root = rules.root
        start = tuple((r, below, 0) for r, below in rules.holders(root.path))
        inner = self._inner()
        stack: list[tuple[tuple[str, ...], str, tuple]] = [((), root.path, start)]
        while stack:
            parts_dir, abs_dir, in_force = stack.pop()
            try:
                with os.scandir(abs_dir) as found:
                    entries = sorted(found, key=lambda e: e.name)
            except OSError:
                continue
            sub_dirs = []
            for item in entries:
                if self._late():
                    return
                if item.name.startswith("."):
                    continue
                try:
                    if _is_link(item):
                        continue
                    is_dir = item.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if is_dir and item.name in self.skips:
                    continue
                parts = parts_dir + (item.name,)
                spellings = tuple(below + parts[at:] for _, below, at in in_force)
                if any(rules.names_block(r, s, is_dir=is_dir)
                       for (r, _, _), s in zip(in_force, spellings, strict=True)):
                    continue
                if is_dir:
                    sub_dirs.append((parts, item.path))
                    continue
                try:
                    # DirEntry.stat gives no link count, device or inode on Windows.
                    st = os.stat(item.path, follow_symlinks=False)
                except OSError:
                    continue
                if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
                        or st.st_size > self.cap_bytes):
                    continue
                if any(rules.secrets.is_secret("/".join(s)) for s in spellings):
                    continue
                yield Walked("/".join(parts), item.path, st,
                             tuple("/".join(s) for s in spellings))
            for parts, path in reversed(sub_dirs):
                forced = in_force
                if inner:
                    try:
                        entered = inner.get(identity_of(os.stat(path)), ())
                    except OSError:
                        continue
                    forced = in_force + tuple((r, (), len(parts)) for r in entered)
                stack.append((parts, path, forced))


# -- the search's words --------------------------------------------------------------------

class _Folds(dict):
    """Each character's fold, by its code point, for `str.translate`: the character as
    `TOKENIZER` folds it inside a word (possibly to nothing), or `_SEPARATOR` for one that
    separates words. ASCII is known; any other character is asked of SQLite's tokenizer
    once, the first time a text holds it. Where SQLite has no FTS5 it is folded by its
    canonical decomposition without combining marks, case folded, and a separator is
    what memory's query cut takes for one (a space, punctuation, a symbol, a control or
    format character)."""

    def __init__(self) -> None:
        super().__init__((c, chr(c).lower() if chr(c).isalnum() else _SEPARATOR)
                         for c in range(128))
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        self._fts = True

    def __missing__(self, code: int) -> str:
        folded_char = self._ask(chr(code))
        self[code] = folded_char
        return folded_char

    def _ask(self, ch: str) -> str:
        with self._lock:
            if self._fts and self._conn is None:
                try:
                    conn = sqlite3.connect(":memory:", check_same_thread=False)
                    conn.execute("CREATE VIRTUAL TABLE f USING fts5(x, tokenize = "
                                 f"'{TOKENIZER}')")
                    conn.execute("CREATE VIRTUAL TABLE v USING fts5vocab(f, 'row')")
                    self._conn = conn
                except sqlite3.Error:
                    self._fts = False
            if self._conn is None:
                return _fold_alone(ch)
            try:
                self._conn.execute("DELETE FROM f")
                self._conn.execute("INSERT INTO f (x) VALUES (?)", (f"q{ch}q",))
                terms = [t for (t,) in self._conn.execute("SELECT term FROM v")]
            except (sqlite3.Error, UnicodeEncodeError):
                return _SEPARATOR
        if len(terms) == 1 and len(terms[0]) >= 2:
            return terms[0][1:-1]
        return _SEPARATOR


def _fold_alone(ch: str) -> str:
    category = unicodedata.category(ch)
    if category[0] in "ZPS" or category in ("Cc", "Cf", "Cs"):
        return _SEPARATOR
    return "".join(c for c in unicodedata.normalize("NFD", ch)
                   if not unicodedata.combining(c)).casefold()


_FOLDS = _Folds()


def fold(text: str) -> str:
    """`text` cut and folded as `TOKENIZER` does: each word folded, and each separator a
    space."""
    return text.translate(_FOLDS)


def cut(words: str) -> tuple[str, ...]:
    """The words of `words`, folded (`fold`), each kept once, in order."""
    seen: dict[str, None] = {}
    for word in fold(words).split(_SEPARATOR):
        if word:
            seen.setdefault(word)
    return tuple(seen)


def patterns(words: tuple[str, ...]) -> tuple[re.Pattern, ...]:
    """For each word, a pattern that finds it as a whole word in folded text."""
    return tuple(re.compile(r"(?<![^ ])" + re.escape(w) + r"(?![^ ])") for w in words)


def _all_match(found: tuple[re.Pattern, ...], path_folded: str, text_folded: str) -> bool:
    return all(p.search(path_folded) or p.search(text_folded) for p in found)


# -- the search ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Hit:
    """One confirmed hit: the `label` of the root it was found under, its `rel` below
    that root, `mtime` (seconds since the epoch) and `line`, the first redacted line
    holding a word cut at `SHOWN_CHARS`, or None when only the path matched."""

    label: str
    rel: str
    mtime: float
    line: str | None


@dataclass
class Found:
    """What a search found: `hits`, and for the call log what it read and confirmed."""

    hits: list[Hit] = field(default_factory=list)
    files_read: int = 0
    confirmed: int = 0
    unscanned: int = 0
    cut: bool = False


def search(walks: Sequence[Walk], words: tuple[str, ...], limit: int, started: float, *,
           confirm_s: float = CONFIRM_S, cap_bytes: int = SEARCH_CAP_BYTES,
           clock: Callable[[], float] = monotonic) -> Found:
    """Search the files `walks` give, in order, for `words` (as `cut` gives them),
    keeping at most `limit` hits; `started` is the call's start on `clock`. Each walk
    carries its own deadline; once one is cut no later walk runs. Confirming stops
    `confirm_s` seconds after `started`. Raises `RedactionOff` when the chat redaction
    can't run."""
    found = patterns(words)
    out = Found()
    candidates = []
    for order, walk in enumerate(walks):
        label = walk.rules.root.label
        for walked in walk:
            try:
                data = read_judged(walked.path, walked.st, cap_bytes=cap_bytes)
            except Refused:
                continue
            out.files_read += 1
            path_folded = fold(walked.rel)
            if _all_match(found, path_folded, fold(decode(data))):
                in_path = any(p.search(path_folded) for p in found)
                candidates.append((not in_path, -walked.st.st_mtime, order, walked.rel,
                                   label, walked, walk.rules.secrets))
        if walk.cut:
            out.cut = True
            break
    candidates.sort(key=lambda c: c[:4])
    for _, _, _, rel, label, walked, secrets in candidates:
        if len(out.hits) >= limit:
            break
        if clock() - started > confirm_s:
            out.cut = True
            break
        spellings = walked.spellings or (rel,)
        redacted = [secrets.redact(s) for s in spellings]
        if any(r == UNSCANNED for r in redacted):
            out.unscanned += 1
            continue
        if any(r != s for r, s in zip(redacted, spellings, strict=True)):
            continue
        try:
            data = read_judged(walked.path, walked.st, cap_bytes=cap_bytes)
        except Refused:
            continue
        text = secrets.redact(decode(data))
        out.confirmed += 1
        if text == UNSCANNED:
            out.unscanned += 1
            continue
        if not _all_match(found, fold(rel), fold(text)):
            continue
        line = next((ln for ln in text.split("\n")
                     if any(p.search(fold(ln)) for p in found)), None)
        out.hits.append(Hit(label, rel, walked.st.st_mtime,
                            None if line is None else line[:SHOWN_CHARS]))
    return out


__all__ = ["BUILD_DIRS", "CODES", "CONFIRM_S", "DEPENDENCY_DIRS", "DEVICE_NAMES",
           "Entry", "Found", "Glob", "Hit", "Judged", "KEY_NAMES", "LIFTABLE", "ON_WINDOWS",
           "PDF_MAGIC", "Placed", "RedactionOff", "Refused", "Root", "Rules",
           "SEARCH_CAP_BYTES", "SHOWN_CHARS", "SNIFF_BYTES", "Secrets", "TOKENIZER",
           "UNSCANNED", "WALK_S", "WORDS_MAX", "Walk", "Walked", "code_tree", "cut",
           "decode", "fold", "folded", "identity_of", "not_text", "open_root", "parts_of",
           "patterns", "plain", "read_judged", "search"]
