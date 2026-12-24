"""The strict reading of a tool call's paths, for a guard that must fail closed.

`readguard.named_under` uses it for a caller that asks with `strict`, and `changed_env`
says whether a call's shell text may set or unset a variable the caller names. The
transcript-read guard asks for neither, so this module changes nothing it refuses.

**Every tool.** Claude Code's `Read`, `Grep`, `Glob` and `Bash`, Copilot's `Read` (its
`path`), `Grep` and `Glob`, Pi's path tools, `bash` and `powershell`, Muse's `read_file`
and `search`, Grok's `read_file` (its `target_file`), `grep` (its `path`) and `list_dir`
(its `target_directory`), each of the two searching the working folder when it names
none, Antigravity's `read_file` (its `Path`), the shell tools of `readguard.SHELLS`, and
each harness's write tools are read by their own fields. Any other tool is read by its
input, whatever its name: a `command` or `cmd` (`COMMAND_KEYS`) is shell text, in
PowerShell's dialect when the tool's name says PowerShell, and in both dialects on Windows
for a tool whose name says neither, Copilot's `Bash` among them; a string under a
key that names a path (`path`, `filePath`, `cwd`, ...) is one, and so are each line of it
and each blank-separated piece of it that starts as a path does, so a list of paths is read
whole; and any other string, at any depth, a mapping's keys included, is one when the whole
of it is an absolute, `~` or `file://` path, a list of such paths, or a blankless one that a
separator divides. Prose that mentions a path is not read as one.

**Every form of a path.** A path is compared as written with its `..` folded, by its real
path, and by the real path of what was written before any `..` is folded, so a `..` after
a link is taken from the link's target (a Windows program may fold it first, which the path
as written covers). A file tool's path is taken letter for
letter; a shell word or a `Glob` pattern is also read up to its first wildcard.

**Every spelling in a shell word** (`spellings`): the bare word; each word a brace list
makes; the value of `NAME=value`; each part of a word that `:`, `,`, `;`, `=`, `|` or `@`
divides and that starts as a path does; the rest of a short option (`-f/<path>`); a
`file:` URL, decoded; and `~name`. On Windows a path with no drive is on the working
directory's, and Git Bash's and WSL's `/c/...`, `/mnt/c/...` and `/cygdrive/c/...` are read
as `C:\\...` too. The text of an `eval` and of `env -S` is read as
commands of its own.

**What can't be read raises ValueError**, which a caller that fails closed refuses: shell
text or scripts nested too deep, a command that isn't text, a relative path (or a pathless
`Grep`, `Glob`, Grok `grep` or `list_dir`) with no working directory, a file tool's call
with no path it can read (an Antigravity `read_file` with no `Path` among them), a `~` with
no home, a `..` after a wildcard, a brace list too long to write out that goes up a folder,
and a write call whose file can't be read. A bare word with no working directory names
nothing, so a command that names no path is still read.

**The bounds.** Past one a reading raises ValueError as well: `LOOKUPS` folders and files
looked up on disk, `TEXT_CHARS` characters of paths taken from the call, `COMMAND_CHARS`
characters of shell text given as the call's commands, heredocs included, `SHELL_CHARS`
characters of shell text read inside them (their substitutions, scripts and `eval`s),
`WORDS` words, redirects and commands read in either, and input nested `NESTED` deep. The
ordinary call nearest to one is a command of about a thousand existing files, at `LOOKUPS`:
each costs one for itself and one for each folder above it, so 1,000 pass seven folders
deep and 650 twelve deep. A path that isn't there costs one or two, as does each comma in a
JSON body's word, so some ten thousand of those pass.

turns' shell reader goes over the words a command opens with again for each word after
them, so a text is refused too when a command in it opens with more than `CHAINED` words
that each leave the next one a command's first (`{`, `!`, `time`, `if` and the like,
`function` with its name, an assignment beside one that holds a `${`; in PowerShell the
targets of an assignment); when it holds over `PS_WORDS` words in PowerShell, or a word over
`SPLIT_CHARS` long with a `${name:-default}`; and when subscripts it opens (`${a[`) take
over `INDEX_CHARS` characters to look through for their end. turns' own reading says which
words those are, so the same words in quotes, a comment or a heredoc don't count, and a long
text's start is read before the whole, so one past a bound is refused early.

Not read: a path inside a quoted program or message (a word with blanks before the path) or
in a heredoc's text, one built while the command runs (a variable, a substitution), one
relative to a folder the command changes to, and what a wildcard finds.
"""

from __future__ import annotations

import bisect
import copy
import fnmatch
import functools
import itertools
import ntpath
import os
import posixpath
import re
from collections.abc import Iterable, Iterator, Mapping
from typing import NamedTuple

from . import readguard

#: The input keys whose text is a shell command, in a tool no reader knows.
COMMAND_KEYS = frozenset({"cmd", "command"})
#: The input keys that name the folder a command runs in.
CWD_KEYS = ("workdir", "cwd", "working_directory")
#: The input keys whose whole value is a path, in a tool no reader knows.
_PATH_KEY = re.compile(r"(?i)(?:path|file|dir|directory|folder|cwd|workdir)s?\Z")
#: Each harness's write tools.
WRITES = {"antigravity": frozenset({"edit_file", "write_file"}),
          "claude": frozenset({"Edit", "MultiEdit", "NotebookEdit", "Write"}),
          "codex": frozenset({"apply_patch"}),
          "copilot": frozenset({"Edit", "Write"}),
          "muse": frozenset({"edit_file", "write_file"}),
          "opencode": frozenset({"edit", "write"}),
          "pi": frozenset({"edit", "write"})}
#: The most words, and characters in all, a word's brace lists are written out as; past
#: either, each start of those words is read up to the next list.
BRACES = 64
BRACE_CHARS = 1 << 18
#: The most one reading does: folders and files looked up on disk, characters of paths
#: taken from the call, characters of its commands, characters of shell text read inside
#: them, words, redirects and commands in all of it, and how deep its input nests.
LOOKUPS = 10_000
TEXT_CHARS = 1 << 23
COMMAND_CHARS = 1 << 20
SHELL_CHARS = 1 << 16
WORDS = 20_000
NESTED = 64
#: The most of one command turns' reader is given: words that each leave the next one a
#: command's first, words of a PowerShell command, characters of a word whose default bash
#: splits, and characters looked through for the end of a subscript.
CHAINED = 64
PS_WORDS = 1000
SPLIT_CHARS = 1 << 16
INDEX_CHARS = 1 << 26
#: The lookups one `~name` counts as, since the system's user list answers it.
_USER_LOOKUPS = 50

