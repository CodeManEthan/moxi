"""The paths a shell call's text names, read as a guard reads them, without running it.

`shell_paths(text, dialect=, cwd=, home=)` gives a `ShellPaths`, over `read_shell`'s
commands, those of each substitution and those of each script a command hands a shell,
down to `SCRIPT_DEPTH` scripts deep:

- `written`: each path as its word writes it. A word counts when it starts with `/`, `~`,
  `$HOME` or `${HOME}` or holds a `/`, and so does the value of a `--name=value` or
  `NAME=value` word, the text after a substitution when it starts like an absolute path, the
  file a redirect names and each of a word's `fields`. `~` and `$HOME` are `home`, a
  relative path is joined to `cwd`, and the path is cut at its first wildcard (to the
  folder before it) or substitution. On Windows a Git Bash drive path in `sh` (`/c/x`, a
  `/`, one letter and a `/`) is that drive's (`C:\\x`), as Git Bash reads it; a bare `/c`
  is left as it is, since it is far more often `cmd`'s switch than the drive. No text is
  too long for it.
- `resolved`: the same words with what the text itself settles: values assigned in it
  (`X=...`, `export X=...`, a `for` loop's words, PowerShell's `$x = ...`, cmd's `set`) put
  where they are used, relative paths joined to the folder a literal `cd` went to, and
  globs kept whole as a `pattern`. Each names what settled it in `via`. A word that is no
  path by its look is here too, marked `bare`, joined to the folder the command runs in.
- `unresolved`: the words whose start the text doesn't settle, so no path is known.
- `truncated`: whether a limit stopped `resolved` short. The limits are `RESOLVE_CHARS` of
  text, `RESOLVE_STEPS` characters of path work, `MAX_VALUES` values for one variable,
  `VALUE_CHARS` in one word and `CWD_CHARS` in a working directory a `cd` joins. A step is
  charged the length of the path it walks, and a settled path is charged that length again
  for the realpath a guard takes of it. `written` is always whole.

A value or folder set where it may not take effect (after `||`, in a loop or a branch, in
a pipe) is kept beside the ones before it, and a subshell's are dropped at its end.

`ShellPath.near(root)` compares by text alone and opens nothing: the path at or under
`root`, or the folder above it, that this path or its pattern can name, whether or not
such a file is there. `glob_links(paths)` is the one function here that reads the disk:
it walks the patterns within `WALK_DIRS`, `WALK_ENTRIES` and `WALK_S`, for the matches a
symbolic link carries elsewhere. It opens and stats nothing at or under a folder named in
`untouched`, and takes a `**` as one level.

**What isn't read**, beside what `read_shell` doesn't read: a variable the text doesn't
set (the environment's, or one an earlier call set), a substitution's output, `${x%y}` and
its like, arrays, brace expansion, `bash -c`'s positional arguments, `shopt -s dotglob`, a
PowerShell `foreach`, and a link the same text makes. In PowerShell a variable in single
quotes is put in too, since `read_shell` doesn't tell those quotes apart there. In `sh` a
wildcard in double quotes or after a backslash is read as a glob, so `git add "*"` and a
star written `\\*` are refused where the shell expands nothing. In `sh` a wildcard matches
no leading dot, as bash and zsh start out; in PowerShell and cmd it does.

Standard library only, like the rest of `moxi_turns.guards`.
"""

from __future__ import annotations

import fnmatch
import ntpath
import os
import posixpath
import re
import shlex
import time
from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace

from .shell import (
    _DECLARES,
    _STARTERS,
    ShellCommand,
    ShellWord,
    _base,
    _is_assignment,
    _ps_past_assignment,
    command_word_index,
    read_shell,
    shell_scripts,
)

#: How many scripts deep a script handed to a shell inside another is read.
SCRIPT_DEPTH = 3
#: The longest text whose paths are resolved; a longer one's are read as written only.
RESOLVE_CHARS = 64 * 1024
#: How many characters one text's resolving may handle. A step is charged the length of
#: the path it walks, a copied value its length, and a settled path its length again for
#: the realpath a guard takes of it.
RESOLVE_STEPS = 10_000
#: How many values one variable, or working directories one command, may have at once.
MAX_VALUES = 16
#: The longest word, with its variables put in, that is resolved.
VALUE_CHARS = 4096
#: The longest working directory a `cd` may leave. A longer join is not taken.
CWD_CHARS = 4096
#: What `glob_links` may read in one call: folders listed, entries looked at, and seconds.
WALK_DIRS = 64
WALK_ENTRIES = 4096
WALK_S = 0.1
#: Every name in `ShellPath.via`.
PATH_VIAS = ("assignment", "cd", "glob")

