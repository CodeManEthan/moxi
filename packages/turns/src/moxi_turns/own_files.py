"""The instruction files of the person's own that a tool reads at each start, found and
measured for the start count.

The start count (`startcost`) holds Moxi's text alone. Claude Code, Codex and OpenCode
also read instruction files of the person's own at each start, such as `CLAUDE.md` and
`AGENTS.md`, and they are often far larger. `find_own_files(request, deadline=...)` finds
the files the request's tool reads at its start in the request's folder, measures each and
answers `OwnFiles`; `start_parts` runs it beside the previews, under the same wait, and the
count keeps it as `StartCost.own_files`, outside its rows, its total and its room.

The rules are those of Claude Code 2.1.358 (its documentation), Codex 0.172.0 and
OpenCode 1.19.5 (their sources):

- Claude Code: the managed `CLAUDE.md` beside the managed settings file and the managed
  settings' `claudeMd` text; `CLAUDE.md` and `rules/**/*.md` in its own folder; then in
  each folder from the highest down to the launch's, the file system's root left out,
  `CLAUDE.md`, `.claude/CLAUDE.md`, `.claude/rules/**/*.md` and `CLAUDE.local.md`, with
  `AGENTS.md` and `.claude/AGENTS.md` where none of these folders has a `CLAUDE.md` of its
  own or the `instructionFiles` option says so; each file's `@` imports, four hops deep;
  less what `claudeMdExcludes`, the switches and `--setting-sources` take away, and a
  rule whose `paths` loads it later.
- Codex: the first of `AGENTS.override.md` and `AGENTS.md` in its own folder that isn't
  blank; then from the project's root (the nearest folder with one of
  `project_root_markers`) down to the launch's folder, at most one file a folder, all of
  them within `project_doc_max_bytes`, and none in a project its config calls untrusted.
- OpenCode: `AGENTS.md` in its own folder, else `~/.claude/CLAUDE.md`; the first name of
  `AGENTS.md`, `CLAUDE.md` and `CONTEXT.md` found from the launch's folder up to the
  repository's top, every file of it on the way; and the files its configs'
  `instructions` name. OpenCode's settings a company's server sends, and macOS's managed
  profiles, are not read: what they would add is not counted.

What is measured is the characters of a file as the tool passes it on, without the
heading a tool adds: UTF-8 with replacement, a byte order mark left out, Claude Code's
comments and a rule's frontmatter taken out, a Codex file cut at its limit. A file of
blanks alone isn't listed. A file that is there and cannot be measured is listed with no
size and a reason; what is missing and has no path to show is a gap. A config file that
decides which files are read and cannot be read makes the whole answer not known.

The search reads files and lists folders and does nothing else: it writes no file, starts
no program, uses no network (a path or link that leads to a share, `\\\\server\\share` or
`//server/share`, or under `/net` or `/Network`, isn't opened), logs nothing and never
raises for anything on disk, in `env` or in the settings. A text is read, measured and
dropped: the answer, its `repr` and its reasons hold paths, sizes and short reasons
alone, never a text, a setting's value, an address or an exception's message. Each file
counts once, by its real path, in the first place that reaches it. Bounds: a file of at
most `FILE_MAX_BYTES`, `ALL_MAX_BYTES` read in all, `MAX_FILES` files and `MAX_ENTRIES`
folder entries looked at, and the deadline; one reached stops the search there with a gap.
"""

from __future__ import annotations

import errno
import ntpath
import os
import posixpath
import stat
import sys
import threading
import time
import tomllib
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .startcost import (_TRUE, SETTINGS_MAX_BYTES, PreviewRequest, _settings_places,
                        _SettingsReads, rounded_tokens)

#: The tools whose own files turns knows.
HARNESSES = ("claude", "codex", "opencode")
#: A file's scope: read in every project, or for this folder.
EVERY_PROJECT = "every-project"
THIS_DIR = "this-folder"
SCOPES = (EVERY_PROJECT, THIS_DIR)
#: The largest file measured, in bytes.
FILE_MAX_BYTES = 4 << 20
#: The most read in all, in bytes.
ALL_MAX_BYTES = 32 << 20
#: The most files listed.
MAX_FILES = 1000
#: The most folder entries looked at.
MAX_ENTRIES = 20_000
#: How many hops of Claude Code's `@` imports are read.
IMPORT_HOPS = 4
#: Codex's limit over a folder's files, in bytes, where its config sets none.
CODEX_DOC_MAX_BYTES = 32_768
#: The most alternatives a pattern's braces may give; one with more matches nothing.
BRACE_MAX = 64
#: The administrator's folders Codex and OpenCode read, by system: an absolute path, or a
#: variable and the parts under it.
ADMIN_DIRS: dict[str, dict[str, str | tuple[str, ...]]] = {
    "codex": {"darwin": "/etc/codex", "linux": "/etc/codex",
              "win32": ("ProgramData", "OpenAI", "Codex")},
    "opencode": {"darwin": "/Library/Application Support/opencode", "linux": "/etc/opencode",
                 "win32": ("ProgramData", "opencode")},
}

#: A file's reasons.
TOO_LARGE = "too large to measure"
NOT_TEXT = "not text"
NOT_REGULAR = "not a regular file"
UNREADABLE = "cannot be read"
#: The gaps.
WEB_ADDRESS = "a web address in OpenCode's instructions"
FILLED_IN = "an entry of OpenCode's instructions filled in from a variable or a file"
NETWORK = "a path on the network, not opened"
LATE = "the search stopped at its deadline"
TOO_MANY_FILES = f"the search stopped at {MAX_FILES} files"
TOO_MUCH = f"the search stopped at {ALL_MAX_BYTES >> 20} MiB read"
TOO_MANY_ENTRIES = f"the search stopped at {MAX_ENTRIES} folder entries"
CODEX_UNSIZED = "Codex's limit after a file of no size is not known"

#: Claude Code's variables and flags that turn its instruction files off.
DISABLE_CLAUDE_MDS_ENV = "CLAUDE_CODE_DISABLE_CLAUDE_MDS"
ADDED_DIRS_CLAUDE_MD_ENV = "CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD"
_CLAUDE_OFF_FLAGS = ("--bare", "--safe-mode")
#: Claude Code's plugin that reads `AGENTS.md`, by its names, newest first.
AGENTS_PLUGINS = ("cc-plugin-agents-md@builtin", "agents-md@builtin")
INSTRUCTION_FILES_MODES = ("claude-md", "claude-md-and-agents-md", "managed-only")
#: OpenCode's variables.
OPENCODE_CONFIG_DIR_ENV = "OPENCODE_CONFIG_DIR"
OPENCODE_CONFIG_PATH_ENV = "OPENCODE_CONFIG"
OPENCODE_DISABLE_CLAUDE_CODE_ENV = "OPENCODE_DISABLE_CLAUDE_CODE"
OPENCODE_DISABLE_CLAUDE_PROMPT_ENV = "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT"
OPENCODE_DISABLE_PROJECT_CONFIG_ENV = "OPENCODE_DISABLE_PROJECT_CONFIG"
XDG_CONFIG_HOME_ENV = "XDG_CONFIG_HOME"
_OPENCODE_NAMES = ("AGENTS.md", "CLAUDE.md", "CONTEXT.md")
_OPENCODE_CONFIGS = ("opencode.json", "opencode.jsonc")
_OPENCODE_GLOBAL_CONFIGS = ("config.json", "opencode.json", "opencode.jsonc")
_CODEX_NAMES = ("AGENTS.override.md", "AGENTS.md")
_CODEX_MARKERS = (".git",)


@dataclass(frozen=True)
class OwnFile:
    """One instruction file of the person's own a tool reads at its start.

    `path` is absolute, as the tool reaches it; `scope` is `every-project` or
    `this-folder`. `chars` and `tokens` (`rounded_tokens`) are what the tool passes on,
    None when not known, and then `reason` says why in a few words. `needs_approval` is
    true for a file Claude Code reads only once the person allows it."""

    path: str
    scope: str
    chars: int | None
    tokens: int | None
    reason: str | None = None
    needs_approval: bool = False

    def as_dict(self) -> dict[str, object]:
        return {"path": self.path, "scope": self.scope, "chars": self.chars,
                "tokens": self.tokens, "reason": self.reason,
                "needs_approval": self.needs_approval}