_WILD = re.compile(r"[*?\[]|[@!+]\(")
_UP = re.compile(r"(?<![^/(|{,])\.\.(?![^/)|},])")
_UP_WINDOWS = re.compile(r"(?<![^/\\(|{,])\.\.(?![^/\\)|},])")
_NO_RANGE = re.compile(r"[{},/\\\s]")
_BLANK = re.compile(r"\s")
#: What divides a list of paths in one string.
_BLANKS = re.compile(r"[\s\0]+")
#: What divides a word into parts that may each be a path (a URL's `://` doesn't).
_DIVIDER = re.compile(r"[,;=|@]|:(?!//)")
_DRIVE = re.compile(r"[A-Za-z]:[\\/]")
#: A drive as Git Bash, Cygwin and WSL write it, and what follows it.
_SHELL_DRIVE = re.compile(r"/(?:(?:mnt|cygdrive)/)?([A-Za-z])(/.*)?\Z", re.DOTALL)
_SHORT_OPTION = re.compile(r"-[A-Za-z0-9]")
#: Where a path starts inside a short option's word.
_GLUED = re.compile(r"(?:\.\.?)?/|~|\$HOME|\$\{HOME\}|\.\.\Z")
_GLUED_WINDOWS = re.compile(r"[A-Za-z]:[\\/]|(?:\.\.?)?[\\/]|~|\$HOME|\$\{HOME\}|\.\.\Z")
#: What a path that starts a part of a word starts with.
_PART = re.compile(r"/|(?:~(?:[+\-]|[A-Za-z_][\w.\-]*)?|\$HOME|\$\{HOME\}|\.\.?)(?=/|\Z)")
_PART_WINDOWS = re.compile(r"[A-Za-z]:[\\/]|[\\/]|(?:~(?:[+\-]|[A-Za-z_][\w.\-]*)?|\$HOME"
                           r"|\$\{HOME\}|\.\.?)(?=[\\/]|\Z)")
#: Where a URL that names a file here ends its scheme: `file:` with any host, another
#: scheme with none.
_FILE_URL = re.compile(r"(?i)(?:(?<![a-z0-9])|(?<=^-[a-z0-9]))file:(?=[/\\])"
                       r"|(?<=[a-z0-9+.\-]):(?=///)")
#: A text that is such a URL.
_IS_FILE_URL = re.compile(r"(?i)file:[/\\]|[a-z][a-z0-9+.\-]*:///")
_WEB_URL = re.compile(r"(?i)[a-z][a-z0-9+.\-]*://[^/]")
_USER = re.compile(r"~[A-Za-z_][\w.\-]*\Z")
#: The words after which the next one is still a command's first.
_OPENERS = frozenset({"!", "do", "elif", "else", "function", "if", "then", "time", "until",
                      "while", "{"})
#: Where such a word, or an assignment, may start in `sh` text, a joined line inside it
#: included.
_SH_OPENS = re.compile(
    r"(?<![^\s;&|()<>])(?:(?:"
    + "|".join(r"(?:\\\n)*".join(map(re.escape, word)) for word in sorted(_OPENERS))
    + r")(?=[\s;&|()<>\\]|\Z)|[^\W\d](?:\w|\\\n)*=)")
#: Where a word may start in PowerShell text; the quote that ends a here-string starts none.
_PS_OPENS = re.compile(r"(?<![^\s=])(?!['\"]@)[^\s=]")
#: A word that is an assignment's target or its operator in PowerShell.
_PS_TARGET = re.compile(r",*(?:[$\[]|\Z)|(?:\?\?|[-+*/%])?=\Z")
#: A default or an alternate in a `${...}`.
_SPLITS = re.compile(r"\$\{!?(?:\w+|[@*#?$!])(?:\[[^\]]{0,99}\])?:?[-+=]")
#: How much of a long text is read first; each further look doubles it.
_FIRST_CHARS = 1 << 16
#: A subscript opened in a `${...}`, and what ends the look for its end.
_INDEXED = re.compile(r"\$\{!?\w+\[")
_INDEX_ENDS = re.compile(r"[\]\n]")
_ASSIGNS = re.compile(r"([A-Za-z_]\w*)(?:\[[^\]]*\])?\+?=")


class Named(NamedTuple):
    """A path a call names: its forms, and whether the call searches below it."""

    forms: frozenset[str]
    below: bool


class Simple(NamedTuple):
    """One simple command: its words, the words its redirects name, the further words bash
    splits each of those into, its dialect, and the index in `words` of the word naming
    what it runs (None when the reader can't tell)."""

    words: list[str]
    targets: list[str]
    fields: list[str]
    target_fields: list[str]
    dialect: str
    program: int | None


# --- the bounds -------------------------------------------------------------------------

class _Budget:
    """What is left of one reading's bounds. Taking from it raises ValueError once a
    bound is passed."""

    def __init__(self):
        self.lookups, self.text = LOOKUPS, TEXT_CHARS
        self.command, self.shell, self.words = COMMAND_CHARS, SHELL_CHARS, WORDS

    def take_lookups(self, count: int) -> None:
        self.lookups -= count
        if self.lookups < 0:
            raise ValueError(f"it names more paths than can be read ({LOOKUPS} lookups)")

    def take_text(self, chars: int) -> None:
        self.text -= chars
        if self.text < 0:
            raise ValueError(f"its paths are too long to read ({TEXT_CHARS} characters)")

    def take_command(self, chars: int) -> None:
        self.command -= chars
        if self.command < 0:
            raise ValueError(f"its command is too long to read ({COMMAND_CHARS} characters)")

    def take_shell(self, chars: int) -> None:
        self.shell -= chars
        if self.shell < 0:
            raise ValueError("its command runs more text inside it than can be read "
                             f"({SHELL_CHARS} characters)")

    def take_words(self, count: int) -> None:
        self.words -= count
        if self.words < 0:
            raise ValueError(f"its command has more words than can be read ({WORDS})")


def _check_nested(depth: int) -> None:
    if depth > NESTED:
        raise ValueError(f"its input is nested too deep to read (over {NESTED})")


# --- the paths a call names ------------------------------------------------------------

def named(call, *, home: str | None, reach: bool, escapes: frozenset[str]) -> list[Named]:
    """Each path `call` names, with its forms worked out once, `~` taken from `home`; with
    `reach`, a shell command's working folder too. Raises ValueError for a call it can't read."""
    reading = _Reading(call, home)
    reading.read(reach=reach, escapes=escapes)
    return reading.resolved()