#: In a word being resolved: a substitution, and a variable the text doesn't set.
_SUB, _UNSET = "\0", "\x01"
_UNKNOWN = re.compile("[\0\x01]")
_HOME_PREFIXES = ("${HOME}", "$HOME", "~")
#: A Git Bash drive path's start, `/c/`, which Git Bash reads as `C:\\`.
_GIT_BASH_DRIVE = re.compile(r"/([A-Za-z])/")
_ESCAPED = re.compile(r"\[([*?\[])\]")
_VARIABLE = {
    "sh": re.compile(r"\$(?:([A-Za-z_][A-Za-z0-9_]*)"
                     r"|\{([A-Za-z_][A-Za-z0-9_]*)(?::?[-=?][^{}]*)?\}"
                     r"|\{[^{}]*\}|[0-9@*#?$!-])"),
    "powershell": re.compile(r"\$(?:((?:[A-Za-z]+:)?[A-Za-z_][A-Za-z0-9_]*)|\{([^{}]+)\})"),
    "cmd": re.compile(r"%([^%!=:\s]+)%|!([^%!=:\s]+)!|%[^%\s]*:[^%]*%|%%?~?[A-Za-z0-9*]"),
}
_CD = {"sh": frozenset({"cd", "chdir", "pushd"}),
       "powershell": frozenset({"cd", "chdir", "pushd", "push-location", "set-location",
                                "sl"}),
       "cmd": frozenset({"cd", "chdir", "pushd"})}
_CD_BACK = frozenset({"popd", "pop-location"})
_OPENS = frozenset({"if", "while", "until", "for", "select", "case"})
_CLOSES = frozenset({"fi", "done", "esac"})


@dataclass(frozen=True)
class ShellPath:
    """One path a command of the text names: the `command` and `word` that name it, the
    command's `words` as a guard judges them (no word of a script it hands a shell, then
    each redirect's word and each `fields` word) and the `redirect` operator the word
    belongs to, if one. `path` is absolute and normalized; it is the whole path when
    `complete`, and otherwise the folder its known start names. `pattern` is the whole
    path with its wildcards when it holds any (a literal `*`, `?` or `[` in it stands in
    brackets). `via` says what settled it, from `PATH_VIAS`, and is empty for a path as
    written. `bare` is true for a word that doesn't look like a path."""

    path: str
    command: ShellCommand
    word: ShellWord
    words: tuple[str, ...]
    dialect: str
    windows: bool
    redirect: str | None = None
    complete: bool = True
    pattern: str | None = None
    via: tuple[str, ...] = ()
    bare: bool = False

    def near(self, root: str, *, fold: bool = False) -> str | None:
        """Where this path and the absolute folder or file `root` meet, by their text: a
        path at or under `root`, or `root` or a folder above it, that this names; None when
        they don't meet. A pattern gives what it can match along `root`, up to its next
        wildcard. `fold` compares in any case, as Windows paths always are."""
        windows, fold = self.windows, fold or self.windows
        if not _isabs(root, windows=windows):
            return None
        root = _norm(root, windows=windows)
        if self.pattern is None:
            met = (_within(self.path, root, windows=windows, fold=fold)
                   or _within(root, self.path, windows=windows, fold=fold))
            return self.path if met else None
        top, segments = _parts(self.pattern, windows=windows)
        root_top, names = _parts(root, windows=windows)
        if (top.casefold() != root_top.casefold()) if fold else (top != root_top):
            return None
        dots = self.dialect != "sh"
        reached = {0}
        for i, segment in enumerate(segments):
            if len(names) in reached:
                rest = []
                for later in segments[i:]:
                    if _wild(later):
                        break
                    rest.append(_unescaped(later))
                return _joined(root_top, [*names, *rest], windows=windows)
            following = set()
            for at in reached:
                if segment == "**":
                    following.add(at)
                    while at < len(names) and (dots or not names[at].startswith(".")):
                        at += 1
                        following.add(at)
                elif at < len(names) and _matches(segment, names[at], dots=dots, fold=fold):
                    following.add(at + 1)
            if not following:
                return None
            reached = following
        return _joined(root_top, names[:max(reached)], windows=windows)


@dataclass(frozen=True)
class ShellPaths:
    """What `shell_paths` read: the paths as `written`, the `resolved` ones, the words it
    knows no path for, whether a limit stopped it short, and how many characters the
    resolving handled (`charged`). Each list is in text order."""

    written: tuple[ShellPath, ...]
    resolved: tuple[ShellPath, ...]
    unresolved: tuple[ShellWord, ...]
    truncated: bool
    charged: int = 0


