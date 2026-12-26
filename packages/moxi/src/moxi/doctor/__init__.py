"""The doctor's light half: the row a check returns, and records a program leaves for it.

`Row` is what every check gives the doctor: a module's `DOCTOR` target and a
`moxi.doctor` entry return an iterable of rows, a daemon's `HEALTH` target returns one.
A row is in one of four states. Information that needs no action is an `ok` row whose
detail says it.

A row's `detail` keeps what the check saw, and its `fix` is the remedy as one text, which
every reader of a row can take. Beside them a row may carry, by keyword, `problem`, one
plain sentence saying what is wrong (kept on a `warn` or `fail` row only), and its fix in
parts: `fix_words`, what to do in words, and `fix_command`, the one command to run, given
as a list of words and held as a line quoted for this system's shell by
`moxi.terminal.pasted_line`. A row given its fix in parts writes `fix` from them, so
`fix` reads the same for every reader. `Row`'s docstring says what each part holds.

An `off` row given because a module or an extra is not installed carries `needs`, naming
that part: the module (`needs="projects"`), or `<module>[<extra>]` for an extra that is
not a module of its own (`needs="ui[gateway]"`). No other row carries it, so a reader
can tell an offer to install something from a problem without reading the row's words.

`record(module, text, key=...)` leaves a finding for the next `moxi doctor` run, from
code that can't print to a person when it finds it (a git hook, a timer). Each record
shows as a `fail` row until `clear(module, key)` or `moxi doctor --clear` removes it. A
newer record with the same key replaces the older. A record takes `problem`, `fix_words`
and `fix_command` beside `fix`, as a row does, and its file entry always holds the whole
`fix` as text.

`health(module, daemon)` runs one daemon's `HEALTH` check through the doctor's runner, in
a worker thread with five seconds, and returns the row `moxi doctor` would show for it.
`floor_ms()` is the median start time of `python -I -c pass`, the floor a `BUDGETS`
`hook_ms` is a multiple of, measured once per process.

This package is standard library only and imports in a few milliseconds, so a git hook
can call `record`; `moxi.terminal` is imported only for a row or record given a
`fix_command`. The doctor's runner and checks live in `moxi.doctor._run`, which the
`moxi doctor` command imports, and which `health` and `floor_ms` import inside the call.
"""

from __future__ import annotations

from collections import namedtuple
from collections.abc import Sequence

#: A row's states. `off` is a check that does not apply here, or a thing switched off.
STATES = ("ok", "warn", "fail", "off")
#: The file, in a module's state directory, that holds its records.
RECORDS_FILE = "doctor.json"
#: An extra's name as `moxi modules` prints it, normalized (PEP 685).
_EXTRA = r"[a-z0-9]+(-[a-z0-9]+)*"
#: The refusal of a fix given both whole and in part.
_FIX_AND_COMMAND = ("a doctor row's fix is given whole, as fix, or in parts, as fix_words "
                    "and fix_command: fix_command does not go with fix")
#: The refusal of a held `fix_command` that is not a line.
_HELD_LINE = ("a row's held fix_command is the line it runs, a string; give a list of "
              "words as fix_command to Row(...) or record()")
#: The line breaks that become spaces in a row's `problem` and `fix_words`.
_BREAKS = dict.fromkeys(map(ord, "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"), " ")