class _Reading:
    """The paths of one call, kept as absolute text not yet normalized."""

    def __init__(self, call, home: str | None):
        self.call = call
        self.harness = getattr(call, "harness", None)
        self.tool = getattr(call, "tool", None)
        self.input = getattr(call, "input", None)
        if not isinstance(self.tool, str) or not isinstance(self.input, Mapping):
            raise ValueError("its tool or input can't be read")
        self.env = readguard._env(getattr(call, "env", None))
        cwd = getattr(call, "cwd", None)
        self.cwd = cwd if isinstance(cwd, str) and readguard._isabs(cwd) else None
        self.home = home
        self.found: dict[str, bool] = {}
        #: Whether the words being read are a Unix shell's, where a bare `/c` is a drive.
        self.unix_words = False
        self.budget = _Budget()
        #: Whether each path looked up is there, the real path of each resolved, and the
        #: home each `~name` gives.
        self.there: dict[str, bool] = {}
        self.reals: dict[str, str] = {}
        self.homes: dict[str, str] = {}

    def resolved(self) -> list[Named]:
        return [Named(self.forms(text), below) for text, below in self.found.items()]

    def forms(self, text: str) -> frozenset[str]:
        """An absolute path's forms: as written with its `..` folded, its real path, and
        the real path of what was written before any `..` is folded."""
        written = readguard._normpath(text)
        out = {written, self.real(written)}
        if ".." in re.split(r"[/\\]" if readguard._WINDOWS else "/", text):
            out.add(self.followed(text))
        return frozenset(out)

    def followed(self, path: str) -> str:
        """The real path of `path`, each `..` taken from the real path before it, on
        Windows too, where `os.path.realpath` folds it first."""
        windows = readguard._WINDOWS
        first, *rest = re.split(r"[/\\]+\.\.(?=[/\\]|\Z)" if windows
                                else r"/+\.\.(?=/|\Z)", path)
        at = first
        for piece in rest:
            self.budget.take_text(len(at))
            real = self.real(at if readguard._isabs(at) else at + readguard._SEP)
            above = (ntpath if windows else posixpath).dirname(real)
            at = above.rstrip(readguard._SEPS) + piece
        return self.real(at if readguard._isabs(at) else at + readguard._SEP)

    def real(self, path: str) -> str:
        """The real path of `path`, as `os.path.realpath` gives it: each folder is looked
        up once in a reading, from the top, and nothing below the first that isn't there."""
        top = len(path) - len(ntpath.splitroot(path)[2]) if readguard._WINDOWS else 1
        end, at = 0, top
        while True:
            here = path[:at]
            there = self.there.get(here)
            if there is None:
                self.budget.take_lookups(1)
                self.budget.take_text(at)
                there = self.there[here] = os.path.lexists(here)
            if not there:
                break
            end = at
            if at == len(path):
                break
            at = min((i for i in (path.find(sep, at + 1) for sep in readguard._SEPS)
                      if i >= 0), default=len(path))
        if not end:
            return readguard._normpath(path)
        held = path[:end]
        real = self.reals.get(held)
        if real is None:
            self.budget.take_lookups(held.count("/") + held.count("\\"))
            real = self.reals[held] = os.path.realpath(held)
        return readguard._normpath(real + readguard._SEP + path[end:]) if path[end:] else real

    def read(self, *, reach: bool, escapes: frozenset[str]) -> None:
        self.reach, self.escapes = reach, escapes
        tool, given = self.tool, self.input
        if tool in WRITES.get(self.harness, ()):
            self.write()
        elif self.harness == "pi" and tool in readguard._PI_SAYS:
            self.pi_path(given.get("path"), below=tool != "read")
        elif self.harness == "claude" and tool == "Read":
            self.exact(given.get("file_path"), self.cwd, below=False)
        elif self.harness == "copilot" and tool == "Read":
            self.exact(given.get("path"), self.cwd, below=False)
        elif self.harness in ("claude", "copilot") and tool in ("Glob", "Grep"):
            self.search()
        elif self.harness == "muse" and tool == "read_file":
            self.exact(given.get("path"), self.cwd, below=False)
        elif self.harness == "muse" and tool == "search":
            self.muse_search()
        elif self.harness == "grok" and tool == "read_file":
            self.exact(given.get("target_file"), self.cwd, below=False)
        elif self.harness == "grok" and tool in readguard._GROK_SEARCHES:
            self.grok_search(given.get(readguard._GROK_SEARCHES[tool][0]))
        elif self.harness == "antigravity" and tool == "read_file":
            self.exact(given.get("Path"), self.cwd, below=False)
        elif tool in readguard.SHELLS.get(self.harness, ()):
            self.shell(readguard._shell_command(self.harness, given),
                       _command_dialects(self.harness, tool), _base(self, given))
        else:
            self.any_input(given, key="")

    # -- placing a path ----------------------------------------------------------------

    def put(self, text: str, *, below: bool) -> None:
        self.budget.take_text(len(text))
        self.found[text] = self.found.get(text, False) or below

    def place(self, value: str, base: str | None, *, must: bool = True) -> str | None:
        """`value` as absolute text, its `..` kept. None for a relative one with no
        `base` when it need not be placed."""
        value = value.partition("\0")[0]
        if not value:
            return None
        for prefix in readguard._HOME_PREFIXES:
            if _starts(value, prefix):
                if self.home is None:
                    raise ValueError(f"{value!r} is under a home folder it can't tell")
                return self.home + value[len(prefix):]
        if value[0] == "~":
            cut = min((i for i in (value.find(s) for s in readguard._SEPS) if i >= 0),
                      default=len(value))
            head = value[:cut]
            if head == "~-":
                raise ValueError(f"{value!r} is under a folder it can't tell")
            if head == "~+":
                value = "." + value[cut:]
            elif _USER.match(head):
                if head not in self.homes:
                    self.budget.take_lookups(_USER_LOOKUPS)
                    self.homes[head] = os.path.expanduser(head)
                value = self.homes[head] + value[cut:]
        if readguard._isabs(value):
            return value
        if base is None:
            if must:
                raise ValueError(f"{value!r} is relative and the call has no working "
                                 "directory")
            return None
        if readguard._WINDOWS and value[0] in readguard._SEPS:
            return ntpath.splitdrive(base)[0] + value
        return base + readguard._SEP + value

    def exact(self, value: object, base: str | None, *, below: bool) -> None:
        """A file tool's path, taken letter for letter."""
        if not isinstance(value, str) or not value:
            raise ValueError("it names no path that can be read")
        text = self.place(value, base)
        if text is not None:
            self.put(text, below=below)

    def pattern(self, value: str, base: str | None, *, must: bool = True) -> None:
        """A shell word's or a pattern's path: letter for letter, and up to its first
        wildcard."""
        text = self.place(value, base, must=must)
        if text is None:
            return
        self.put(text, below=True)
        wild = _WILD.search(text)
        if wild is None:
            return
        up = _UP_WINDOWS if readguard._WINDOWS else _UP
        if up.search(text, wild.start()):
            raise ValueError(f"{value!r} goes up after a wildcard")
        head = text[:wild.start()]
        self.put(head[:max(head.rfind(s) for s in readguard._SEPS) + 1], below=True)
        # A name such as `.*` matches `..` in some shells.
        parts = re.split(r"[/\\]" if readguard._WINDOWS else "/", text)
        ups = [".." if i < len(parts) - 1 and _matches_up(part) else part
               for i, part in enumerate(parts)]
        if ups != parts:
            climbed = readguard._SEP.join(ups)
            wild = _WILD.search(climbed)
            if wild is not None:
                climbed = climbed[:wild.start()]
                climbed = climbed[:climbed.rfind(readguard._SEP) + 1]
            self.put(climbed, below=True)

    def word(self, word: str, base: str | None, *, must: bool = True,
             names_path: bool = False) -> None:
        """Every path a shell word spells. With no working directory to join it to, a bare
        word is one only where the caller knows the word names a path."""
        for text in spellings(word):
            self.budget.take_text(len(text))
            pathlike = readguard._pathlike(text) and not _WEB_URL.match(text)
            self.pattern(text, base, must=must and (names_path or pathlike))
            drive = _SHELL_DRIVE.match(text) if readguard._WINDOWS else None
            if drive and (drive[2] or self.unix_words):
                self.pattern(f"{drive[1]}:{drive[2] or '/'}", base)

    # -- each kind of tool -------------------------------------------------------------

    def write(self) -> None:
        touched = [t.path for t in readguard._turns().touched_files(self.call)]
        if not touched and self.input.get("edit_mode") == "delete" \
                and self.tool == "NotebookEdit":
            touched = [self.input.get("notebook_path")]
        if not touched:
            raise ValueError("it writes a file that can't be read from its input")
        for path in touched:
            if self.harness == "pi":
                self.pi_path(path, below=False)
            else:
                self.exact(path, self.cwd, below=False)

    def pi_path(self, given: object, *, below: bool) -> None:
        """A Pi path tool's path, read by the core's reader as Pi reads it."""
        from moxi.paths import pi_path

        if below and not given:
            return self.search_below(self.cwd)
        if not isinstance(given, str) or not given:
            raise ValueError("it names no path that can be read")
        try:
            path = pi_path(given, self.env, tool=True, windows=readguard._WINDOWS)
            for prefix in ("${HOME}", "$HOME"):
                if _starts(path, prefix):
                    path = pi_path("~", self.env, windows=readguard._WINDOWS) \
                        + path[len(prefix):]
                    break
        except LookupError as exc:
            raise ValueError(f"{given!r} is a path Pi's reader can't place "
                             f"({exc})") from None
        self.exact(path, self.cwd, below=below)

    def search_below(self, at: str | None) -> None:
        """The folder a pathless search reads."""
        if at is None:
            raise ValueError("it searches its working directory and the call has none")
        self.put(at, below=True)

    def muse_search(self) -> None:
        """Muse's `search`: each folder its `paths` and its `path` name, or the working
        folder when it names none. Both keys are read, as the transcript-read guard reads
        them, so a search a guard is shown as one of the working folder names no other."""
        named: list = []
        for key in ("paths", "path"):
            value = self.input.get(key)
            if value is None or value in ("", []):
                continue
            if isinstance(value, str):
                value = [value]
            if not isinstance(value, (list, tuple)):
                raise ValueError(f"its {key} can't be read")
            named.extend(value)
        if not named:
            return self.search_below(self.cwd)
        for path in named:
            self.exact(path, self.cwd, below=True)

    def grok_search(self, given: object) -> None:
        """Grok's `grep` and `list_dir`: the path they name, or the working folder when
        they name none."""
        if given is None or given == "":
            return self.search_below(self.cwd)
        self.exact(given, self.cwd, below=True)

    def search(self) -> None:
        path, pattern = self.input.get("path"), self.input.get("pattern")
        base = self.cwd
        if path:
            self.exact(path, self.cwd, below=True)
            base = self.place(path, self.cwd)
        if self.tool == "Grep":
            if not path:
                self.search_below(base)
            return
        if pattern is not None and not isinstance(pattern, str):
            raise ValueError("its pattern can't be read")
        if not pattern:
            return self.search_below(base)
        plain = [pattern]
        if "\\" in pattern and not readguard._WINDOWS:
            plain.append(re.sub(r"\\(.)", r"\1", pattern))
        for each in plain:
            for text in _braced(each):
                self.pattern(text, base)

    def shell(self, text: object, dialects: Iterable[str], base: str | None) -> None:
        if self.reach and base is not None:
            self.put(base, below=True)
        for command in _commands(text, dialects, self.budget):
            self.unix_words = command.dialect == "sh"
            for word in dict.fromkeys(_judged(command, self.home, self.escapes)):
                self.word(word, base)
        self.unix_words = False

    def any_input(self, value: object, *, key: str, depth: int = 0) -> None:
        """Every path in the input of a tool no reader knows."""
        _check_nested(depth)
        if isinstance(value, Mapping):
            for name, item in value.items():
                self.any_input(name, key="", depth=depth + 1)
                if isinstance(name, str) and name.lower() in COMMAND_KEYS \
                        and _is_command(item):
                    self.shell(item, _command_dialects(self.harness, self.tool),
                               _base(self, value))
                else:
                    self.any_input(item, key=name if isinstance(name, str) else "",
                                   depth=depth + 1)
        elif isinstance(value, (list, tuple)):
            for item in value:
                self.any_input(item, key=key, depth=depth + 1)
        elif isinstance(value, str):
            self.any_text(value.strip(), names_path=bool(_PATH_KEY.search(key)))

    def any_text(self, text: str, *, names_path: bool) -> None:
        if not text:
            return
        pieces = _BLANKS.split(text)
        opens = [piece for piece in pieces if _opens_path(piece)]
        if names_path:
            lines = [line.strip() for line in text.splitlines()]
            for each in dict.fromkeys((text, *lines, *opens)):
                if each and not _is_web(each):
                    self.word(each, self.cwd, names_path=True)
            return
        if _is_web(text):
            return
        if _rooted(text) or _IS_FILE_URL.match(text):
            if len(opens) == len(pieces):
                for each in dict.fromkeys(opens):
                    self.word(each, self.cwd, must=False)
            elif not text.startswith("/*"):       # a comment that opens a piece of code
                self.word(text.splitlines()[0], self.cwd, must=False)
            return
        if len(pieces) > 1 or not (text in (".", "..") or readguard._divided(text)):
            return
        try:
            self.word(text, self.cwd, must=False)
        except ValueError:
            return                                # blankless text that is no path