def shell_paths(text: object, *, dialect: str = "sh", cwd: str | None = None,
                home: str | None = None, windows: bool | None = None) -> ShellPaths:
    """The paths a shell call's `text`, read in `dialect`, names when it runs in `cwd` with
    the home folder `home` (each an absolute path, or None when it isn't known). A list of
    words is written back into `sh` text first. `windows` reads paths by Windows' rules, or
    not; this system's when None. Text that is no text names nothing."""
    if isinstance(text, (list, tuple)) and all(isinstance(w, str) for w in text):
        text, dialect = shlex.join(text), "sh"
    if not isinstance(text, str):
        return ShellPaths((), (), (), truncated=False)
    reading = _Reading(cwd, home, windows=os.name == "nt" if windows is None else windows)
    state = None
    if len(text) <= RESOLVE_CHARS:
        state = _State((None if cwd is None else _literal(reading.norm(cwd)),))
    else:
        reading.truncated = True
    reading.read(text, dialect, SCRIPT_DEPTH, state)
    return ShellPaths(tuple(reading.written), tuple(reading.resolved),
                      tuple(reading.unresolved), truncated=reading.truncated,
                      charged=reading.charged)


class _State:
    """What the text has settled where a command runs: the folders it may run in (None for
    one that isn't known), whether a `cd` chose them, and each variable's values. Folders
    and values are patterns: a literal wildcard in one stands in brackets."""

    __slots__ = ("cwds", "moved", "seen", "values")

    def __init__(self, cwds, *, moved=False, seen=None, values=None):
        self.cwds = cwds
        self.moved = moved
        self.seen = cwds if seen is None else seen
        self.values = {} if values is None else values

    def copy(self) -> _State:
        return _State(self.cwds, moved=self.moved, seen=self.seen, values=dict(self.values))