@dataclass(frozen=True)
class OwnFiles:
    """The instruction files of the person's own a launch's tool reads at its start.

    `is_known` is false, with no files, for a tool turns doesn't know these for and when
    a config file that decides which files are read cannot be read; `reason` then says
    why (and names that file), or notes why nothing is read. `files` go in the order the
    tool reads them. `total_chars` is their known characters, `total_tokens` that rounded.
    `gaps` are short reasons for what is missing and has no path to show; `at_least` is
    true when a file has no size or there is a gap, so the total is a lower bound."""

    is_known: bool
    reason: str | None = None
    files: tuple[OwnFile, ...] = ()
    total_chars: int = 0
    total_tokens: int = 0
    at_least: bool = False
    gaps: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        """The answer as plain JSON: paths, sizes and short reasons, never a text."""
        return {"is_known": self.is_known, "reason": self.reason,
                "files": [one.as_dict() for one in self.files],
                "total_chars": self.total_chars, "total_tokens": self.total_tokens,
                "at_least": self.at_least, "gaps": list(self.gaps)}


def _not_known(reason: str) -> OwnFiles:
    return OwnFiles(is_known=False, reason=reason)


def find_own_files(request: PreviewRequest, *, deadline: float) -> OwnFiles:
    """The instruction files of the person's own `request.harness` reads at its start in
    `request.cwd`, measured. `deadline` is a `time.monotonic()` time: the search looks at
    it as it goes and answers what it has, with a gap, once it has passed. Changes
    nothing; never raises."""
    return _find(request, deadline, _SettingsReads())


def _find(request: PreviewRequest, deadline: float, reads: _SettingsReads) -> OwnFiles:
    if request.harness not in HARNESSES:
        return _not_known(f"not known for {request.harness}")
    try:
        search = _Search(request, deadline, reads)
        try:
            {"claude": _claude, "codex": _codex, "opencode": _opencode}[request.harness](
                search)
        except _Stop:
            pass
        return search.answer()
    except _Unknown as exc:
        return _not_known(exc.reason)
    except BaseException as exc:  # noqa: BLE001 - the count never raises for the disk
        return _not_known(f"the search failed ({type(exc).__name__})")


def _started(request: PreviewRequest, deadline: float, reads: _SettingsReads
             ) -> tuple[threading.Thread, dict[str, OwnFiles]]:
    """Start the search on a daemon thread of its own; `_collected` waits for it."""
    slot: dict[str, OwnFiles] = {}

    def run() -> None:
        slot["answer"] = _find(request, deadline, reads)

    thread = threading.Thread(target=run, name="turns-own-files", daemon=True)
    thread.start()
    return thread, slot


def _collected(started: tuple[threading.Thread, dict[str, OwnFiles]], deadline: float,
               wait_s: float) -> OwnFiles:
    thread, slot = started
    thread.join(max(0.0, deadline - time.monotonic()))
    answer = slot.get("answer")
    return answer if answer is not None else _not_known(
        f"the search did not end within {int(wait_s * 1000)} ms")


# -- the search --------------------------------------------------------------------------


class _Stop(Exception):
    """A bound was reached: the search ends with what it has; its gap is noted."""


class _Unknown(Exception):
    """The whole answer is not known, for `reason`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class _Read:
    """A file's reading: `state` is `absent`, `seen` (counted already), `odd` (there, no
    size: `reason`) or `text`."""

    state: str
    real: str = ""
    reason: str | None = None
    text: str = field(default="", repr=False)
    data: bytes = field(default=b"", repr=False)


class _Search:
    """One search's state: what it found, its gaps, the files seen and its bounds."""

    def __init__(self, request: PreviewRequest, deadline: float,
                 reads: _SettingsReads) -> None:
        self.harness = request.harness
        self.env: Mapping[str, str] = {str(k): str(v) for k, v in dict(request.env).items()
                                       if isinstance(v, str)}
        self.settings: Mapping[str, object] = dict(request.settings)
        self.deadline = deadline
        self.reads = reads
        self.windows = sys.platform == "win32"
        self.given_cwd = request.cwd if isinstance(request.cwd, str) else ""
        self.files: list[OwnFile] = []
        self.gaps: list[str] = []
        self.note: str | None = None
        self._seen: set[str] = set()
        self._folded: dict[str, list[str]] = {}
        self._reached: dict[str, str | None] = {}
        self.entries = 0
        self.read_bytes = 0
        lexical = os.path.abspath(self.given_cwd or os.curdir)
        real = self.reach(lexical)
        if real is None:
            self.gap(NETWORK)
        self.cwd = real or lexical

    # -- the answer

    def answer(self) -> OwnFiles:
        total = sum(one.chars for one in self.files if one.chars is not None)
        return OwnFiles(is_known=True, reason=self.note, files=tuple(self.files),
                        total_chars=total, total_tokens=rounded_tokens(total, self.harness),
                        at_least=bool(self.gaps) or any(one.chars is None
                                                        for one in self.files),
                        gaps=tuple(self.gaps))

    def gap(self, why: str) -> None:
        if why not in self.gaps:
            self.gaps.append(why)

    def stop(self, why: str) -> None:
        self.gap(why)
        raise _Stop(why)

    def tick(self) -> None:
        if time.monotonic() > self.deadline:
            self.stop(LATE)

    def home(self) -> str | None:
        from moxi.paths import home

        try:
            return os.path.abspath(home(self.env))
        except (LookupError, OSError, ValueError):
            return None

    # -- paths

    def reach(self, path: str) -> str | None:
        """The real path of the absolute `path`, each link read with `os.readlink` before
        it is followed; None when the path or a link leads to the network."""
        if _is_network(path, windows=self.windows):
            return None
        return self._real(os.path.normpath(path), 0)

    def _real(self, path: str, links: int) -> str | None:
        if path in self._reached:
            return self._reached[path]
        parent, name = os.path.split(path)
        if not name or parent == path:
            found: str | None = path
        else:
            above = self._real(parent, links)
            found = None if above is None else self._step(above, name, links)
        self._reached[path] = found
        return found

    def _step(self, real_dir: str, name: str, links: int) -> str | None:
        """`name` under the real folder `real_dir`, its link followed."""
        if name == os.curdir:
            return real_dir
        if name == os.pardir:
            return os.path.dirname(real_dir)
        at = os.path.join(real_dir, name)
        try:
            target = os.readlink(at)
        except (OSError, ValueError):
            return at
        if links >= 40:
            return at
        if self.windows and target.startswith("\\\\?\\"):
            target = ("\\\\" + target[8:] if target.upper().startswith("\\\\?\\UNC\\")
                      else target[4:])
        if _is_network(target, windows=self.windows):
            return None
        whole = os.path.join(real_dir, target)
        if _is_network(whole, windows=self.windows):
            return None
        top, names = _split_parts(whole, windows=self.windows)
        here: str | None = top
        for part in names:
            if here is None:
                return None
            here = self._step(here, part, links + 1)
        return here

    def key(self, real: str) -> str:
        return os.path.normcase(real)

    def is_same(self, first: str, second: str) -> bool:
        """Whether the two reached paths name the same place."""
        left, right = self.key(first), self.key(second)
        if left == right:
            return True
        if left.casefold() != right.casefold():
            return False
        try:
            return os.path.samefile(first, second)
        except (OSError, ValueError):
            return False

    def is_seen(self, real: str) -> bool:
        key = self.key(real)
        if key in self._seen:
            return True
        return any(self.is_same(other, real) for other in self._folded.get(key.casefold(), ()))

    def mark(self, real: str) -> None:
        key = self.key(real)
        self._seen.add(key)
        self._folded.setdefault(key.casefold(), []).append(real)

    def kind(self, path: str) -> str:
        """`file`, `dir`, `other` or `absent` for the absolute `path`, network-safe."""
        real = self.reach(path)
        if real is None:
            self.gap(NETWORK)
            return "absent"
        try:
            mode = os.stat(real).st_mode
        except (OSError, ValueError):
            return "absent"
        return ("dir" if stat.S_ISDIR(mode) else "file" if stat.S_ISREG(mode)
                else "other")

    def listing(self, path: str) -> list[os.DirEntry]:
        """The entries of the folder `path`, each counted; none for one that can't be
        listed."""
        self.tick()
        real = self.reach(path)
        if real is None:
            self.gap(NETWORK)
            return []
        out = []
        try:
            with os.scandir(real) as entries:
                for entry in entries:
                    self.entries += 1
                    if self.entries > MAX_ENTRIES:
                        self.stop(TOO_MANY_ENTRIES)
                    out.append(entry)
        except (OSError, ValueError):
            return []
        return sorted(out, key=lambda e: e.name)

    # -- files

    def read(self, path: str) -> _Read:
        """Read the absolute `path` for measuring: only a regular file is opened."""
        self.tick()
        real = self.reach(path)
        if real is None:
            self.gap(NETWORK)
            return _Read("absent")
        if self.is_seen(real):
            return _Read("seen", real)
        try:
            st = os.stat(real)
        except OSError as exc:
            if exc.errno in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP, errno.ENAMETOOLONG):
                return _Read("absent", real)
            if self.windows:
                winerror = getattr(exc, "winerror", None)
                # ERROR_INVALID_NAME and ERROR_BAD_PATHNAME, or EINVAL from the CRT.
                if winerror in (123, 161) or (winerror is None and exc.errno == errno.EINVAL):
                    return _Read("absent", real)
            return _Read("odd", real, UNREADABLE)
        except ValueError:
            return _Read("absent", real)
        if stat.S_ISDIR(st.st_mode):
            return _Read("absent", real)
        if not stat.S_ISREG(st.st_mode):
            return _Read("odd", real, NOT_REGULAR)
        if st.st_size > FILE_MAX_BYTES:
            return _Read("odd", real, TOO_LARGE)
        if self.read_bytes + st.st_size > ALL_MAX_BYTES:
            self.stop(TOO_MUCH)
        try:
            with open(real, "rb") as fh:
                if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                    return _Read("odd", real, NOT_REGULAR)
                data = fh.read(FILE_MAX_BYTES + 1)
        except OSError:
            return _Read("odd", real, UNREADABLE)
        if len(data) > FILE_MAX_BYTES:
            return _Read("odd", real, TOO_LARGE)
        self.read_bytes += len(data)
        if self.read_bytes > ALL_MAX_BYTES:
            self.stop(TOO_MUCH)
        if b"\0" in data:
            return _Read("odd", real, NOT_TEXT)
        return _Read("text", real, text=_decoded(data), data=data)

    def add(self, path: str, real: str, scope: str, chars: int | None, *,
            reason: str | None = None, needs_approval: bool = False) -> None:
        """List one file, once; a file of blanks alone is not listed."""
        if len(self.files) >= MAX_FILES:
            self.stop(TOO_MANY_FILES)
        self.mark(real)
        if chars == 0:
            return
        tokens = None if chars is None else rounded_tokens(chars, self.harness)
        self.files.append(OwnFile(path=path, scope=scope, chars=chars, tokens=tokens,
                                  reason=reason, needs_approval=needs_approval))

    def plain(self, path: str, scope: str) -> _Read:
        """Read and list `path` as the tool passes it on whole."""
        got = self.read(path)
        if got.state == "odd":
            self.add(path, got.real, scope, None, reason=got.reason)
        elif got.state == "text":
            self.add(path, got.real, scope, 0 if _blank(got.text) else len(got.text))
        return got

    # -- config files

    def config_text(self, path: str) -> str | None:
        """A config file's text, None when it is not there. Raises `_Unknown`, naming the
        file, when it is there and cannot be read."""
        self.tick()
        real = self.reach(path)
        if real is None:
            self.gap(NETWORK)
            return None
        if not os.path.lexists(real):
            return None
        try:
            st = os.stat(real)
            if not stat.S_ISREG(st.st_mode) or st.st_size > SETTINGS_MAX_BYTES:
                raise _Unknown(f"{path} cannot be read")
            with open(real, "rb") as fh:
                data = fh.read(SETTINGS_MAX_BYTES + 1)
            if len(data) > SETTINGS_MAX_BYTES:
                raise _Unknown(f"{path} cannot be read")
            return data.decode("utf-8").removeprefix("\ufeff")
        except (OSError, ValueError, UnicodeError):
            raise _Unknown(f"{path} cannot be read") from None