def _matches_up(part: str) -> bool:
    """Whether a pattern's part such as `.*` matches `..`."""
    if part[:1] != "." or _WILD.search(part) is None:
        return False
    plain = re.sub(r"\[[!^]?\]?[^\]]*\]", "", part)
    return set(plain) <= set(".*?[") and fnmatch.fnmatchcase("..", part)


def _starts(value: str, prefix: str) -> bool:
    return value == prefix or (value.startswith(prefix)
                               and value[len(prefix)] in readguard._SEPS)


def _rooted(text: str) -> bool:
    """Whether `text` starts as an absolute or a home path does, on Windows one with no
    drive included."""
    return (readguard._isabs(text) or text[:1] in tuple(readguard._SEPS)
            or any(_starts(text, prefix) for prefix in readguard._HOME_PREFIXES)
            or (text[:1] == "~" and _divided_after_user(text)))


def _opens_path(text: str) -> bool:
    """Whether `text` starts as a path does: a root, a home, `.`, `..` or a `file:` URL."""
    return _rooted(text) or _climbs(text) or _IS_FILE_URL.match(text) is not None


def _is_web(text: str) -> bool:
    return _WEB_URL.match(text) is not None and _IS_FILE_URL.match(text) is None


def _divided_after_user(text: str) -> bool:
    head = re.split(r"[/\\]" if readguard._WINDOWS else "/", text, maxsplit=1)[0]
    return head in ("~+", "~-") or _USER.match(head) is not None