class _Reading:
    """One text's reading."""

    def __init__(self, cwd, home, *, windows):
        self.cwd, self.home, self.windows = cwd, home, windows
        self.seps = "/\\" if windows else "/"
        self.written: list[ShellPath] = []
        self.resolved: list[ShellPath] = []
        self.unresolved: list[ShellWord] = []
        self.truncated = False
        self.left = RESOLVE_STEPS
        self.charged = 0

    def norm(self, path: str) -> str:
        return _norm(path, windows=self.windows)

    def spend(self, amount: int) -> bool:
        """Whether `amount` more characters may be handled. Nothing past the bound is
        walked: a path that would pass it is left unresolved and `truncated` is set."""
        if self.left < 0:
            return False
        take = amount if amount > 0 else 1
        if take > self.left:
            self.truncated = True
            self.left = -1
            return False
        self.left -= take
        self.charged += take
        return True

    def walked(self, path: str) -> str | None:
        """`path` normalized, charged its length, or None when that would pass the bound.
        The path is not walked once the bound is passed."""
        if not self.spend(len(path)):
            return None
        return self.norm(path)

    # --- the commands -------------------------------------------------------------------

    def read(self, text, dialect, depth, state):
        """Read `text` and what it runs, `state` (None to resolve nothing) changing as its
        commands run."""
        shell = read_shell(text, dialect=dialect)
        scripts: dict[int, list] = {}
        for script in shell_scripts(shell, dialect=dialect) if depth > 0 else ():
            scripts.setdefault(script.command_index, []).append(script)
        flow = _Flow(self, dialect, state)
        for index, command in enumerate(shell.commands):
            own = scripts.get(index, ())
            taken = {i for script in own for i in script.word_indexes}
            self.name(command, taken, dialect, flow.state)
            subs = [sub for word in command.words for sub in word.subs]
            for redirect in command.redirects:
                subs += redirect.subs
                if redirect.target is not None:
                    subs += redirect.target.subs
            for sub in subs:
                self.read(sub, dialect, depth, self.child(flow.state))
            for script in own:
                inner = self.child(flow.state)
                if inner is not None and dialect == "sh":
                    for name, values in flow.prefix(command):
                        inner.values[name] = values
                self.read(script.text, script.dialect, depth - 1, inner)
            flow.after(command)

    def child(self, state):
        if state is None:
            return None
        amount = 1 + sum(len(value) for values in state.values.values() for value in values)
        amount += sum(len(cwd) for cwd in state.cwds if cwd)
        if not self.spend(amount):
            return None
        return state.copy()

    def name(self, command, taken, dialect, state):
        """Add the paths one command's words name."""
        kept = [(i, word) for i, word in enumerate(command.words) if i not in taken]
        targets = [r for r in command.redirects if r.target is not None]
        # Each as (the word, the text read, its redirect's operator, whether it can be
        # a bare path), in the order a guard judges them.
        at = command_word_index(command, dialect=dialect) if kept else None
        read = [(word, word.text, None, i > (at or 0)) for i, word in kept]
        read += [(r.target, r.target.text, r.operator, not r.operator.startswith("<<"))
                 for r in targets]
        read += [(word, text, None, i > (at or 0)) for i, word in kept for text in word.fields]
        read += [(r.target, text, r.operator, True) for r in targets
                 for text in r.target.fields]
        if not read:
            return
        words = tuple(text for _word, text, _redirect, _bare in read)
        for word, text, redirect, bare in read:
            def found(path, word=word, redirect=redirect, **more):
                return ShellPath(path, command, word, words, dialect, self.windows, redirect,
                                 **more)

            for value in self.values(text):
                if not self.pathlike(value):
                    continue
                path = self.place(value, dialect)
                if path is not None:
                    self.written.append(found(
                        path, complete=not any(ch in value for ch in "\0*?[")))
            if state is not None and self.spend(len(text)):
                self.resolve(found, word, text, dialect, state, bare=bare)

    # --- a path as written --------------------------------------------------------------

    def pathlike(self, word: str) -> bool:
        return (word.startswith(("/", "~", "$HOME", "${HOME}")) or self.divided(word)
                or word in (".", ".."))

    def divided(self, text: str) -> bool:
        return any(sep in text for sep in self.seps)

    def values(self, word: str) -> Iterator[str]:
        """The word, and the value of a `--name=value` or `NAME=value` word; for each, also
        the text after each substitution, up to the next, when that starts like an absolute
        path."""
        found = [word]
        name, eq, value = word.partition("=")
        if eq and value and not self.divided(name):
            found.append(value)
        for each in found:
            yield each
            for piece in each.split(_SUB)[1:]:
                if (piece.startswith(("/", *_HOME_PREFIXES))
                        or _isabs(piece, windows=self.windows)):
                    yield piece

    def drive(self, value: str, dialect: str) -> str:
        """`value` with a Git Bash drive path's start (`/c/`) read as its drive's (`C:\\`),
        on Windows in `sh`; any other value as it is."""
        if self.windows and dialect == "sh":
            found = _GIT_BASH_DRIVE.match(value)
            if found:
                return found[1].upper() + ":\\" + value[found.end():]
        return value

    def place(self, value: str, dialect: str) -> str | None:
        """`value`, read in `dialect`, as an absolute path, cut at its first substitution,
        then at its first wildcard to the folder before it; None when it can't be placed."""
        value = self.drive(value.partition(_SUB)[0], dialect)
        for prefix in _HOME_PREFIXES:
            if value == prefix or (value.startswith(prefix)
                                   and value[len(prefix)] in self.seps):
                if self.home is None:
                    return None
                value = self.home + value[len(prefix):]
                break
        cut = min((i for i in map(value.find, "*?[") if i >= 0), default=-1)
        if cut >= 0:
            value = self.up_to_name(value[:cut])
        if not _isabs(value, windows=self.windows):
            if self.cwd is None:
                return None
            value = self.cwd + ("\\" if self.windows else "/") + value
        return self.norm(value)

    def up_to_name(self, text: str) -> str:
        """`text` up to and with its last separator."""
        return text[:max(text.rfind(sep) for sep in self.seps) + 1]

    # --- a path resolved ----------------------------------------------------------------

    def resolve(self, found, word, text, dialect, state, *, bare):
        """Add what `text`, read for `word`, names once the values and folders `state`
        holds are put in, each as `found` makes it."""
        for expanded, assigned in self.expand(word, text, dialect, state):
            for value in self.values(expanded):
                looks = self.pathlike(value)
                # A bare word is an operand: not the command's name, an option or a value
                # being assigned.
                if not looks and (not bare or value.startswith("-")
                                  or (value is not expanded and not expanded.startswith("-"))):
                    continue
                for pattern, whole, relative in self.locate(value, state, dialect):
                    if pattern is None:
                        if self.unresolved[-1:] != [word]:
                            self.unresolved.append(word)
                        continue
                    path, pattern = self.split(pattern)
                    via = tuple(name for name, used in (
                        ("assignment", assigned), ("cd", relative and state.moved),
                        ("glob", pattern is not None)) if used)
                    if via or not looks:
                        # A guard realpaths a settled path. A bare word counts only after a cd.
                        counts = bool(via) and not (not looks and "cd" not in via)
                        if counts and not self.spend(len(path)):
                            return
                        self.resolved.append(found(
                            path, pattern=pattern, via=via, bare=not looks,
                            complete=whole and pattern is None))

    def expand(self, word, text, dialect, state) -> list[tuple[str, bool]]:
        """`text` with each variable it uses put in, once for each value it may have, as
        `(text, whether an assigned value is in it)`; a variable the text doesn't set is
        `_UNSET`. A leading `~` is the home folder."""
        if len(text) > VALUE_CHARS:
            self.truncated = True
            return []
        if word.quote == "single" and dialect == "sh":
            return [(_literal(text), False)]
        if dialect == "cmd":
            text = text.replace("[", "[[]")
        if text[:1] == "~" and (len(text) == 1 or text[1] in self.seps):
            text = ("%~%" if dialect == "cmd" else "${HOME}") + text[1:]
        out = [("", False)]
        end = 0
        for match in _VARIABLE[dialect].finditer(text):
            name = match.group(1) or match.group(2)
            values, assigned = self.lookup(name, dialect, state)
            before, end = text[end:match.start()], match.end()
            out = [(done + before + value, used or assigned)
                   for done, used in out for value in values]
            if len(out) > MAX_VALUES:
                self.truncated = True
                del out[MAX_VALUES:]
            if len(out[0][0]) > VALUE_CHARS or not self.spend(len(out[0][0])):
                self.truncated = True
                return []
        return [(done + text[end:], used) for done, used in out]

    def lookup(self, name, dialect, state) -> tuple[tuple[str, ...], bool]:
        """The values the variable `name` may have, and whether the text settled them."""
        if name is not None:
            key = _variable(name, dialect)
            if key in state.values:
                return state.values[key], True
            if key in ("HOME", "home", "~") and self.home is not None:
                return (_literal(self.home),), False
            if key in ("PWD", "pwd") and state.moved and dialect != "cmd":
                return tuple(_UNSET if cwd is None else cwd for cwd in state.cwds), True
        return (_UNSET,), False

    def locate(self, value, state, dialect) -> list[tuple[str | None, bool, bool]]:
        """Where `value`, read in `dialect`, may be, as `(its absolute pattern or None,
        whether it is whole, whether it was joined to a working folder)`."""
        value = self.drive(value, dialect)
        cut = _UNKNOWN.search(value)
        if cut:
            value = self.up_to_name(value[:cut.start()])
            if not value:
                return [(None, False, False)]
        if _isabs(value, windows=self.windows):
            return [(self.walked(value), cut is None, False)]
        out = []
        for cwd in state.cwds:
            if cwd is not None and len(cwd) + len(value) + 1 > CWD_CHARS:
                self.truncated = True
                out.append((None, cut is None, True))
                continue
            joined = None
            if cwd is not None:
                joined = (ntpath if self.windows else posixpath).join(cwd, value)
                if not _isabs(joined, windows=self.windows):
                    joined = None
            out.append((None if joined is None else self.walked(joined), cut is None, True))
        return out

    def split(self, pattern) -> tuple[str, str | None]:
        """A pattern as `(path, pattern)`: the path, and no pattern, when it holds no
        wildcard; else the folder before its first wildcard, and itself."""
        top, segments = _parts(pattern, windows=self.windows)
        names = []
        for segment in segments:
            if _wild(segment):
                return _joined(top, names, windows=self.windows), pattern
            names.append(_unescaped(segment))
        return _joined(top, names, windows=self.windows), None