def _decoded(data: bytes) -> str:
    return data.decode("utf-8", "replace").removeprefix("\ufeff")


def _blank(text: str) -> bool:
    return not text.strip()


# -- pure path functions -----------------------------------------------------------------


def _is_network(path: str, *, windows: bool) -> bool:
    """Whether `path` leads to the network: a share (`\\\\server\\share` or
    `//server/share`, `\\\\wsl$` and `\\\\wsl.localhost` aside), or a path under `/net` or
    `/Network` on a system that isn't Windows."""
    if windows:
        text = path.replace("/", "\\")
        upper = text.upper()
        if upper.startswith(("\\\\?\\UNC\\", "\\\\.\\UNC\\")):
            text = "\\\\" + text[8:]
        elif text.startswith(("\\\\?\\", "\\\\.\\")):
            return False
        if not text.startswith("\\\\"):
            return False
        server = text[2:].split("\\", 1)[0].casefold()
        return bool(server) and server not in ("wsl$", "wsl.localhost")
    if path.startswith("//") and not path.startswith("///"):
        server = path[2:].split("/", 1)[0]
        return bool(server) and server.casefold() not in ("wsl$", "wsl.localhost")
    parts = path.split("/")
    return len(parts) > 1 and parts[0] == "" and parts[1] in ("net", "Network")


def _split_parts(path: str, *, windows: bool) -> tuple[str, list[str]]:
    """An absolute path's root (`/`, or a drive or share with its separator) and its
    names."""
    if not windows:
        return "/", [name for name in path.split("/") if name]
    drive, rest = ntpath.splitdrive(path)
    return drive + "\\", [name for name in rest.replace("/", "\\").split("\\") if name]


def _dirs_down(real_cwd: str, *, windows: bool) -> list[str]:
    """The folders from the highest down to `real_cwd`, the file system's root left out."""
    mod = ntpath if windows else posixpath
    top, names = _split_parts(real_cwd, windows=windows)
    out, here = [], top
    for name in names:
        here = mod.join(here, name)
        out.append(here)
    return out


def _dirs_up(real_cwd: str, *, windows: bool, stop_at: str | None = None) -> list[str]:
    """The folders from `real_cwd` up to `stop_at`, or to the file system's root."""
    mod = ntpath if windows else posixpath
    out, here = [], real_cwd
    while True:
        out.append(here)
        if stop_at is not None and mod.normcase(here) == mod.normcase(stop_at):
            return out
        parent = mod.dirname(here)
        if parent == here:
            return out
        here = parent


def _slashed(path: str, *, windows: bool) -> str:
    """`path` with `/` between its parts, as an exclude pattern is matched against it."""
    return path.replace("\\", "/") if windows else path


def _within(path: str, top: str, *, windows: bool) -> bool:
    mod = ntpath if windows else posixpath
    path, top = mod.normcase(path), mod.normcase(top)
    sep = "\\" if windows else "/"
    return path == top or path.startswith(top.rstrip(sep) + sep)


def _import_target(raw: str, base_dir: str, home: str | None, *, windows: bool
                   ) -> str | None:
    """The absolute path of a Claude Code import's text `raw` (the part after `@`, `\\ `
    for a space), named in a file in `base_dir`; None for no import."""
    if not raw or raw[0] in "\"'":
        return None
    text = raw.replace("\\ ", " ")
    if windows and ("\\" in text or not _windows_import_text(text)):
        return None
    mod = ntpath if windows else posixpath
    if text == "~" or text.startswith("~/"):
        if home is None:
            return None
        return mod.normpath(mod.join(home, text[2:]))
    if mod.isabs(text) and (not windows or ntpath.splitdrive(text)[0]):
        return mod.normpath(text)
    return mod.normpath(mod.join(base_dir, text))


def _windows_import_text(text: str) -> bool:
    """Whether the import has valid Windows path characters and no drive-relative prefix."""
    path = text[4:] if text.startswith(("//?/", "//./")) else text
    drive, tail = ntpath.splitdrive(path)
    if len(drive) == 2 and drive[1] == ":":
        letter = drive[0]
        if not (letter.isascii() and letter.isalpha() and tail.startswith("/")):
            return False
        path = tail
    return not any(char in ':*?<>"|' or ord(char) < 32 for char in path)


def _codex_bad_name(name: str, *, windows: bool) -> bool:
    """Whether a Codex fallback file name is passed over."""
    if name in ("", ".", "..") or "/" in name or "\0" in name:
        return True
    return windows and ("\\" in name or ":" in name)


# -- patterns ----------------------------------------------------------------------------

#: A pattern segment's tokens: a character, `?` (any one), `*` (any run) or a class.
_ANY = ("any",)
_STAR = ("star",)