def _is_command(value: object) -> bool:
    return isinstance(value, str) or (
        isinstance(value, (list, tuple)) and all(isinstance(w, str) for w in value))


def _base(reading: _Reading, given: Mapping) -> str | None:
    """The folder a command runs in: the one its input names, else the call's."""
    for key in CWD_KEYS:
        value = given.get(key)
        if isinstance(value, str) and value:
            placed = reading.place(value, reading.cwd)
            if placed is not None:
                reading.put(placed, below=True)
                return placed
    return reading.cwd


def _dialects(tool: str) -> tuple[str, ...]:
    """The dialects a tool's command is read in: the one its name says, and on Windows
    both for a tool whose name says neither."""
    name = tool.lower()
    if "powershell" in name or "pwsh" in name:
        return ("powershell",)
    if readguard._WINDOWS and name != "bash":
        return ("sh", "powershell")
    return ("sh",)


def _command_dialects(harness: object, tool: str) -> tuple[str, ...]:
    """The dialects a command is read in. On Windows both are read for the shell tools
    whose names don't say which shell runs them (`readguard._EITHER_SHELL`: Copilot's
    `Bash`, Grok's `run_terminal_command`, `monitor` and `Shell`, Antigravity's
    `run_command`), as the transcript-read guard reads them."""
    if (harness, tool) in readguard._EITHER_SHELL and readguard._WINDOWS:
        return ("sh", "powershell")
    return _dialects(tool)


# --- the spellings of a path in a word -------------------------------------------------

def spellings(word: str) -> Iterator[str]:
    """Every text in a shell word that may be a path, the word itself first. A path
    inside the word counts only where it starts before the word's first blank, so prose
    and program text are not searched for one."""
    for each in dict.fromkeys((word, *_braced(word))):
        yield from _spelled(each)


def _spelled(word: str) -> Iterator[str]:
    yield word
    yield from _urls(word)
    if _WEB_URL.match(word):
        return
    for value in readguard._values(word):
        if value != word:
            yield value
    yield from _parts(word)
    if _SHORT_OPTION.match(word) and len(word) > 2:
        blank = _BLANK.search(word)
        end = len(word) if blank is None else blank.start()
        glued = (_GLUED_WINDOWS if readguard._WINDOWS else _GLUED).search(word, 2, end)
        tails = [word[2:]]
        if glued:
            tails.append(word[glued.start():])
        for tail in dict.fromkeys(tails):
            # A lone `/` or `~` after an option is a divider (`cut -d/`), but for `-C`.
            if tail not in ("/", "~") or word[-2] == "C":
                yield tail
            yield from _urls(tail)
            yield from _parts(tail)


def _parts(word: str) -> Iterator[str]:
    """Each part of `word` that a divider sets off before its first blank and that starts
    as a path does, up to the next divider and to the word's end."""
    blank = _BLANK.search(word)
    end = len(word) if blank is None else blank.start()
    if word.startswith("/:"):
        yield "/"
    starts = [0]
    cuts = []
    for found in _DIVIDER.finditer(word):
        at = found.start()
        if readguard._WINDOWS and found[0] == ":" and starts[-1] == at - 1 \
                and _DRIVE.match(word, at - 1):
            continue
        cuts.append(at)
        if found.end() <= end:
            starts.append(found.end())
    opens = _PART_WINDOWS if readguard._WINDOWS else _PART
    for i, start in enumerate(starts if cuts else ()):
        stop = cuts[i] if i < len(cuts) else len(word)
        for part_end in dict.fromkeys((stop, len(word))):
            if not opens.match(word, start, part_end):
                continue
            part = word[start:part_end]
            if part not in ("/", "~") and (_rooted(part) or _climbs(part)):
                yield part


def _climbs(text: str) -> bool:
    """Whether `text` starts with a `.` or `..` part."""
    return re.split(r"[/\\]" if readguard._WINDOWS else "/", text, maxsplit=1)[0] in (
        ".", "..")


def _urls(word: str) -> Iterator[str]:
    """The path of each URL in `word` that names a file here."""
    from urllib.parse import unquote

    blank = _BLANK.search(word)
    for found in _FILE_URL.finditer(word, 0):
        if blank is not None and found.start() > blank.start():
            return
        rest = word[found.end():].replace("\\", "/")
        host = ""
        if rest.startswith("//"):
            host, _, path = rest[2:].partition("/")
            if re.fullmatch(r"[A-Za-z][:|]", host):
                host, path = "", host + "/" + path
        else:
            path = rest.lstrip("/")
        for text in dict.fromkeys((path, re.split(r"[?#]", path, maxsplit=1)[0],
                                   re.split(r"[\s\"'<>,;)}\]]", path, maxsplit=1)[0])):
            text = unquote(text)
            if readguard._WINDOWS:
                drive = re.match(r"/*([A-Za-z])[:|](?=/|\Z)", text)
                if drive:
                    yield drive[1] + ":/" + text[drive.end():].lstrip("/")
                    continue
                if host.lower() not in ("", "localhost"):
                    yield f"//{host}/{text}"
                    continue
            yield "/" + text


def _braced(word: str) -> list[str]:
    """The words bash makes of `word`'s brace lists, a range (`{a..z}`) as a wildcard;
    `[word]` when it holds none. Where they are more than `BRACES`, or `BRACE_CHARS` long,
    each start of them up to the next list, as a wildcard. Raises ValueError where that
    can't stand for them."""
    if "{" not in word:
        return [word]
    lists, count = _brace_lists(word)
    if not lists:
        return [word]
    if count <= BRACES and count * len(word) <= BRACE_CHARS:
        return _written_out(word, lists, 0, len(word))
    if (_UP_WINDOWS if readguard._WINDOWS else _UP).search(word):
        raise ValueError("a brace list too long to write out goes up a folder")
    return list(dict.fromkeys(_leads(word, lists)))