class _Flow:
    """The state of one text's commands as they run in order."""

    def __init__(self, reading, dialect, state):
        self.reading, self.dialect, self.state = reading, dialect, state
        self.before = ""          # what ended the command before
        self.open = 0             # the loops and branches this command is in
        self.cases = 0
        self.outer: list[_State | None] = []    # the state outside each open subshell
        self.chain: _State | None = None        # the state an `&&` chain may leave as it was

    def prefix(self, command) -> list[tuple[str, tuple[str, ...]]]:
        """The assignments written before the command's name, which hold for what it runs."""
        at = command_word_index(command)
        return [got for word in command.words[:at or 0] if (got := self.assigned(word))]

    def assigned(self, word) -> tuple[str, tuple[str, ...]] | None:
        """What an `sh` word `NAME=value` or `NAME+=value` sets."""
        name, eq, value = word.text.partition("=")
        if not eq:
            return None
        more = name.endswith("+")
        name = name.removesuffix("+")
        if not _is_assignment(f"{name}="):
            return None
        values = self.evaluate(word, value)
        if more and name in self.state.values:
            values = tuple(a + b for a in self.state.values[name] for b in values)
        return name, values

    def evaluate(self, word, text) -> tuple[str, ...]:
        found = self.reading.expand(word, text, self.dialect, self.state)
        return tuple(value for value, _used in found) or (_UNSET,)

    def after(self, command):
        """Take in what `command` sets, then what ended it."""
        ended, dialect = command.ended_by, self.dialect
        if self.state is not None and self.reading.left >= 0:
            self.run(command)
        if self.chain is not None and ended != "&&":
            self.merge(self.chain)
            self.chain = None
        if dialect == "sh" and ended == "(":
            self.outer.append(self.reading.child(self.state))
        elif dialect == "sh" and ended == ")" and not self.cases and self.outer:
            self.state = self.outer.pop()
        elif ended in ("{", "("):
            self.open += 1
        elif ended in ("}", ")") and dialect != "sh":
            self.open = max(0, self.open - 1)
        self.before = ended

    def run(self, command):
        words, inside = command.words, self.open

        def sure():
            return self.sure(command, inside=inside)

        at = command_word_index(command, dialect=self.dialect)
        if self.dialect == "sh":
            k = 0
            while k < len(words) and words[k].text in _STARTERS | _CLOSES | _OPENS:
                text = words[k].text
                self.open = max(0, self.open + (text in _OPENS) - (text in _CLOSES))
                self.cases = max(0, self.cases + (text == "case") - (text == "esac"))
                if text in ("for", "select") and len(words) > k + 3 and words[k + 2].text == "in":
                    values = tuple(value for word in words[k + 3:][:MAX_VALUES]
                                   for value in self.evaluate(word, word.text))
                    if len(words) > k + 3 + MAX_VALUES:
                        self.reading.truncated = True
                    self.set({words[k + 1].text: values}, sure=sure())
                k += 1
            if at is None or self.assigned(words[at]) is not None:
                rest = words[k:]                # `NAME+=value` reads as a command's name
            elif words[at].text in _DECLARES:
                rest = words[at + 1:]
            else:
                rest = ()
            for word in rest:
                got = self.assigned(word)
                if got is None:
                    continue
                name, values = got
                if command.ended_by == "(" and word is rest[-1]:
                    values = (_UNSET,)          # an array, whose words come after
                self.set({name: values}, sure=sure())
        elif self.dialect == "powershell":
            texts = [word.text for word in words]
            got = _ps_past_assignment(texts, 0)
            if got is not None:
                name = texts[0].rstrip("+-*/%?=")
                match = _VARIABLE["powershell"].fullmatch(name)
                if match is not None:
                    values = (self.evaluate(words[got], texts[got]) if len(words) == got + 1
                              else (_UNSET,))
                    key = _variable(match.group(1) or match.group(2), self.dialect)
                    self.set({key: values}, sure=sure())
                return
        if at is None:
            return
        name = words[at].text
        if self.dialect != "sh":
            name = name.lower()
        name = _base(name)
        if self.dialect == "cmd" and name == "set" and len(words) > at + 1:
            key, eq, _ = words[at + 1].text.partition("=")
            if eq and key[:1] != "/":
                text = " ".join(word.text for word in words[at + 1:])[len(key) + 1:]
                self.set({_variable(key, "cmd"): self.evaluate(words[at + 1], text)},
                         sure=sure())
        elif name in _CD_BACK:
            self.go(self.state.seen, sure=sure())
        elif name in _CD[self.dialect]:
            self.change_cwd(words[at + 1:], sure=sure())

    def change_cwd(self, words, *, sure):
        """Take in a `cd` to the folder its `words` name."""
        options = "/" if self.dialect == "cmd" else "-"
        k = 0
        while k < len(words) and words[k].text[:1] == options and len(words[k].text) > 1:
            k += 1
            if words[k - 1].text == "--":
                break
        if k == len(words):
            if self.dialect == "cmd":
                return
            home = self.reading.home
            self.go((None if home is None else _literal(home),), sure=sure)
            return
        word, text = words[k], words[k].text
        if text in ("-", "+"):
            self.go(self.state.seen, sure=sure)
            return
        if self.dialect == "cmd":
            text = " ".join(each.text for each in words[k:])
        cwds = []
        for value in self.evaluate(word, text):
            for pattern, whole, _relative in self.reading.locate(value, self.state,
                                                                 self.dialect):
                if pattern is not None and len(pattern) > CWD_CHARS:
                    self.reading.truncated = True
                    pattern, whole = None, False
                cwds.append(pattern if whole else None)
        self.go(tuple(cwds), sure=sure)

    # --- what takes effect --------------------------------------------------------------

    def sure(self, command, *, inside) -> bool:
        """Whether what `command`, in `inside` loops and branches, sets replaces what was
        there for the commands after it.
        One that runs only when the command before it worked counts as sure for the rest
        of its `&&` chain, and beside what was there after it."""
        piped = "|" in (self.before, command.ended_by)
        apart = command.ended_by == "&" and self.dialect != "cmd"
        if inside or piped or apart or self.before == "||":
            return False
        if self.before == "&&" and self.chain is None:
            self.chain = self.reading.child(self.state)
            return self.chain is not None
        return True

    def set(self, values, *, sure):
        for name, new in values.items():
            old = () if sure else self.state.values.get(name, ())
            self.state.values[name] = self.few((*old, *new))

    def go(self, cwds, *, sure):
        state = self.state
        state.cwds = self.few(cwds if sure else (*state.cwds, *cwds))
        state.seen = self.few((*state.seen, *cwds))
        state.moved = True

    def merge(self, other):
        state = self.state
        if state is None:
            return
        state.cwds = self.few((*state.cwds, *other.cwds))
        for name, values in other.values.items():
            now = state.values.get(name, ())
            if now != values:
                state.values[name] = self.few((*now, *values))

    def few(self, values) -> tuple:
        values = tuple(dict.fromkeys(values))
        if len(values) > MAX_VALUES:
            self.reading.truncated = True
        return values[:MAX_VALUES]