class Row(namedtuple("Row", ("module", "name", "state", "detail", "fix", "needs", "problem",
                             "fix_words", "fix_command"),
                    defaults=(None, None, None, None, None))):
    """One line of the doctor's report: `state` is one of `STATES`; `fix` is the remedy as
    one text, what every reader takes when it reads only one.

    `needs`, given by keyword, names the part the row is about when that part is not
    installed here: a module name, or `<module>[<extra>]` (`is_needs_value`). Only an
    `off` row carries it, and every `off` row given because a module or an extra is
    absent does. A `warn` or `fail` row is a problem to fix, never an offer, so it carries
    none.

    `problem`, `fix_words` and `fix_command`, each by keyword and None when not given, say
    the same apart:

    - `problem` says what is wrong, and what it means for the person when that isn't
      plain, so that someone who never read the code can follow. It starts with a
      capital, has no full stop, and is at most 100 characters of fixed text. No command,
      semicolon or backtick: a path, an id or an error's own text stays in `detail`,
      which keeps what the check saw. Only a `warn` or `fail` row keeps it; an `ok` or
      `off` row drops it, so a row whose state is chosen at run time can always pass one.
    - `fix_words` say what to do and make sense without the command beside them. They
      start with a capital and have no full stop at the end, and may hold what can't be a
      command: a line to fill in, several commands, a path. If the fix removes a guard,
      they say so.
    - `fix_command` is given as a list of words (`["moxi", "doctor", "--clear", "demo",
      "k"]`) and held as the line `moxi.terminal.pasted_line` makes of them, quoted for
      this system's shell so no operator, variable or `~` in a word acts. It runs as it
      stands: something the person must fill in (`<name>`, `...`, a word in capitals), a
      `$` or a leading `~` goes in the words. Of several commands it is the first, and
      only when that one run alone leaves nothing worse; else all of them go in the
      words. A string is a `TypeError`, an empty list a `ValueError`.

    A line break in `problem` or `fix_words` becomes a space. A fix is given in parts
    (`fix_words`, `fix_command` or both), and the row writes `fix` as `<words>. Run:
    <command>` or as the one part it has; or ready-made, as `fix`, a text the row didn't
    write. `fix` with `fix_command` is a `ValueError`. `fix` with `fix_words` is a
    ready-made text with words above it, as "Read the shell's log" above a log's path:
    `fix` stays the text given, and the words are only in `fix_words`, so a reader tells
    it from a fix in parts by `fix` differing from `fix_words`. Nothing refuses a `$`, a
    `~` or a placeholder at run time, since a real path may hold them.

    `_make`, `_replace`, `copy` and an unpickled row take a held `fix_command` line and
    the whole `fix` as they are, quoted once, and keep the refusals of `state` and
    `needs`. `_replace(fix=...)` drops both parts unless `fix_words` is named with it; a
    part given to `_replace` writes `fix` again from the parts, but `fix_words` alone
    leaves a ready-made `fix` as it is. `_replace` takes `fix_command` as a held line,
    not a list.
    """

    __slots__ = ()

    def __new__(cls, module: str, name: str, state: str, detail: str,
                fix: str | None = None, *, needs: str | None = None,
                problem: str | None = None, fix_words: str | None = None,
                fix_command: Sequence[str] | None = None):
        fix, fix_words, _, line = _fix_parts(fix, fix_words, fix_command)
        return cls._held(module, name, state, detail, fix, needs, problem, fix_words, line)

    @classmethod
    def _held(cls, module, name, state, detail, fix, needs, problem, fix_words, fix_command):
        """The one way in that quotes nothing: `fix_command` is a held line and `fix` the
        whole text, as a row already holds them."""
        if state not in STATES:
            raise ValueError(f"a doctor row's state is one of {', '.join(STATES)}, "
                             f"not {state!r}")
        if needs is not None:
            if state != "off":
                raise ValueError(f"only an off row carries needs, not a {state} row "
                                 f"(needs={needs!r})")
            if not is_needs_value(needs):
                raise ValueError("a doctor row's needs is a module name or "
                                 f"<module>[<extra>], not {needs!r}")
        if fix_command is not None and not isinstance(fix_command, str):
            raise TypeError(_HELD_LINE)
        problem = _one_line(problem) if state in ("warn", "fail") else None
        return tuple.__new__(cls, (module, name, state, detail, fix, needs, problem,
                                   _one_line(fix_words), fix_command))

    # The namedtuple's own `_make` and `_replace` build the tuple directly; these go through
    # `_held` so a rebuilt row keeps the same refusals and quotes nothing again.
    @classmethod
    def _make(cls, iterable):
        values = tuple(iterable)
        if len(values) != len(cls._fields):
            raise TypeError(f"Expected {len(cls._fields)} arguments, got {len(values)}")
        return cls._held(*values)

    def _replace(self, /, **changes):
        unknown = [name for name in changes if name not in self._fields]
        if unknown:
            raise TypeError(f"Got unexpected field names: {unknown!r}")
        command = changes.get("fix_command")
        if command is not None and not isinstance(command, str):
            raise TypeError(_HELD_LINE)
        if changes.get("fix") is not None and command is not None:
            raise ValueError(_FIX_AND_COMMAND)
        values = dict(zip(self._fields, self))
        values.update(changes)
        if "fix" in changes:
            if "fix_words" not in changes:
                values["fix_words"] = None
            values["fix_command"] = None
            if values["fix"] is None:
                values["fix"] = _whole_fix(_one_line(values["fix_words"]), None)
        elif "fix_words" in changes or "fix_command" in changes:
            ready_made = (self.fix is not None and self.fix_command is None
                          and self.fix != self.fix_words)
            if not ready_made or values["fix_command"] is not None:
                values["fix"] = _whole_fix(_one_line(values["fix_words"]),
                                           values["fix_command"])
        return self._held(*values.values())

    __replace__ = _replace

    def __reduce__(self):
        # A copy or an unpickle takes the held values through `_make`, which quotes nothing.
        return type(self)._make, (tuple(self),)


def is_needs_value(value: object) -> bool:
    """True when `value` is spelled as a row's `needs`: a module name (`projects`), or a
    module name with one extra in brackets, the extra in its normalized spelling
    (`ui[gateway]`, `secrets[personal-data]`)."""
    import re

    from .. import names

    if not isinstance(value, str):
        return False
    module, bracket, extra = value.partition("[")
    if not bracket:
        return names.is_module_name(module)
    return (names.is_module_name(module) and extra.endswith("]")
            and re.fullmatch(_EXTRA, extra[:-1]) is not None)