def _brace_lists(word: str) -> tuple[dict[int, list[int]], int]:
    """Each brace list of `word` by where it opens: the positions of its commas, then of
    its closing brace (a range has no commas). And how many words they make, counted no
    further than `BRACES` + 1. The word is read once."""
    most = BRACES + 1
    out: dict[int, list[int]] = {}
    # Each open brace: where it is, its commas, the words its closed alternatives make,
    # those of the alternative being read, and those of its text were it no list.
    opened: list[list] = [[-1, [], 0, 1, 1]]
    newest = -1
    for i, ch in enumerate(word):
        if ch == "{":
            newest = i
            opened.append([i, [], 0, 1, 1])
        elif ch == "," and len(opened) > 1:
            top = opened[-1]
            top[1].append(i)
            top[2], top[3] = min(top[2] + top[3], most), 1
        elif ch == "}" and len(opened) > 1:
            at, commas, closed, last, makes = opened.pop()
            if not (at and word[at - 1] == "$"):
                if commas:
                    out[at], makes = [*commas, i], min(closed + last, most)
                elif at == newest and ".." in word[at + 2:i - 1] \
                        and not _NO_RANGE.search(word, at + 1, i):
                    out[at] = [i]
            for field in (3, 4):
                opened[-1][field] = min(opened[-1][field] * makes, most)
    count = 1
    for frame in opened:
        count = min(count * frame[4], most)
    return out, count


def _written_out(word: str, lists: dict[int, list[int]], start: int, stop: int) -> list[str]:
    """Each word the brace lists of `word[start:stop]` make. One inside another makes one
    more word at the least, so it nests no deeper than the words are many."""
    pieces: list[list[str]] = []
    at = start
    while at < stop:
        cuts = lists.get(at)
        if cuts is None:
            end = next((i for i in range(at, stop) if i in lists), stop)
            pieces.append([word[at:end]])
            at = end
            continue
        if len(cuts) == 1:
            pieces.append(["*"])
        else:
            pieces.append([each for a, b in zip([at, *cuts], cuts, strict=False)
                           for each in _written_out(word, lists, a + 1, b)])
        at = cuts[-1] + 1
    return ["".join(each) for each in itertools.product(*pieces)]


def _leads(word: str, lists: dict[int, list[int]]) -> Iterator[str]:
    """How each word `word`'s brace lists make starts, up to the next list: each position
    such a word can start at is read once."""
    ends = {cut: cuts[-1] + 1 for cuts in lists.values() for cut in cuts}
    stops = sorted({*lists, *ends, len(word)})
    todo, seen = [0], set()
    while todo:
        at = todo.pop()
        if at in seen or at >= len(word):
            continue
        seen.add(at)
        if at in ends:
            todo.append(ends[at])           # an empty alternative: what follows its list
        elif at in lists:
            cuts = lists[at]
            if len(cuts) == 1:
                yield "*"
            else:
                todo += [at + 1, *(cut + 1 for cut in cuts[:-1])]
        else:
            stop = stops[bisect.bisect_right(stops, at)]
            yield word[at:stop] + ("*" if stop < len(word) else "")


# --- the shell --------------------------------------------------------------------------

def simple_commands(text: object, dialect: str) -> list[Simple]:
    """The simple commands of shell `text`, each with its redirects' words apart, and those
    of an `eval`'s or an `env -S`'s text. Raises ValueError for text that can't be read:
    not text, nested too deep, or past a bound."""
    return list(_commands(text, (dialect,), _Budget()))


def _commands(text: object, dialects: Iterable[str], budget: _Budget) -> Iterator[Simple]:
    """The simple commands of a tool's command, read in each of `dialects`; one given as a
    list of words is a Unix shell's."""
    if isinstance(text, (list, tuple)) and all(isinstance(w, str) for w in text):
        import shlex

        text, dialects = shlex.join(text), ("sh",)
    elif not isinstance(text, str):
        raise ValueError("its command is not text")
    budget.take_command(len(text))
    for dialect in dialects:
        out: list[Simple] = []
        todo = _read_into(out, _Text(text, dialect, readguard.DEPTH, checked=False), budget)
        while todo:
            inner = todo.pop()
            if inner.depth < 0:
                raise ValueError("its command runs text nested too deep to read")
            budget.take_shell(len(inner.text))
            todo += _read_into(out, inner, budget)
        yield from out


class _Text(NamedTuple):
    """Shell text to read: its dialect, how many scripts deep one inside it may still be,
    and whether the text it stands in was checked for chains with it."""

    text: str
    dialect: str
    depth: int
    checked: bool


def _read_into(out: list[Simple], given: _Text, budget: _Budget) -> list[_Text]:
    """Add the simple commands of `given` to `out`, and give each text they run in turn."""
    turns = readguard._turns()
    text, dialect, depth, checked = given
    if not checked:
        _check_readable(turns, text, dialect, budget)
    shell = _read_text(turns, text, dialect, budget)
    scripts: dict[int, list] = {}
    for script in turns.shell_scripts(shell, dialect=dialect):
        scripts.setdefault(script.command_index, []).append(script)
    if scripts and depth <= 0:
        raise ValueError("its command hands a shell scripts nested too deep to read")
    inner: list[_Text] = []
    for index, command in enumerate(shell.commands):
        own = scripts.get(index, ())
        taken = {i for script in own for i in script.word_indexes}
        kept = [w for i, w in enumerate(command.words) if i not in taken]
        targets = [r.target for r in command.redirects if r.target is not None]
        simple = Simple([w.text for w in kept], [t.text for t in targets],
                        [f for w in kept for f in w.fields],
                        [f for t in targets for f in t.fields], dialect,
                        turns.command_word_index(command, dialect=dialect))
        if simple.words or simple.targets:
            out.append(simple)
        inner += [_Text(sub, dialect, depth, checked=True) for sub in _subs(command)]
        inner += [_Text(script.text, script.dialect, depth - 1, checked=False) for script in own]
        inner += [_Text(code, "sh", depth - 1, checked=False) for code in _code(simple)]
    return inner


def _subs(command) -> Iterator[str]:
    """The text of each substitution in a command turns' reader read."""
    for word in command.words:
        yield from word.subs
    for redirect in command.redirects:
        yield from redirect.subs
        if redirect.target is not None:
            yield from redirect.target.subs


def _read_text(turns, text: str, dialect: str, budget: _Budget):
    """turns' reading of `text`, its words and commands charged and its chains checked."""
    shell = turns.read_shell(text, dialect=dialect)
    if not shell.commands and any(mark.kind == "unclosed" for mark in shell.marks):
        raise ValueError("its command is nested too deep to read")
    budget.take_words(sum(1 + len(command.words) + len(command.redirects)
                          for command in shell.commands))
    _check_chains(shell, dialect)
    return shell


def _check_readable(turns, text: str, dialect: str, budget: _Budget) -> None:
    """Raise ValueError when turns' reader would be slow on `text` or on a substitution in
    it. Its start is read first, then twice as much until the whole is next, against a copy
    of `budget`. A start with words enough for too long a chain is read with `_CUT` before
    each word that would make one: it ends a command, so turns' reader meets no long chain,
    and `_check_chains` counts across it. In quotes, a comment or a heredoc it is text like
    the words around it."""
    if dialect == "sh":
        looked = sum(len(part) * len(_INDEXED.findall(part))
                     for part in _INDEX_ENDS.split(text) if "${" in part)
        if looked > INDEX_CHARS:
            raise ValueError("its command opens more subscripts than can be read")
    end = _FIRST_CHARS
    while True:
        start = text[:end]
        first = _unchained(start, dialect)
        trial = copy.copy(budget)
        todo = [first] if end < len(text) or first != start else []
        while todo:
            for command in _read_text(turns, todo.pop(), dialect, trial).commands:
                for sub in _subs(command):
                    trial.take_shell(len(sub))
                    todo.append(sub)
        if end >= len(text):
            return
        end *= 2