def _variable(name: str, dialect: str) -> str:
    """A variable's name as it is kept: in PowerShell and cmd in lower case, a PowerShell
    scope other than `env:` left out."""
    if dialect == "sh":
        return name
    name = name.lower()
    scope, colon, rest = name.partition(":")
    return rest if dialect == "powershell" and colon and scope != "env" else name


# --- globs on the disk ------------------------------------------------------------------

def glob_links(paths: Iterable[ShellPath], *, untouched: Iterable[str] = ()) -> ShellPaths:
    """Where each pattern of `paths` leads through a symbolic link that is there now: in
    `resolved`, one path for each link it goes through, by its real path, with the rest of
    its pattern. What the patterns reach without a link is `near`'s to say. `truncated` when a
    limit stopped the walk. Nothing at or under a folder of `untouched` is listed, opened or
    stated, and a match that leads there is left out."""
    kept = tuple(untouched)
    end = time.monotonic() + WALK_S
    listed, entries = 0, 0
    found: dict[tuple, ShellPath] = {}
    truncated = False

    for path in paths:
        if path.pattern is None or truncated:
            continue
        windows, dots = path.windows, path.dialect != "sh"
        _top, names = _parts(path.path, windows=windows)
        segments = _parts(path.pattern, windows=windows)[1][len(names):]
        real = _followed(path.path, kept, windows=windows)
        # Each as (a folder with no link in it, the pattern's segments below it, whether a
        # link led there).
        todo = deque() if real is None else deque([(real, segments, real != path.path)])
        while todo:
            here, rest, linked = todo.popleft()
            wild = bool(rest) and _wild(rest[0])
            if linked and (wild or not rest):
                top, names = _parts(_literal(here), windows=windows)
                whole = _joined(top, [*names, *rest], windows=windows) if rest else None
                got = replace(path, path=here, pattern=whole, complete=not rest)
                found.setdefault((got.path, got.pattern, got.dialect), got)
            if not rest:
                continue
            if entries >= WALK_ENTRIES or listed >= WALK_DIRS or time.monotonic() > end:
                truncated = True
                break
            segment, *rest = rest
            if not wild:
                entries += 1
                at = _joined(*_parts(here, windows=windows), windows=windows,
                             last=_unescaped(segment))
                real = _followed(at, kept, windows=windows)
                if real is not None:
                    todo.append((real, rest, linked or real != at))
                continue
            listed += 1
            try:
                with os.scandir(here) as listing:
                    for entry in listing:
                        entries += 1
                        if entries > WALK_ENTRIES or time.monotonic() > end:
                            truncated = True
                            break
                        if not _matches("*" if segment == "**" else segment, entry.name,
                                        dots=dots, fold=windows):
                            continue
                        if entry.is_symlink() or entry.is_junction():
                            real = _followed(entry.path, kept, windows=windows)
                            if real is not None:
                                todo.append((real, rest, True))
                        elif (rest and entry.is_dir(follow_symlinks=False)
                              and not any(_within(entry.path, top, windows=windows)
                                          for top in kept)):
                            todo.append((entry.path, rest, linked))
            except OSError:
                continue
    return ShellPaths((), tuple(found.values()), (), truncated=truncated)