def _braces(pattern: str) -> list[str] | None:
    """`pattern` with each `{a,b}` spelled out; None when a brace doesn't close or there
    are more than `BRACE_MAX` alternatives."""
    out: list[str] = []
    todo = [pattern]
    while todo:
        one = todo.pop()
        opened = _brace_at(one)
        if opened is None:
            return None
        if opened < 0:
            out.append(one)
            if len(out) > BRACE_MAX:
                return None
            continue
        depth, at, cuts = 0, opened, []
        end = -1
        while at < len(one):
            char = one[at]
            if char == "\\":
                at += 2
                continue
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end = at
                    break
            elif char == "," and depth == 1:
                cuts.append(at)
            at += 1
        if end < 0:
            return None
        if not cuts:
            todo.append(one[:opened] + "\\{" + one[opened + 1:end] + "\\}" + one[end + 1:])
            continue
        bounds = [opened, *cuts, end]
        for left, right in zip(bounds, bounds[1:], strict=False):
            todo.append(one[:opened] + one[left + 1:right] + one[end + 1:])
        if len(out) + len(todo) > BRACE_MAX:
            return None
    return sorted(set(out))


def _brace_at(pattern: str) -> int | None:
    """Where the first unescaped `{` is, -1 for none; None for a `}` with no `{`."""
    depth, at = 0, 0
    first = -1
    while at < len(pattern):
        char = pattern[at]
        if char == "\\":
            at += 2
            continue
        if char == "{":
            if first < 0:
                first = at
            depth += 1
        elif char == "}":
            depth -= 1
            if depth < 0:
                return None
        at += 1
    if depth != 0:
        return None
    return first


def _segment(text: str) -> list | None:
    """One segment's tokens; None when a class doesn't close."""
    tokens: list = []
    at = 0
    while at < len(text):
        char = text[at]
        if char == "\\" and at + 1 < len(text):
            tokens.append(text[at + 1])
            at += 2
        elif char == "*":
            if not tokens or tokens[-1] is not _STAR:
                tokens.append(_STAR)
            at += 1
        elif char == "?":
            tokens.append(_ANY)
            at += 1
        elif char == "[":
            end = at + 1
            if end < len(text) and text[end] in "!^":
                end += 1
            if end < len(text) and text[end] == "]":
                end += 1
            end = text.find("]", end)
            if end < 0:
                return None
            body = text[at + 1:end]
            negate = body[:1] in ("!", "^")
            body = body[1:] if negate else body
            ranges = []
            pos = 0
            while pos < len(body):
                if pos + 2 < len(body) and body[pos + 1] == "-":
                    ranges.append((body[pos], body[pos + 2]))
                    pos += 3
                else:
                    ranges.append((body[pos], body[pos]))
                    pos += 1
            tokens.append(("class", negate, tuple(ranges)))
            at = end + 1
        else:
            tokens.append(char)
            at += 1
    return tokens


def _one(token, char: str, *, fold: bool) -> bool:
    if token is _ANY:
        return True
    if isinstance(token, str):
        return token == char or (fold and token.casefold() == char.casefold())
    _, negate, ranges = token
    chars = (char, char.casefold(), char.upper()) if fold else (char,)
    hit = any(low <= one <= high for one in chars for low, high in ranges)
    return hit != negate


def _segment_matches(tokens: list, name: str, *, fold: bool, dots: bool) -> bool:
    """Whether a segment's tokens match the name `name`: a wildcard match that backs up
    to the last `*` alone, so no pattern makes it run long."""
    if name.startswith(".") and not dots and tokens[:1] != ["."]:
        return False
    t = n = 0
    star_t, star_n = -1, 0
    while n < len(name):
        if t < len(tokens) and tokens[t] is _STAR:
            star_t, star_n = t, n
            t += 1
        elif t < len(tokens) and _one(tokens[t], name[n], fold=fold):
            t += 1
            n += 1
        elif star_t >= 0:
            t = star_t + 1
            star_n += 1
            n = star_n
        else:
            return False
    while t < len(tokens) and tokens[t] is _STAR:
        t += 1
    return t == len(tokens)


def _compiled(pattern: str) -> list[list] | None:
    """A pattern as its alternatives, each a list of segments (`**`, or tokens); None
    for one that can't be read."""
    if not isinstance(pattern, str) or not pattern:
        return None
    spelled = _braces(pattern)
    if spelled is None:
        return None
    out = []
    for one in spelled:
        segments: list = []
        for part in one.split("/"):
            if part == "**":
                if not segments or segments[-1] != "**":
                    segments.append("**")
                continue
            tokens = _segment(part)
            if tokens is None:
                return None
            segments.append(tokens)
        out.append(segments)
    return out


def _glob_match(pattern: str, path: str, *, fold: bool, dots: bool = True) -> bool:
    """Whether `path` (with `/` between its parts) matches `pattern`, part by part: `**`
    any number of parts, `*` and `?` within a part, `[...]` a class and `{a,b}` either. A
    pattern that can't be read matches nothing."""
    compiled = _compiled(pattern)
    if compiled is None:
        return False
    names = path.split("/")
    return any(_parts_match(segments, names, fold=fold, dots=dots) for segments in compiled)


def _parts_match(segments: list, names: list[str], *, fold: bool, dots: bool) -> bool:
    s = n = 0
    star_s, star_n = -1, 0
    while n < len(names):
        if s < len(segments) and segments[s] == "**":
            star_s, star_n = s, n
            s += 1
        elif (s < len(segments)
              and _segment_matches(segments[s], names[n], fold=fold, dots=dots)):
            s += 1
            n += 1
        elif star_s >= 0 and (dots or not names[star_n].startswith(".")):
            s = star_s + 1
            star_n += 1
            n = star_n
        else:
            return False
    while s < len(segments) and segments[s] == "**":
        s += 1
    return s == len(segments)


def _wild(segment: str) -> bool:
    return any(char in segment for char in "*?[{")


# -- the launch's settings ---------------------------------------------------------------


def _words(value: object) -> list[str]:
    """A list setting's words, the ones that are no `str` left out."""
    if not isinstance(value, (list, tuple)):
        return []
    return [one for one in value if isinstance(one, str)]


def _flag_values(words: list[str], flag: str, *, variadic: bool = False) -> list[str]:
    """The values `flag` takes in `words`: the next word or after `=`; with `variadic`,
    every word up to the next that starts with `-`."""
    out = []
    at = 0
    while at < len(words):
        word = words[at]
        if word.startswith(flag + "="):
            out.append(word[len(flag) + 1:])
        elif word == flag:
            at += 1
            while at < len(words) and not words[at].startswith("-"):
                out.append(words[at])
                if not variadic:
                    break
                at += 1
            continue
        at += 1
    return out