#: What ends a command before a word that would make a chain too long: no shell's text has
#: an empty command between a `&` and a `;`, so `_check_chains` knows it.
_CUT = " &;"


def _unchained(text: str, dialect: str) -> str:
    """`text` with `_CUT` before each word that would make too long a chain."""
    opens = {"powershell": _PS_OPENS, "sh": _SH_OPENS}.get(dialect)
    if opens is None:
        return text
    cuts = [found.start() for found in
            itertools.islice(opens.finditer(text), CHAINED + 1, None, CHAINED + 1)]
    return _CUT.join(text[a:b] for a, b in itertools.pairwise((0, *cuts, len(text))))


def _check_chains(shell, dialect: str) -> None:
    """Raise ValueError when a command of `shell`, read on past each `_CUT`, is one turns'
    reader is slow on."""
    opening = length = 0
    chained, ended_by = True, ""
    for command in shell.commands:
        cut = (ended_by, command.ended_by) == ("&", ";") and not (command.words
                                                                  or command.redirects)
        if not cut and ended_by != _CUT:
            opening, length, chained = 0, 0, True
        ended_by = _CUT if cut else command.ended_by
        if cut:
            continue
        if any(len(word.text) > SPLIT_CHARS and _splits_long(word) for word in command.words):
            raise ValueError("a word in it with a ${name:-default} is too long to read "
                             f"(over {SPLIT_CHARS} characters)")
        words = [word.text for word in command.words]
        count, whole = (_ps_opening if dialect == "powershell" else _opening)(words)
        opening += count * chained
        length += len(words)
        chained = chained and whole
        if opening > CHAINED:
            raise ValueError(f"a command in it opens with more than {CHAINED} words such as "
                             "{, ! and time, or assignments")
        if dialect == "powershell" and length > PS_WORDS:
            raise ValueError(f"a PowerShell command in it has more than {PS_WORDS} words")


def _splits_long(word) -> bool:
    """Whether a long word holds a default that bash splits, or one still open where the
    text read ends."""
    found = list(_SPLITS.finditer(word.text))
    return bool(found) and bool(word.fields or _ASSIGNS.match(word.text)
                                or "}" not in word.text[found[-1].end():])


def _opening(words: list[str]) -> tuple[int, bool]:
    """How many words of an `sh` command leave the next one its first (reserved words, and
    its assignments when one holds a `${`), and whether it holds no other."""
    count = k = 0
    while k < len(words) and words[k] in _OPENERS:
        count += 1
        k += 2 if words[k] == "function" or words[k:k + 2] == ["time", "-p"] else 1
    assigned = list(itertools.takewhile(_ASSIGNS.match, words[k:]))
    split = any("${" in word for word in assigned)
    return count + len(assigned) * split, k + len(assigned) >= len(words)


def _ps_opening(words: list[str]) -> tuple[int, bool]:
    """How many words an assignment's targets open a PowerShell command with, and whether
    it holds no other."""
    count = sum(1 for _ in itertools.takewhile(_PS_TARGET.match, words))
    return count, count == len(words)


def _code(command: Simple) -> Iterator[str]:
    """The text `command` runs as commands that turns' reader keeps as words: an `eval`'s,
    an `env -S`'s, and that of a `((` word, which bash reads as subshells where it isn't
    arithmetic."""
    if command.dialect != "sh":
        return
    words, k = command.words, command.program
    if k is not None and k < len(words) and _program(words[k]) == "eval":
        yield " ".join(words[k + 1:])
    at = next(_env_at(command), None)
    for j, word in enumerate(words if at is not None else ()):
        split = re.match(r"-[A-Za-z0]*S|--s[a-z\-]*(?:=|\Z)", word) if j > at else None
        if split is not None:
            rest = word[split.end():]
            yield " ".join(["env", *([rest] if rest else []), *words[j + 1:]])
            break
    for word in words:
        at = word.find("((")
        if at >= 0 and _BLANK.search(word, at):
            # A `/` standing alone there divides.
            yield re.sub(r"(?<=\s)/(?=\s)", " ", word[at:].strip("()"))


def _judged(command: Simple, home: str | None, escapes: frozenset[str]) -> list[str]:
    """The words of `command` read for paths: all of them, or, for one that runs a verb
    of `escapes`, its leading assignments and its redirects' words only."""
    words = command.words
    if escapes and readguard.escaped(words, home, escapes):
        lead = words[:len(words) - len(readguard._past_assignments(words))]
        return [*lead, *command.targets, *command.target_fields]
    return [*words, *command.fields, *command.targets, *command.target_fields]


# --- the variables a call changes ------------------------------------------------------

#: The commands that set or unset a variable they name bare, whose names must be readable.
_PLAIN_NAMERS = frozenset({"declare", "export", "readonly", "typeset", "unset"})
_PS_READS = frozenset({"cat", "dir", "gc", "gci", "get-childitem", "get-content",
                       "get-item", "gi", "ls", "test-path", "type"})
_OPAQUE = re.compile(r"[\0$`*?\[]")
#: A name known only in part, a `*` standing for the rest.
_PARTLY = re.compile(r"(?<!\w)\w*\*[\w*]*")


def changed_env(call, names: Iterable[str]) -> str | None:
    """The first variable of `names` that a command in `call` may set or unset, or that a
    tool's input maps to a value; None when there is none. A shell word that holds one's
    whole name, as written or as its brace lists make it, may, whatever the command
    (`unset NAME`, `((NAME = 1))`, `declare -n r=NAME`, `grep NAME`), unless it only reads
    it: `$NAME`, `${NAME}` and the like but for `${NAME=x}` and `${NAME:=x}`, and
    PowerShell's `$env:NAME` where nothing is assigned to it. The whole environment cleared
    (`env -i`, `exec -c`) changes the first. Raises ValueError when the command can't be
    read, or names what it changes only as it runs (`unset $x`).

    Not seen: a script written and then run, a name put together as the command runs
    (`eval "$a$b=x"`) or spelled with an escape (`$'\\x41'`), a change another program makes
    (python's `os.environ`), one a heredoc's text makes as bash expands it, and a redirect
    that keeps its descriptor's number in the variable (`exec {NAME}>file`)."""
    wanted = tuple(names)
    tool, given = getattr(call, "tool", None), getattr(call, "input", None)
    if not wanted or not isinstance(tool, str) or not isinstance(given, Mapping):
        return None
    if tool in WRITES.get(getattr(call, "harness", None), ()):
        return None
    return _changed_in(given, tool, wanted, _Budget(),
                       harness=getattr(call, "harness", None))