def _followed(path: str, untouched: tuple[str, ...], *, windows: bool) -> str | None:
    """`path` with each symbolic link in it followed, reading one link at a time; None when
    it leads at or under a folder of `untouched`, before anything there is read, or
    through too many links."""
    top, names = _parts(path, windows=windows)
    done, todo, links = top, names[::-1], 0
    while True:
        if any(_within(done, kept, windows=windows) for kept in untouched):
            return None
        if not todo:
            return done
        at = _joined(*_parts(done, windows=windows), windows=windows, last=todo.pop())
        if any(_within(at, kept, windows=windows) for kept in untouched):
            return None
        try:
            target = os.readlink(at)
        except (OSError, ValueError):
            done = at
            continue
        links += 1
        if links > 40:
            return None
        if windows and target.startswith("\\\\?\\"):
            target = "\\\\" + target[8:] if target.startswith("\\\\?\\UNC\\") else target[4:]
        target = (ntpath if windows else posixpath).join(done, target)
        done, names = _parts(_norm(target, windows=windows), windows=windows)
        todo += names[::-1]


# --- path text --------------------------------------------------------------------------

def _literal(text: str) -> str:
    """`text` as a pattern that matches only itself."""
    return re.sub(r"[*?\[]", r"[\g<0>]", text)