def record(module: str, text: str, *, key: str, fix: str | None = None,
           problem: str | None = None, fix_words: str | None = None,
           fix_command: Sequence[str] | None = None) -> None:
    """Leave a record, `text`, that the next doctor run shows as a `fail` row of `module`.

    `key` names the record: a newer record with the same key replaces it, and
    `clear(module, key)` removes it. `fix` is what resolves it, if anything, as one text.
    `problem`, `fix_words` and `fix_command` (a list of words) are a row's, by the same
    rules and refusals (`Row`): a fix in parts writes `fix` from them, and `fix` with
    `fix_command` is a `ValueError`.

    The file's entry holds `text`, the whole `fix` (None when there is none) and `at`,
    and beside them `problem`, `fix_words` and `fix_command` as its list of words, each
    only when given. The doctor's row for it ends its fix with the command that clears
    the record.
    """
    import time

    _check(module, key)
    fix, fix_words, words, _ = _fix_parts(fix, fix_words, fix_command)
    at = time.strftime(  # noqa: MX7 -- a stored UTC stamp
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    entry = {"text": str(text), "fix": fix, "at": at}
    for name, value in (("problem", _one_line(problem)), ("fix_words", fix_words),
                        ("fix_command", words)):
        if value is not None:
            entry[name] = value

    def put(records: dict) -> dict:
        records[key] = entry
        return records

    _change(module, put)


def _fix_parts(fix, fix_words, fix_command):
    """A fix as `Row` and `record` take it: the whole `fix`, the words on one line, the
    command's words, and its line for this system's shell. `pasted_line` is imported only
    when a command is given."""
    if fix is not None and fix_command is not None:
        raise ValueError(_FIX_AND_COMMAND)
    fix_words = _one_line(fix_words)
    words = line = None
    if fix_command is not None:
        if isinstance(fix_command, str):
            raise TypeError("a doctor row's fix_command is a list of words, such as "
                            "[\"moxi\", \"doctor\"], not a string: give a list of words, "
                            f"not {fix_command!r}")
        words = [str(word) for word in fix_command]
        if not words:
            raise ValueError("a doctor row's fix_command needs at least the program's word")
        from ..terminal import pasted_line

        line = pasted_line(words)
    if fix is None:
        fix = _whole_fix(fix_words, line)
    return fix, fix_words, words, line


def _whole_fix(fix_words, line):
    """The `fix` a row writes from its parts: `<words>. Run: <command>`, or the one part it
    has, or None."""
    if fix_words is not None and line is not None:
        return f"{fix_words}. Run: {line}"
    return line if fix_words is None else fix_words


def _one_line(text):
    """`text` with each line break a space; anything but a string as it is."""
    if not isinstance(text, str):
        return text
    return text.replace("\r\n", " ").translate(_BREAKS)


def clear(module: str, key: str) -> None:
    """Remove `module`'s record `key`. A key with no record is no error."""
    _check(module, key)
    path = _path(module)
    if not path.exists():
        return

    def drop(records: dict) -> dict:
        records.pop(key, None)
        return records

    _change(module, drop)


def health(module: str, daemon: str) -> Row:
    """Run daemon `daemon`'s `HEALTH` target of `module` and return its row.

    The target runs in a worker thread with five seconds; one that overruns, raises or
    returns something other than a `Row` gives a `fail` row naming it. A daemon with no
    `HEALTH` entry gives `ok`, "no health check declared". Raises `ValueError` when
    `daemon` is not a declared daemon of `module` (its `DAEMONS` and `UNITS_FROM`), or the
    module is not present.
    """
    from . import _run

    return _run.health(module, daemon)


def floor_ms() -> float:
    """The median of five starts of `python -I -c pass`, in milliseconds, measured once
    per process."""
    from . import _run

    return _run.floor_ms()


def _check(module: str, key: str) -> None:
    from .. import names

    names.check_module_name(module)
    if not isinstance(key, str) or not key:
        raise ValueError(f"a doctor record's key is a non-empty string, not {key!r}")


def _path(module: str):
    from .. import paths

    # The core's own records (module `moxi`) go by the core's layout, not a module's.
    return paths._layout(module).state_dir() / RECORDS_FILE


def _change(module: str, fn) -> None:
    import json

    from .. import files

    def edit(old: bytes | None) -> bytes:
        records = {}
        if old:
            try:
                loaded = json.loads(old)
            except ValueError:
                loaded = None
            # A file that isn't a JSON object of records can't be read by the doctor
            # either; the change starts it again rather than failing the caller.
            if isinstance(loaded, dict):
                records = loaded
        return (json.dumps(fn(records), indent=2, sort_keys=True, ensure_ascii=False)
                + "\n").encode()

    files.update(_path(module), edit)


__all__ = ["STATES", "RECORDS_FILE", "Row", "is_needs_value", "record", "clear", "health", "floor_ms"]