def _changed_in(value: object, tool: str, names: tuple[str, ...], budget: _Budget,
                depth: int = 0, *, harness: object = None) -> str | None:
    _check_nested(depth)
    if isinstance(value, (list, tuple)):
        items = [(None, item) for item in value]
    elif isinstance(value, Mapping):
        items = list(value.items())
    else:
        return None
    for key, item in items:
        if isinstance(key, str):
            hit = _same(key, names, fold=readguard._WINDOWS)
            if hit is not None:
                return hit
            if key.lower() in COMMAND_KEYS and _is_command(item):
                text = item if isinstance(item, str) else " ".join(item)
                hit = _set_by_dotnet(text, names)
                if hit is not None:
                    return hit
                for command in _commands(item, _command_dialects(harness, tool), budget):
                    hit = _changes(command, names, budget)
                    if hit is not None:
                        return hit
                continue
        hit = _changed_in(item, tool, names, budget, depth + 1, harness=harness)
        if hit is not None:
            return hit
    return None


def _set_by_dotnet(text: str, names: tuple[str, ...]) -> str | None:
    """The variable of `names` that .NET's `SetEnvironmentVariable` names on a line."""
    for line in re.split(r"[;\n]", text):
        called = re.search(r"(?i)setenvironmentvariable", line)
        for name in names if called else ():
            if re.compile(rf"(?i)\b{re.escape(name)}\b").search(line, called.end()):
                return name
    return None


def _same(name: str, names: tuple[str, ...], *, fold: bool) -> str | None:
    if name in names:
        return name
    if fold:
        return next((each for each in names if each.upper() == name.upper()), None)
    return None


def _program(word: str) -> str:
    return re.split(r"[/\\]", word)[-1].lower().removesuffix(".exe")


@functools.lru_cache(maxsize=8)
def _held(names: tuple[str, ...], *, fold: bool) -> re.Pattern[str]:
    """What finds one of `names` in a word that does more than read it, `env`'s `-uNAME`
    included."""
    either = "|".join(re.escape(name) for name in names)
    return re.compile(
        rf"\$\{{(?P<assigned>{either})(?:\[|:?=)"
        rf"|(?<![A-Za-z0-9_$])(?<!\$\{{)(?<!\$\{{[#!])(?<!(?i:\$env:))(?<!(?i:\$\{{env:))"
        rf"(?P<named>{either})(?![A-Za-z0-9_])"
        rf"|\A-[A-Za-z0]*u(?P<unset>{either})\Z", re.IGNORECASE if fold else 0)


def _changes(command: Simple, names: tuple[str, ...], budget: _Budget) -> str | None:
    """The variable of `names` a simple command may set or unset, or None."""
    words = [*command.words, *command.fields, *command.targets, *command.target_fields]
    fold = readguard._WINDOWS or command.dialect != "sh"
    held = _held(names, fold=fold)
    for word in words:
        for text in (word, *(_made(word, names, budget) if "{" in word else ())):
            found = held.search(text)
            if found:
                return _same(found[found.lastgroup], names, fold=fold)
    if command.dialect == "powershell":
        return _ps_changes(words, names)
    k = command.program
    if k is not None and k < len(command.words) \
            and _program(command.words[k]) in _PLAIN_NAMERS:
        for word in command.words[k + 1:]:
            if _OPAQUE.search(word.partition("=")[0]):
                raise ValueError(f"it names the variable it changes as it runs "
                                 f"({_shown(word)})")
    return _clears(command, names)


def _made(word: str, names: tuple[str, ...], budget: _Budget) -> Iterator[str]:
    """The words `word`'s brace lists make. Raises ValueError where one is known only in
    part (a range, or lists too long to write out) and four characters of it or more fit a
    name of `names`."""
    for text in _braced(word):
        budget.take_text(len(text))
        yield text
        for part in _PARTLY.findall(text) if text != word else ():
            if len(part) - part.count("*") >= 4 and len(part) <= 2 * max(map(len, names)) \
                    and any(fnmatch.fnmatchcase(name, part) for name in names):
                raise ValueError(f"it may name a variable it changes as it runs "
                                 f"({_shown(part)})")


def _env_at(command: Simple) -> Iterator[int]:
    """Where `command` runs `env`: before the word naming what it runs, or anywhere when
    that can't be told."""
    stop = len(command.words) if command.program is None else command.program
    for i, word in enumerate(command.words[:stop]):
        if _program(word) == "env":
            yield i


def _clears(command: Simple, names: tuple[str, ...]) -> str | None:
    """The first of `names` when `command` clears the environment, else None. Raises
    ValueError for an `env` whose own words are known only as it runs."""
    words = command.words
    for i in _env_at(command):
        valued = False
        for word in words[i + 1:]:
            if valued:
                if _OPAQUE.search(word):
                    raise ValueError(f"it names the variable it changes as it runs "
                                     f"({_shown(word)})")
                valued = False
                continue
            if word == "-" or re.match(r"-[A-Za-z0]*i|--i[a-z\-]*\Z", word):
                return names[0]
            if word.startswith("-"):
                valued = word in ("-u", "--unset")
                continue
            if _ASSIGNS.match(word):
                continue
            if _OPAQUE.search(word):
                raise ValueError(f"env's own words are known only as it runs "
                                 f"({_shown(word)})")
            break
    stop = len(words) if command.program is None else command.program
    for i, word in enumerate(words[:stop]):
        if word == "exec" and i + 1 < stop and re.match(r"-[a-z]*c", words[i + 1]):
            return names[0]
    return None


def _ps_changes(words: list[str], names: tuple[str, ...]) -> str | None:
    """The variable of `names` a PowerShell command sets or removes, or None."""
    text = " ".join(words)
    writes = bool(words) and _program(words[0]) not in _PS_READS
    for name in names:
        own = rf"\$\{{?env:{re.escape(name)}\b\}}?"
        if re.search(rf"(?i){own}(?:\s*,\s*[$\[][^\s=,]*){{0,8}}\s*(?:\+\+|--|(?:[-+*/%]|\?\?)?=)"
                     rf"|(?:\+\+|--){own}", text):
            return name
    wild = re.finditer(r"(?i)(?<!\$)(?<!\$\{)\benv:[\\/]*([^\s\\/]*)", text) if writes else ()
    return names[0] if any(re.search(r"[*?\[]", found[1]) for found in wild) else None


def _shown(word: str) -> str:
    return repr(word.replace("\0", "$(...)"))


__all__ = [
    "BRACES",
    "BRACE_CHARS",
    "CHAINED",
    "COMMAND_CHARS",
    "COMMAND_KEYS",
    "CWD_KEYS",
    "INDEX_CHARS",
    "LOOKUPS",
    "NESTED",
    "Named",
    "PS_WORDS",
    "SHELL_CHARS",
    "SPLIT_CHARS",
    "Simple",
    "TEXT_CHARS",
    "WORDS",
    "WRITES",
    "changed_env",
    "named",
    "simple_commands",
    "spellings",
]