def _string(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _truthy(value: object) -> bool:
    return str(value).strip().lower() in _TRUE


# -- Claude Code ---------------------------------------------------------------------------


@dataclass
class _ClaudeSettings:
    """One settings source read: its `source`, path and object."""

    source: str
    path: str
    data: Mapping[str, object]


@dataclass
class _ClaudeRun:
    """What one Claude Code search keeps between its files."""

    search: _Search
    excludes: list[str]
    home: str | None
    #: Claude Code's own folder, by its real path: the walk's `.claude` there is it.
    own_dir: str | None = None


def _claude(search: _Search) -> None:
    from .claude_host import SAFE_MODE_ENV, SIMPLE_ENV

    words = _words(search.settings.get("extra_flags"))
    if any(flag in words for flag in _CLAUDE_OFF_FLAGS):
        search.note = "Claude Code reads no instruction files for this launch"
        return
    given = _flag_values(words, "--setting-sources")
    sources = ({"user", "project", "local"} if not given
               else {one.strip() for one in given[-1].split(",")})
    read = _claude_settings(search, sources, words)
    off_names = (DISABLE_CLAUDE_MDS_ENV, SIMPLE_ENV, SAFE_MODE_ENV)
    for name in off_names:
        answer = _claude_switch(search, read, name)
        if answer is None:
            raise _Unknown(f"Claude Code's environment and settings disagree on {name}")
        if answer:
            search.note = "Claude Code reads no instruction files for this launch"
            return
    excludes = [one for got in read for one in _words(got.data.get("claudeMdExcludes"))]
    run = _ClaudeRun(search, excludes, search.home())
    mode = _claude_mode(read)
    managed = [got for got in read if got.source == "managed"]
    places = _settings_places(search.env, search.given_cwd)
    managed_path = places.get("managed")
    # Every project: the managed file and text, then the person's own.
    if managed_path is not None:
        managed_dir = os.path.dirname(os.path.abspath(managed_path))
        _claude_file(run, os.path.join(managed_dir, "CLAUDE.md"), EVERY_PROJECT,
                     managed=True)
    texts = [got for got in managed if _string(got.data.get("claudeMd"))]
    if texts:
        last = texts[-1]
        _claude_text(run, last.path, str(last.data["claudeMd"]))
    if mode == "managed-only":
        return
    user_home = _claude_home(search)
    run.own_dir = None if user_home is None else search.reach(user_home)
    if "user" in sources and user_home is not None:
        _claude_file(run, os.path.join(user_home, "CLAUDE.md"), EVERY_PROJECT)
        for path, _linked in _claude_rules(search, os.path.join(user_home, "rules")):
            _claude_file(run, path, EVERY_PROJECT, rule=True)
    # This folder: from the highest folder down.
    walk_dirs = _dirs_down(search.cwd, windows=search.windows)
    own_claude = (None if user_home is None
                  else search.reach(os.path.join(user_home, "CLAUDE.md")))
    agents = mode == "claude-md-and-agents-md" or (
        mode == "default" and not _claude_has_own(search, walk_dirs, sources, own_claude))
    for one_dir in walk_dirs:
        _claude_dir(run, one_dir, sources, agents=agents and "project" in sources)
    # Added folders.
    added = _claude_switch(search, read, ADDED_DIRS_CLAUDE_MD_ENV)
    if added is None:
        search.gap("Claude Code's environment and settings disagree on its added folders")
    elif added:
        dirs = [*_words(search.settings.get("add_dir")),
                *_flag_values(words, "--add-dir", variadic=True)]
        for one in dirs:
            one_dir = os.path.join(search.cwd, _home_path(one, run.home))
            real = search.reach(os.path.abspath(one_dir))
            if real is None:
                search.gap(NETWORK)
                continue
            _claude_dir(run, real, sources, agents=False)


def _home_path(text: str, home: str | None) -> str:
    if (text == "~" or text.startswith(("~/", "~\\"))) and home is not None:
        return os.path.join(home, text[2:])
    return text


def _claude_home(search: _Search) -> str | None:
    from moxi.paths import claude_home

    try:
        return os.path.abspath(claude_home(search.env))
    except (LookupError, OSError, ValueError):
        return None


def _claude_settings(search: _Search, sources: set[str],
                     words: list[str]) -> list[_ClaudeSettings]:
    """The settings files a Claude Code launch reads, in order: managed (its drop-ins
    after it), the person's, the project's, the project's local one and the launch's.
    Raises `_Unknown` for one that is there and cannot be read."""
    places = _settings_places(search.env, search.given_cwd)
    out: list[_ClaudeSettings] = []

    def one(source: str, path: str) -> None:
        if search.reach(os.path.abspath(path)) is None:
            search.gap(NETWORK)
            return
        data = search.reads.data(Path(path))
        if data is False or data is True:
            raise _Unknown(f"{path} cannot be read")
        if data is not None:
            out.append(_ClaudeSettings(source, str(path), data))

    managed = places.get("managed")
    if managed is not None:
        one("managed", str(managed))
        drop_dir = os.path.join(os.path.dirname(str(managed)), "managed-settings.d")
        if search.kind(drop_dir) == "dir":
            for entry in search.listing(drop_dir):
                if entry.name.endswith(".json") and not entry.name.startswith("."):
                    one("managed", os.path.join(drop_dir, entry.name))
    for source in ("user", "project", "local"):
        if source in sources and source in places:
            one(source, str(places[source]))
    launch = [*([search.settings["settings"]] if isinstance(search.settings.get("settings"),
                                                           str) else []),
              *_flag_values(words, "--settings")]
    for given in launch:
        text = given.strip()
        if not text:
            continue
        if text.startswith("{"):
            try:
                data = _json_object(text)
            except ValueError:
                raise _Unknown("the launch's settings cannot be read") from None
            out.append(_ClaudeSettings("launch", "the launch's settings", data))
            continue
        path = os.path.join(search.cwd, _home_path(text, search.home()))
        one("launch", os.path.abspath(path))
    return out


def _json_object(text: str) -> Mapping[str, object]:
    import json

    try:
        found = json.loads(text)
    except (ValueError, RecursionError):
        raise ValueError("not JSON") from None
    if not isinstance(found, dict):
        raise ValueError("not an object")
    return found


def _claude_switch(search: _Search, read: list[_ClaudeSettings], name: str) -> bool | None:
    """Whether variable `name` is on for the launch, from `env` and the settings files'
    `env` parts; None when they give it different answers."""
    answers = set()
    if name in search.env:
        answers.add(_truthy(search.env[name]))
    for got in read:
        part = got.data.get("env")
        if isinstance(part, dict) and name in part:
            value = part[name]
            if isinstance(value, bool):
                answers.add(value)
            elif isinstance(value, (str, int, float)):
                answers.add(_truthy(value))
    if len(answers) > 1:
        return None
    return bool(answers) and answers.pop()


def _claude_mode(read: list[_ClaudeSettings]) -> str:
    """The `instructionFiles` option of Claude Code's `AGENTS.md` plugin: managed settings
    over the launch's, those over the person's; `claude-md` while the plugin is off."""
    ranked = ([got for got in read if got.source == "managed"][::-1]
              + [got for got in read if got.source == "launch"][::-1]
              + [got for got in read if got.source == "user"])
    for got in ranked:
        plugins = got.data.get("enabledPlugins")
        if isinstance(plugins, dict):
            values = [plugins[name] for name in AGENTS_PLUGINS
                      if isinstance(plugins.get(name), bool)]
            if values:
                if values[0] is False:
                    return "claude-md"
                break
    for got in ranked:
        configs = got.data.get("pluginConfigs")
        if not isinstance(configs, dict):
            continue
        for name in AGENTS_PLUGINS:
            config = configs.get(name)
            options = config.get("options") if isinstance(config, dict) else None
            value = options.get("instructionFiles") if isinstance(options, dict) else None
            if isinstance(value, str):
                return value if value in INSTRUCTION_FILES_MODES else "default"
    return "default"


def _claude_has_own(search: _Search, walk_dirs: list[str], sources: set[str],
                    own_claude: str | None) -> bool:
    """Whether a folder of the walk has a `CLAUDE.md`, `.claude/CLAUDE.md` or
    `CLAUDE.local.md` (the person's own in Claude Code's folder aside)."""
    names = [*(("CLAUDE.md", os.path.join(".claude", "CLAUDE.md")) if "project" in sources
               else ()), *(("CLAUDE.local.md",) if "local" in sources else ())]
    for one_dir in walk_dirs:
        for name in names:
            path = os.path.join(one_dir, name)
            if search.kind(path) != "file":
                continue
            real = search.reach(path)
            if own_claude is not None and real is not None and search.is_same(real, own_claude):
                continue
            return True
    return False


def _claude_dir(run: _ClaudeRun, one_dir: str, sources: set[str], *, agents: bool) -> None:
    search = run.search
    dot = search.reach(os.path.join(one_dir, ".claude"))
    # The home folder's `.claude` is Claude Code's own folder: its files are the person's.
    own = (dot is not None and run.own_dir is not None
           and search.is_same(dot, run.own_dir))
    if "project" in sources:
        _claude_file(run, os.path.join(one_dir, "CLAUDE.md"), THIS_DIR)
        if not own:
            _claude_file(run, os.path.join(one_dir, ".claude", "CLAUDE.md"), THIS_DIR)
        rules = [] if own else _claude_rules(search, os.path.join(one_dir, ".claude", "rules"))
        for path, linked in rules:
            approval = False
            if linked:
                real = search.reach(path)
                approval = real is not None and not _within(real, search.cwd,
                                                            windows=search.windows)
            _claude_file(run, path, THIS_DIR, rule=True, approval=approval)
    if "local" in sources:
        _claude_file(run, os.path.join(one_dir, "CLAUDE.local.md"), THIS_DIR)
    if agents:
        _claude_file(run, os.path.join(one_dir, "AGENTS.md"), THIS_DIR)
        _claude_file(run, os.path.join(one_dir, ".claude", "AGENTS.md"), THIS_DIR)


def _claude_rules(search: _Search, rules_dir: str) -> list[tuple[str, bool]]:
    """Every `*.md` under `rules_dir`, subfolders too, links followed once, sorted by its
    path under the folder; each with whether a link led to it."""
    if search.kind(rules_dir) != "dir":
        return []
    parent_real = search.reach(os.path.dirname(rules_dir))
    rules_real = search.reach(rules_dir)
    linked0 = (parent_real is None or rules_real is None
               or search.key(os.path.join(parent_real, "rules")) != search.key(rules_real))
    found: list[tuple[str, str, bool]] = []
    visited: set[str] = set()

    def walk(lexical: str, under: str, *, linked: bool) -> None:
        real = search.reach(lexical)
        if real is None or search.key(real) in visited:
            return
        visited.add(search.key(real))
        for entry in search.listing(lexical):
            path = os.path.join(lexical, entry.name)
            rel = f"{under}/{entry.name}" if under else entry.name
            try:
                is_link = entry.is_symlink() or (hasattr(entry, "is_junction")
                                                 and entry.is_junction())
            except OSError:
                continue
            kind = search.kind(path)
            if kind == "dir":
                walk(path, rel, linked=linked or is_link)
            elif kind in ("file", "other") and entry.name.endswith(".md"):
                found.append((rel, path, linked or is_link))

    walk(rules_dir, "", linked=linked0)
    return [(path, linked) for _, path, linked in sorted(found)]


def _claude_excluded(run: _ClaudeRun, path: str, real: str) -> bool:
    search = run.search
    shown = {_slashed(path, windows=search.windows), _slashed(real, windows=search.windows)}
    return any(_glob_match(pattern, one, fold=search.windows)
               for pattern in run.excludes for one in shown)


def _claude_file(run: _ClaudeRun, path: str, scope: str, *, depth: int = 0,
                 approval: bool = False, rule: bool = False, managed: bool = False) -> None:
    """Read, measure and list one Claude Code file, then its imports."""
    search = run.search
    search.tick()
    real = search.reach(path)
    if real is None:
        search.gap(NETWORK)
        return
    if not managed and _claude_excluded(run, path, real):
        return
    got = search.read(path)
    if got.state in ("absent", "seen"):
        return
    if got.state == "odd":
        search.add(path, got.real, scope, None, reason=got.reason, needs_approval=approval)
        return
    text = got.text
    if rule:
        front, body = _frontmatter(text)
        if front is not None and _has_paths(front):
            return
        text = body
    _claude_listed(run, path, got.real, text, scope, depth=depth, approval=approval)


def _claude_text(run: _ClaudeRun, path: str, text: str) -> None:
    """The managed settings' `claudeMd` text, listed under its settings file's path for
    every project; no exclude takes it away."""
    search = run.search
    real = search.reach(os.path.abspath(path)) or os.path.abspath(path)
    if search.is_seen(real):
        return
    _claude_listed(run, path, real, text, EVERY_PROJECT, depth=0, approval=False)


def _claude_listed(run: _ClaudeRun, path: str, real: str, text: str, scope: str, *,
                   depth: int, approval: bool) -> None:
    search = run.search
    kept = _without_comments(text, tick=search.tick)
    search.add(path, real, scope, 0 if _blank(kept) else len(kept), needs_approval=approval)
    if depth >= IMPORT_HOPS:
        return
    base = os.path.dirname(path)
    for raw in _imports(kept):
        target = _import_target(raw, base, run.home, windows=search.windows)
        if target is None:
            continue
        needs = approval
        if scope == THIS_DIR and not needs:
            target_real = search.reach(target)
            needs = target_real is not None and not _within(target_real, search.cwd,
                                                            windows=search.windows)
        _claude_file(run, target, scope, depth=depth + 1, approval=needs)


def _frontmatter(text: str) -> tuple[str | None, str]:
    """A rule's frontmatter, between `---` on the first line and the next `---`, and the
    text after it; None and the whole text when it has none."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n").rstrip() != "---":
        return None, text
    for at in range(1, len(lines)):
        if lines[at].rstrip("\r\n").rstrip() == "---":
            return "".join(lines[1:at]), "".join(lines[at + 1:])
    return None, text


def _has_paths(front: str) -> bool:
    """Whether the frontmatter's top-level `paths` holds at least one pattern: a string,
    a `[...]` list or a list of `- ` lines."""
    lines = front.splitlines()
    for at, line in enumerate(lines):
        if not line.startswith("paths:"):
            continue
        value = _yaml_bare(line[len("paths:"):])
        if value:
            if value.startswith("["):
                inner = value.strip("[]")
                return any(_yaml_bare(one) for one in inner.split(","))
            return True
        for item in lines[at + 1:]:
            if not item.strip() or item.lstrip().startswith("#"):
                continue
            if not item[:1].isspace() and not item.startswith("-"):
                return False
            stripped = item.strip()
            if stripped.startswith("-") and _yaml_bare(stripped[1:]):
                return True
        return False
    return False


def _yaml_bare(text: str) -> str:
    """A YAML scalar's text, its comment and quotes left out."""
    text = text.strip()
    if text.startswith("#"):
        return ""
    if text and text[0] in "\"'":
        return text[1:].split(text[0], 1)[0].strip()
    return text.split(" #", 1)[0].strip()


def _fence(line: str) -> str | None:
    """The fence a line opens or closes (its run of backticks or tildes), or None."""
    stripped = line.lstrip(" ")
    if len(line) - len(stripped) > 3:
        return None
    for char in "`~":
        if stripped.startswith(char * 3):
            run = len(stripped) - len(stripped.lstrip(char))
            if char == "`" and stripped.find("`", run) >= 0:
                return None
            return char * run
    return None


def _without_comments(text: str, *, tick: Callable[[], None]) -> str:
    """`text` with each HTML comment that begins a line (up to three spaces before it),
    outside fenced code, taken out up to its `-->`; the rest of that line stays. One
    inside a line, in a fence, or that never closes stays."""
    out: list[str] = []
    fence: str | None = None
    position = resume = 0
    for line in text.splitlines(keepends=True):
        tick()
        start = position
        position += len(line)
        if start < resume:
            continue
        mark = _fence(line)
        if fence is not None:
            if _closes(line, mark, fence):
                fence = None
        elif mark is not None:
            fence = mark
        else:
            stripped = line.lstrip(" ")
            lead = len(line) - len(stripped)
            if lead <= 3 and stripped.startswith("<!--"):
                end = text.find("-->", start + lead + 4)
                if end < 0:
                    out.append(text[start:])
                    break
                # Keep the rest of the closing line through the next LF as written.
                cut = text.find("\n", end + 3)
                resume = len(text) if cut < 0 else cut + 1
                out.extend((line[:lead], text[end + 3:resume]))
                continue
        out.append(line)
    tick()
    return "".join(out)


def _closes(line: str, mark: str | None, fence: str) -> bool:
    """Whether `line`, whose fence mark is `mark`, closes the open `fence`."""
    return (mark is not None and mark[0] == fence[0] and len(mark) >= len(fence)
            and not line.strip().lstrip(mark[0]))


def _imports(text: str) -> Iterator[str]:
    """The text after each `@` that begins a word, outside fenced code and code spans:
    up to white space, `\\ ` a space in it."""
    fence: str | None = None
    for line in text.splitlines():
        mark = _fence(line)
        if fence is not None:
            if _closes(line, mark, fence):
                fence = None
            continue
        if mark is not None:
            fence = mark
            continue
        plain = _without_spans(line)
        at = 0
        while True:
            at = plain.find("@", at)
            if at < 0:
                break
            if at > 0 and not plain[at - 1].isspace():
                at += 1
                continue
            end = at + 1
            while end < len(plain) and not plain[end].isspace():
                if plain[end] == "\\" and end + 1 < len(plain) and plain[end + 1] == " ":
                    end += 2
                    continue
                end += 1
            raw = plain[at + 1:end]
            if raw:
                yield raw
            at = end


def _without_spans(line: str) -> str:
    """`line` with each code span blanked out."""
    out = []
    at = 0
    while at < len(line):
        if line[at] != "`":
            out.append(line[at])
            at += 1
            continue
        run_end = at
        while run_end < len(line) and line[run_end] == "`":
            run_end += 1
        ticks = line[at:run_end]
        close = line.find(ticks, run_end)
        while close >= 0 and close + len(ticks) < len(line) and line[close + len(ticks)] == "`":
            close = line.find(ticks, close + len(ticks) + 1)
        if close < 0:
            out.append(ticks)
            at = run_end
            continue
        out.append(" " * (close + len(ticks) - at))
        at = close + len(ticks)
    return "".join(out)


# -- Codex ---------------------------------------------------------------------------------


def _codex(search: _Search) -> None:
    from moxi.harnesses import own_dir

    try:
        found = own_dir("codex", search.env)
        codex_dir = None if found is None else os.path.abspath(found)
    except (LookupError, OSError, ValueError):
        codex_dir = None
    words = _words(search.settings.get("extra_flags"))
    layers = _codex_layers(search, codex_dir, words)
    # Every project: the first of the two that isn't blank, its ends' blanks left out.
    if codex_dir is not None:
        for name in _CODEX_NAMES:
            path = os.path.join(codex_dir, name)
            got = search.read(path)
            if got.state == "odd":
                search.add(path, got.real, EVERY_PROJECT, None, reason=got.reason)
                break
            if got.state == "text" and not _blank(got.text):
                search.add(path, got.real, EVERY_PROJECT, len(got.text.strip()))
                break
            if got.state == "seen":
                break
    # This folder: the root, then trust, then the project's own config.
    outer = _codex_merged(layers)
    markers = _codex_list(outer, "project_root_markers")
    markers = list(_CODEX_MARKERS) if markers is None else markers
    root = _codex_root(search, markers)
    if _codex_untrusted(search, outer):
        return
    walk_dirs = _dirs_up(search.cwd, windows=search.windows, stop_at=root)[::-1]
    project_layers = []
    for one_dir in walk_dirs:
        project_layers += _codex_file_layer(search, os.path.join(one_dir, ".codex",
                                                                  "config.toml"))
    project_layers = [{k: v for k, v in layer.items() if k != "project_root_markers"}
                      for layer in project_layers]
    merged = _codex_merged([*layers[:3], *project_layers, *layers[3:]])
    fallbacks = _codex_list(merged, "project_doc_fallback_filenames") or []
    limit = merged.get("project_doc_max_bytes")
    limit = (limit if isinstance(limit, int) and not isinstance(limit, bool) and limit >= 0
             else CODEX_DOC_MAX_BYTES)
    names = [*_CODEX_NAMES, *(one for one in fallbacks
                              if not _codex_bad_name(one, windows=search.windows))]
    left = limit
    for one_dir in walk_dirs:
        if left <= 0:
            return
        for name in names:
            path = os.path.join(one_dir, name)
            got = search.read(path)
            if got.state == "absent":
                continue
            if got.state == "odd":
                search.add(path, got.real, THIS_DIR, None, reason=got.reason)
                search.gap(CODEX_UNSIZED)
                return
            if got.state == "seen":
                size = _codex_seen_size(got.real)
                if size is None:
                    search.gap(CODEX_UNSIZED)
                    return
                left -= size
                break
            if _blank(got.text):
                break
            data = got.data
            if len(data) > left:
                kept = _decoded(data[:left])
                search.add(path, got.real, THIS_DIR, len(kept))
                return
            left -= len(data)
            search.add(path, got.real, THIS_DIR, len(got.text))
            break


def _codex_seen_size(real: str) -> int | None:
    """The bytes of a file listed before, which Codex's limit counts again; None when its
    size can't be had."""
    try:
        return os.stat(real).st_size
    except (OSError, ValueError):
        return None


def _codex_layers(search: _Search, codex_dir: str | None, words: list[str]) -> list[dict]:
    """Codex's config layers outside the project, in order: the administrator's, the
    person's, the profile's, then the launch's overrides (a fourth-place list)."""
    admin = _admin_dir(search, "codex")
    layers: list[dict] = []
    layers.append(_first(_codex_file_layer(search, os.path.join(admin, "config.toml")))
                  if admin else {})
    layers.append(_first(_codex_file_layer(search, os.path.join(codex_dir, "config.toml")))
                  if codex_dir else {})
    profiles = [*([search.settings["profile"]] if _string(search.settings.get("profile"))
                  else []), *_flag_values(words, "-p"), *_flag_values(words, "--profile")]
    profile = profiles[-1].strip() if profiles else None
    if profile and codex_dir and not _codex_bad_name(profile, windows=search.windows) and (
            "\\" not in profile):
        layers.append(_first(_codex_file_layer(
            search, os.path.join(codex_dir, f"{profile}.config.toml"))))
    else:
        layers.append({})
    launch: dict = {}
    overrides = [*_words(search.settings.get("config")), *_flag_values(words, "-c"),
                 *_flag_values(words, "--config")]
    for one in overrides:
        parsed = _codex_override(one)
        if parsed is not None:
            launch = _merged(launch, parsed)
    if search.settings.get("trust_cwd") is True:
        launch = _merged(launch, {"projects": {search.given_cwd: {"trust_level": "trusted"}}})
    layers.append(launch)
    return layers


def _first(layers: list[dict]) -> dict:
    return layers[0] if layers else {}


def _codex_file_layer(search: _Search, path: str) -> list[dict]:
    text = search.config_text(path)
    if text is None:
        return []
    try:
        return [tomllib.loads(text)]
    except (tomllib.TOMLDecodeError, ValueError, RecursionError):
        raise _Unknown(f"{path} cannot be read") from None


def _codex_override(text: str) -> dict | None:
    """One `key=value` override as a table; a value that isn't TOML is a string."""
    key, eq, value = text.partition("=")
    if not eq or not key.strip() or "\n" in text or "\r" in text:
        return None
    try:
        shape = tomllib.loads(f"{key.strip()} = 0")
    except (tomllib.TOMLDecodeError, ValueError):
        return None
    path = []
    here: object = shape
    while isinstance(here, dict):
        if len(here) != 1:
            return None
        (name, here), = here.items()
        path.append(name)
    try:
        parsed = tomllib.loads(f"v = {value.strip()}")
        leaf: object = parsed["v"] if list(parsed) == ["v"] else value.strip()
    except (tomllib.TOMLDecodeError, ValueError, RecursionError):
        leaf = value.strip()
    out: object = leaf
    for name in reversed(path):
        out = {name: out}
    return out if isinstance(out, dict) else None


def _merged(base: dict, over: dict) -> dict:
    """`over` laid on `base`: tables merged, any other value (a list as a whole) replaced."""
    out = dict(base)
    for name, value in over.items():
        if isinstance(value, dict) and isinstance(out.get(name), dict):
            out[name] = _merged(out[name], value)
        else:
            out[name] = value
    return out


#: The Codex keys this search reads, with the type each must have.
_CODEX_TYPES = {"project_root_markers": list, "project_doc_fallback_filenames": list,
                "project_doc_max_bytes": int, "projects": dict}


def _codex_merged(layers: list[dict]) -> dict:
    """The layers merged, later winning; a key of the wrong type reads as not given."""
    out: dict = {}
    for layer in layers:
        clean = {}
        for name, value in layer.items():
            want = _CODEX_TYPES.get(name)
            if want is None:
                continue
            if want is int and (isinstance(value, bool) or not isinstance(value, int)):
                continue
            if want is list and not (isinstance(value, list)
                                     and all(isinstance(one, str) for one in value)):
                continue
            if not isinstance(value, want):
                continue
            clean[name] = value
        out = _merged(out, clean)
    return out


def _codex_list(merged: dict, name: str) -> list[str] | None:
    value = merged.get(name)
    return list(value) if isinstance(value, list) else None


def _codex_root(search: _Search, markers: list[str]) -> str:
    """The nearest folder, the launch's or above, that holds one of `markers`; the
    launch's folder with none."""
    if not markers:
        return search.cwd
    for one_dir in _dirs_up(search.cwd, windows=search.windows):
        for marker in markers:
            if search.kind(os.path.join(one_dir, marker)) in ("file", "dir", "other"):
                return one_dir
    return search.cwd


def _codex_untrusted(search: _Search, outer: dict) -> bool:
    """Whether Codex's config outside the project calls the project untrusted: by the
    folder as given, its real path, then the repository's top folder (a linked worktree's
    main checkout)."""
    if search.settings.get("trust_cwd") is True:
        return False
    projects = outer.get("projects")
    if not isinstance(projects, dict):
        return False
    keys = [search.given_cwd, search.cwd]
    top = _repository_top(search)
    if top is not None:
        keys.append(top)
    for key in keys:
        entry = projects.get(key)
        if isinstance(entry, dict) and "trust_level" in entry:
            return entry.get("trust_level") == "untrusted"
    return False


def _repository_top(search: _Search) -> str | None:
    """The folder that holds the nearest `.git`, or a linked worktree's main checkout."""
    for one_dir in _dirs_up(search.cwd, windows=search.windows):
        marker = os.path.join(one_dir, ".git")
        kind = search.kind(marker)
        if kind == "dir":
            return one_dir
        if kind == "file":
            try:
                text = search.config_text(marker) or ""
            except _Unknown:
                return one_dir
            for line in text.splitlines():
                if line.startswith("gitdir:"):
                    gitdir = os.path.normpath(os.path.join(one_dir, line[7:].strip()))
                    parts = _split_parts(gitdir, windows=search.windows)[1]
                    if len(parts) >= 3 and parts[-2] == "worktrees" and (
                            parts[-3] == ".git"):
                        return os.path.dirname(os.path.dirname(os.path.dirname(gitdir)))
            return one_dir
    return None


def _admin_dir(search: _Search, tool: str) -> str | None:
    """The administrator's folder `tool` reads on this system, from `ADMIN_DIRS`."""
    table = ADMIN_DIRS.get(tool, {})
    place = table.get(sys.platform, table.get("linux"))
    if isinstance(place, str):
        return place
    if isinstance(place, tuple) and place:
        base = search.env.get(place[0]) or search.env.get(place[0].upper())
        return os.path.join(base, *place[1:]) if base else None
    return None


# -- OpenCode ------------------------------------------------------------------------------


@dataclass
class _Entry:
    """One entry of OpenCode's `instructions`, and whether a project's file gave it."""

    text: str
    from_project: bool


def _opencode(search: _Search) -> None:
    from .acp.opencode import CONFIG_ENV

    env = search.env
    home = search.home()
    no_claude = (any(env.get(name, "").strip().lower() in _TRUE
                     for name in (OPENCODE_DISABLE_CLAUDE_CODE_ENV,
                                  OPENCODE_DISABLE_CLAUDE_PROMPT_ENV))
                 or search.settings.get("read_claude_code") is False)
    no_project = env.get(OPENCODE_DISABLE_PROJECT_CONFIG_ENV, "").strip().lower() in (
        "1", "true")
    xdg = env.get(XDG_CONFIG_HOME_ENV) or (os.path.join(home, ".config") if home else None)
    xdg_dir = os.path.join(xdg, "opencode") if xdg else None
    oc_dir = (os.path.abspath(_home_path(env[OPENCODE_CONFIG_DIR_ENV], home))
              if env.get(OPENCODE_CONFIG_DIR_ENV) else xdg_dir)
    top = _repository_dir(search)
    way_up = _dirs_up(search.cwd, windows=search.windows, stop_at=top)
    # The configs' entries, read first: a broken one makes the answer not known.
    entries: list[_Entry] = []
    if xdg_dir is not None:
        last = None
        for name in _OPENCODE_GLOBAL_CONFIGS:
            data = _opencode_config(search, os.path.join(xdg_dir, name))
            if data is not None and "instructions" in data:
                last = data
        entries += _opencode_entries(last, from_project=False)
    if env.get(OPENCODE_CONFIG_PATH_ENV):
        path = os.path.abspath(os.path.join(search.cwd, _home_path(
            env[OPENCODE_CONFIG_PATH_ENV], home)))
        entries += _opencode_entries(_opencode_config(search, path), from_project=False)
    if not no_project:
        for one_dir in way_up[::-1]:
            for name in _OPENCODE_CONFIGS:
                entries += _opencode_entries(_opencode_config(
                    search, os.path.join(one_dir, name)), from_project=True)
        for one_dir in way_up[::-1]:
            for name in _OPENCODE_CONFIGS:
                entries += _opencode_entries(_opencode_config(
                    search, os.path.join(one_dir, ".opencode", name)), from_project=True)
    for base in ((os.path.join(home, ".opencode") if home else None),
                 (os.path.abspath(_home_path(env[OPENCODE_CONFIG_DIR_ENV], home))
                  if env.get(OPENCODE_CONFIG_DIR_ENV) else None)):
        if base is not None:
            for name in _OPENCODE_CONFIGS:
                entries += _opencode_entries(_opencode_config(
                    search, os.path.join(base, name)), from_project=False)
    if env.get(CONFIG_ENV):
        try:
            content = _opencode_object(env[CONFIG_ENV])
        except ValueError:
            raise _Unknown(f"{CONFIG_ENV} cannot be read") from None
        entries += _opencode_entries(content, from_project=False, from_file=False)
    admin = _admin_dir(search, "opencode")
    if admin is not None:
        for name in _OPENCODE_CONFIGS:
            entries += _opencode_entries(_opencode_config(search, os.path.join(admin, name)),
                                         from_project=False)
    entries += [_Entry(one, from_project=True)
                for one in _words(search.settings.get("instruction_files"))]
    # Every project.
    if oc_dir is not None:
        path = os.path.join(oc_dir, "AGENTS.md")
        if search.kind(path) in ("file", "other"):
            search.plain(path, EVERY_PROJECT)
        elif home is not None and not no_claude:
            search.plain(os.path.join(home, ".claude", "CLAUDE.md"), EVERY_PROJECT)
    # This folder.
    if not no_project:
        for name in _OPENCODE_NAMES:
            if name == "CLAUDE.md" and no_claude:
                continue
            found = [os.path.join(one, name) for one in way_up
                     if search.kind(os.path.join(one, name)) in ("file", "other")]
            if found:
                for path in found:
                    search.plain(path, THIS_DIR)
                break
    # The configs' instructions.
    for entry in entries:
        _opencode_entry(search, entry, way_up=way_up, oc_dir=oc_dir, home=home,
                        no_project=no_project)


def _repository_dir(search: _Search) -> str | None:
    """The nearest folder, the launch's or above, that holds `.git`, a folder or a file."""
    for one_dir in _dirs_up(search.cwd, windows=search.windows):
        if search.kind(os.path.join(one_dir, ".git")) in ("dir", "file"):
            return one_dir
    return None


def _opencode_object(text: str) -> Mapping[str, object]:
    from .jsonc import read_object

    try:
        return read_object(text)
    except (ValueError, RecursionError):
        raise ValueError("not a JSON object") from None


def _opencode_config(search: _Search, path: str) -> Mapping[str, object] | None:
    text = search.config_text(path)
    if text is None:
        return None
    try:
        return _opencode_object(text)
    except ValueError:
        raise _Unknown(f"{path} cannot be read") from None


def _opencode_entries(data: Mapping[str, object] | None, *, from_project: bool,
                      from_file: bool = True) -> list[_Entry]:
    if data is None:
        return []
    return [_Entry(one, from_project=from_project or not from_file)
            for one in _words(data.get("instructions"))]


def _opencode_entry(search: _Search, entry: _Entry, *, way_up: list[str],
                    oc_dir: str | None, home: str | None, no_project: bool) -> None:
    text = entry.text.strip()
    if not text:
        return
    if text.startswith(("http://", "https://")):
        search.gap(WEB_ADDRESS)
        return
    if "{env:" in text or "{file:" in text:
        search.gap(FILLED_IN)
        return
    if text == "~" or text.startswith("~/"):
        if home is None:
            return
        text = os.path.join(home, text[2:])
    if os.path.isabs(text):
        scope = THIS_DIR if entry.from_project else EVERY_PROJECT
        one_dir, last = os.path.split(os.path.normpath(text))
        if not _wild(last):
            search.plain(os.path.join(one_dir, last), scope)
            return
        for path in _glob_files(search, one_dir, last, dots=False):
            search.plain(path, scope)
        return
    bases = ([oc_dir] if oc_dir else []) if no_project else way_up
    for base in bases:
        for path in _glob_files(search, base, text.replace("\\", "/"), dots=True):
            search.plain(path, THIS_DIR)


def _glob_files(search: _Search, base: str, pattern: str, *, dots: bool) -> list[str]:
    """The files under `base` that `pattern` (parts with `/` between) matches, sorted;
    `**` goes through no link."""
    compiled = _compiled(pattern)
    if compiled is None:
        return []
    found: set[str] = set()
    seen: set[tuple[str, int, int]] = set()
    for alt, segments in enumerate(compiled):
        todo = [(base, 0)]
        while todo:
            here, at = todo.pop()
            if (here, at, alt) in seen:
                continue
            seen.add((here, at, alt))
            if at == len(segments):
                if search.kind(here) in ("file", "other"):
                    found.add(here)
                continue
            segment = segments[at]
            if segment == "**":
                todo.append((here, at + 1))
                for entry in search.listing(here):
                    try:
                        if entry.is_dir(follow_symlinks=False) and (
                                dots or not entry.name.startswith(".")):
                            todo.append((os.path.join(here, entry.name), at))
                    except OSError:
                        continue
                continue
            if all(isinstance(token, str) for token in segment):
                name = "".join(segment)
                if search.windows and ntpath.splitdrive(name)[0]:
                    continue
                todo.append((os.path.normpath(os.path.join(here, name)), at + 1))
                continue
            if search.kind(here) != "dir":
                continue
            for entry in search.listing(here):
                if _segment_matches(segment, entry.name, fold=search.windows, dots=dots):
                    todo.append((os.path.join(here, entry.name), at + 1))
    return sorted(found)


__all__ = [
    # keep-sorted start
    "ALL_MAX_BYTES",
    "EVERY_PROJECT",
    "FILE_MAX_BYTES",
    "HARNESSES",
    "MAX_ENTRIES",
    "MAX_FILES",
    "OwnFile",
    "OwnFiles",
    "SCOPES",
    "THIS_DIR",
    "find_own_files",
    # keep-sorted end
]