def _unescaped(segment: str) -> str:
    return _ESCAPED.sub(r"\1", segment)


def _wild(segment: str) -> bool:
    """Whether a pattern's `segment` holds a wildcard that isn't a literal in brackets."""
    segment = _ESCAPED.sub("", segment)
    at = segment.find("[")
    return "*" in segment or "?" in segment or (at >= 0 and segment.find("]", at + 2) > 0)


def _matches(segment: str, name: str, *, dots: bool, fold: bool) -> bool:
    """Whether a pattern's `segment` matches the file name `name`; a leading dot only by a
    dot unless `dots`."""
    if name.startswith(".") and not dots and not segment.startswith("."):
        return False
    if fold:
        segment, name = segment.casefold(), name.casefold()
    return fnmatch.fnmatchcase(name, segment.replace("[^", "[!"))


def _isabs(path: str, *, windows: bool) -> bool:
    if not windows:
        return path.startswith("/")
    drive, rest = ntpath.splitdrive(path)
    return bool(drive) and (rest.startswith(("/", "\\")) or drive[:2] in ("//", "\\\\"))


def _norm(path: str, *, windows: bool) -> str:
    if windows:
        return ntpath.normpath(path)
    return "/" + posixpath.normpath(path).lstrip("/")


def _parts(path: str, *, windows: bool) -> tuple[str, list[str]]:
    """A normalized path's root (`/`, or a drive or share and its separator) and the names
    below it."""
    if not windows:
        return "/", [name for name in path.split("/") if name]
    drive, rest = ntpath.splitdrive(path)
    return drive + "\\", [name for name in rest.replace("/", "\\").split("\\") if name]


def _joined(top: str, names: list[str], *, windows: bool, last: str | None = None) -> str:
    if last is not None:
        names = [*names, last]
    return top + ("\\" if windows else "/").join(names)


def _within(path: str, top: str, *, windows: bool, fold: bool = False) -> bool:
    """Whether the normalized `path` is `top` or lies under it; in any case on Windows or
    with `fold`."""
    if windows:
        path, top = ntpath.normcase(path), ntpath.normcase(top)
    if fold:
        path, top = path.casefold(), top.casefold()
    sep = "\\" if windows else "/"
    return path == top or path.startswith(top.rstrip(sep) + sep)


__all__ = [
    # keep-sorted start
    "CWD_CHARS",
    "MAX_VALUES",
    "PATH_VIAS",
    "RESOLVE_CHARS",
    "RESOLVE_STEPS",
    "SCRIPT_DEPTH",
    "ShellPath",
    "ShellPaths",
    "VALUE_CHARS",
    "WALK_DIRS",
    "WALK_ENTRIES",
    "WALK_S",
    "glob_links",
    "shell_paths",
    # keep-sorted end
]
