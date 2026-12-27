"""The text of the list of choices (`moxi.choices`), and the process that prints it at the
end of an install.

`moxi install` starts `child()` in a fresh process twice, since the install may have
replaced the moxi it runs from: before the first settle step to read the lines as they
are (`{"do": "begin"}`), and after the last to get the text (`{"do": "end", ...}`). A
request is one JSON object on standard input, the answer one on standard output.

In between, the settle steps leave what the state doesn't hold in `install-list.json`, in
the core's state directory: what the person answered about their own (`own`), which timers
that were on a step set off (`set_off`), and what failed (`failed`). The first process
starts the file, and the second leaves in it only which lines the install added or changed
(`new`), which `moxi modules --choices --json` shows. `note` outside an install, where no
file waits for it, writes nothing.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import textwrap
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import asdict, replace
from pathlib import Path

from .choices import OFF, ON, YOURS, Choice

FILE = "install-list.json"
#: The most columns of a row, and the rows the list aims at.
COLUMNS = 80
ROWS = 28
#: The narrowest column of module names, and of settings keys.
_NAMES = 8
_KEYS = 23

_ASK_OFF = "Off. Turn one on: moxi config set MODULE KEY true"
_ADD = "Not installed. Add one: moxi install NAME"


# -- what the settle steps leave for the end of the install ---------------------------------

def path() -> Path:
    from . import paths

    return paths.core().state_dir() / FILE


def _notes() -> dict:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _keep(data: dict) -> None:
    """Write the notes. One that can't be written costs the list a word, never the
    install."""
    from . import files

    try:
        files.atomic_write(path(), json.dumps(data))
    except OSError:
        pass


def note(kind: str, module: str, what: str | None) -> None:
    """Leave `what` about `module` for the install that is running: under `own` the last
    answer about something of the person's (`yes`, `no` or `nobody`, cleared by None),
    under `set_off` a switch, under `failed` a few words."""
    data = _notes()
    if not isinstance(data.get(kind), dict):
        return
    if kind == "own" and what is None:
        if module not in data[kind]:
            return
        del data[kind][module]
    elif kind == "own":
        data[kind][module] = what
    else:
        data[kind].setdefault(module, []).append(what)
    _keep(data)


# -- what a module prints while it is read ---------------------------------------------------

@contextlib.contextmanager
def _only_the_answer() -> Iterator[None]:
    """Keep standard output for the list: inside, what a module's own code prints goes to
    standard error, and so does what a program it starts prints. That one writes to the
    descriptor it inherits, so descriptor 1 is moved as well as `sys.stdout`; on Windows
    moving it moves the console program's standard output handle too."""
    streams = [stream for stream in dict.fromkeys((sys.stdout, sys.__stdout__)) if stream]

    def is_open(fd: int) -> bool:
        try:
            os.fstat(fd)
        except OSError:
            return False
        return True

    def flush() -> None:
        for stream in streams:
            with contextlib.suppress(OSError, ValueError):
                stream.flush()

    flush()
    # Either may be closed, and a descriptor opened here then takes its number.
    had_output = is_open(1)
    had_error = is_open(2)
    aside = 2 if had_error else os.open(os.devnull, os.O_WRONLY)
    kept = os.dup(1) if had_output else None
    if aside != 1:
        os.dup2(aside, 1)
        if not had_error:
            os.close(aside)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            yield
    finally:
        flush()  # by code that holds the stream itself
        if kept is None:
            os.close(1)
        else:
            os.dup2(kept, 1)
            os.close(kept)


# -- the text -----------------------------------------------------------------------------

def _wrap(first: str, text: str, indent: int) -> list[str]:
    """`text` after `first`, its later rows under column `indent`."""
    rows = textwrap.wrap(text, width=COLUMNS, initial_indent=first,
                         subsequent_indent=" " * indent, break_long_words=False,
                         break_on_hyphens=False)
    return rows or [first.rstrip()]


def _change(text: str, indent: int) -> list[str]:
    """The row that says how to change a line. Each `moxi` command in it stays on one row,
    so it can be copied, even where it is longer than a row."""
    tied = re.sub(r"\bmoxi [^,]*", lambda found: found.group().replace(" ", "\0"), text)
    return [row.replace("\0", " ") for row in _wrap(" " * indent, tied, indent)]


def _entry(line: Choice, width: int) -> list[str]:
    """A line in words, with the row below that changes it."""
    label = line.label or {ON: "off", OFF: "on", YOURS: "change it"}[line.state]
    below = f"{label}: {line.change}" if line.change else line.label
    rows = _wrap(f"  {line.module:<{width}}  ", line.words, width + 4)
    return rows + (_change(below, width + 4) if below else [])


def _by_key(line: Choice) -> bool:
    """Whether the heading of *Off* gives the command of `line`."""
    from .terminal import pasted_line

    return line.key is not None and line.change == pasted_line(
        ["moxi", "config", "set", line.module, line.key, "true"])


def _off(lines: list[Choice], width: int, set_off: Mapping[str, list[str]],
         whole: Callable[[str], bool]) -> list[str]:
    """The rows of *Off*. A module `whole` doesn't hold for gets one row for all its lines,
    but for a timer an install set off."""
    keys = max([_KEYS, *(len(line.key or "") for line in lines if _by_key(line))])
    rows, counted = [], set()
    for line in lines:
        again = line.key is not None and line.key in set_off.get(line.module, ())
        others = [other for other in lines if other.module == line.module]
        if not again and len(others) > 1 and not whole(line.module):
            if line.module not in counted:
                counted.add(line.module)
                rows += _wrap(f"  {line.module:<{width}}  ", f"{len(others)} off: "
                              f"moxi modules --choices {line.module}", width + 4)
            continue
        words = line.words + (" (changed, so off again)" if again else "")
        if _by_key(line):
            first = f"  {line.module:<{width}}  {line.key:<{keys}}   "
            rows += _wrap(first, words, len(first))
        else:
            rows += _entry(line, width)
    return rows


def _rest(names: list[str], *, after_offers: bool) -> list[str]:
    """The names of the packages nobody here offers, on two rows at most."""
    first = "  Also: " if after_offers else "  "
    for shown in range(len(names), 0, -1):
        text = ", ".join(names[:shown])
        if shown < len(names):
            text += f", and {len(names) - shown} more: moxi modules --available"
        rows = _wrap(first, text, len(first))
        if len(rows) <= 2:
            return rows
    return []


def rows(lines: Iterable[Choice], *, offers: Iterable[dict] = (), rest: Iterable[str] = (),
         needs: Iterable[Choice] = (), own: Mapping[str, str] | None = None,
         set_off: Mapping[str, list[str]] | None = None, typed: str | None = None,
         footer: str | None = None, capped: bool = False) -> list[str]:
    """The list, group by group. `needs` are what failed; `own` is what the person
    answered in this install, by module, or None outside one; `set_off` the switches it
    set off. With `capped`, a list longer than `ROWS` keeps the *Off* rows of `typed` and
    gives each other module one."""
    lines = sorted(lines, key=lambda line: (line.module, line.key or ""))
    offers, rest, needs = list(offers), list(rest), list(needs)
    width = max([_NAMES, *(len(line.module) for line in [*needs, *lines])])

    def made(whole: Callable[[str], bool]) -> list[str]:
        out: list[str] = []
        if needs:
            out.append("Needs a look")
            for line in needs:
                out += _entry(line, width)
        on = [line for line in lines if line.state == ON]
        if on:
            out.append("On")
            for line in on:
                out += _entry(line, width)
        for heading, yours in _yours([line for line in lines if line.state == YOURS], own):
            out.append(heading)
            for line in yours:
                out += _entry(line, width)
        off = [line for line in lines if line.state == OFF]
        if off:
            out.append(_ASK_OFF)
            out += _off(off, width, set_off or {}, whole)
        if offers or rest:
            out.append(_ADD)
            names = max([_NAMES, *(len(row["name"]) for row in offers)])
            for row in offers:
                out += _wrap(f"  {row['name']:<{names}}  ", row["words"], names + 4)
            out += _rest(rest, after_offers=bool(offers))
        if footer:
            out += ["", footer]
        return out

    everything = made(lambda module: True)
    if not capped or len(everything) <= ROWS:
        return everything
    return made(lambda module: module == typed)


def _yours(lines: list[Choice], own: Mapping[str, str] | None
           ) -> list[tuple[str, list[Choice]]]:
    """The person's own by what became of it, each group with its heading."""
    if own is None:
        return [("Yours", lines)] if lines else []
    headings = {
        "yes": "Yours, changed as you said",
        "no": "Yours, left as it was",
        "nobody": "Yours. Nobody was there to ask, so it was left as it was",
        "failed": "Yours. See the setup result above"}
    groups: dict[str, list[Choice]] = {answer: [] for answer in headings}
    for line in lines:
        answer = own.get(line.module)
        groups[answer if answer in groups else "no"].append(line)
    return [(headings[answer], group) for answer, group in groups.items() if group]


# -- moxi modules --choices -----------------------------------------------------------------

def show(module: str | None, *, as_json: bool) -> int:
    """`moxi modules --choices [MODULE] [--json]`: every line of `module`, or of every
    module here. What can't be read is said on standard error, and the exit is then 1.
    What a module prints while it is read goes there too, so the list stands alone."""
    from . import catalogue, choices

    with _only_the_answer():
        lines, problems = choices.read(None if module is None else [module])
        try:
            offers, rest = choices.not_installed(module)
        except (OSError, catalogue.CatalogueError) as exc:
            offers, rest = [], []
            problems.append(f"Moxi's catalogue can't be read: {exc}")
    if as_json:
        new = _notes().get("new")
        new = new if isinstance(new, list) else []
        print(json.dumps({
            "choices": [{**_plain(line), "new": _same(line) in new} for line in lines],
            "not_installed": offers + (rest if module is None else [])}, indent=2))
    else:
        text = rows(lines, offers=offers, typed=module,
                    rest=[row["name"] for row in rest] if module is None else ())
        print("\n".join(text) if text else "Nothing to list: no choice is settled here yet.")
        if offers or (rest and module is None):
            print("\nWhat each package adds: moxi modules")
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


def _plain(line: Choice) -> dict:
    """A line as JSON shows it: the names of its fields, less `label`."""
    return {name: value for name, value in asdict(line).items() if name != "label"}


def _same(line: Choice) -> list:
    """What makes a line the same one after an install: a switch by its key and state,
    another by its words. Its command can change with what else is installed."""
    return [line.module, line.state, line.key or line.words]


# -- the install's two processes ------------------------------------------------------------

def child() -> int:
    """Answer one request of `moxi install` (module text). What a module prints while it
    is read goes to standard error, so the answer stands alone."""
    request = json.load(sys.stdin)
    with _only_the_answer():
        answer = _begin() if request.get("do") == "begin" else {"text": _end(request)}
    print(json.dumps(answer))
    return 0


def _begin() -> dict:
    """Every line as the install finds it, those of a module whose setup never finished
    included. Starts the notes."""
    from . import choices

    lines = choices.listed()
    _keep({"own": {}, "set_off": {}, "failed": {}})
    return {"lines": [_same(line) for line in lines]}


def _end(request: Mapping) -> str:
    """The end of an install of `module`. With `whole` it is the whole list; else only
    what isn't among `before`, the lines the install found; every line of a module it
    installed is new, since those may be read once the package is in. `installed` are
    those modules, `failed` those it couldn't set up: each with `words` or None, the `command`
    to run again, `skills`, the same one placing the module's skills, and `put_right`, what
    has to be done to either first, up to the word `run`, or an empty text."""
    from . import catalogue, choices

    module, installed = request["module"], request.get("installed") or []
    whole = bool(request.get("whole"))
    before = [line for line in request.get("before") or () if line[0] not in installed]
    notes = _notes()
    lines, problems = choices.read()
    # A failed module's settings may not all be written, and its commands give them again.
    failed = {row["module"]: row for row in request.get("failed") or ()}

    def label(row: Mapping, otherwise: str | None) -> str | None:
        return f"{row['put_right']}run" if row.get("put_right") else otherwise

    lines = [replace(line, change=failed[line.module].get("skills") or line.change,
                     label=label(failed[line.module], line.label))
             if line.module in failed
             and line.change == f"moxi install {line.module} --skills" else line
             for line in lines]
    set_off = notes.get("set_off") or {}
    new = [line for line in lines if _same(line) not in before
           or (line.key is not None and line.key in set_off.get(line.module, ()))]
    _keep({"new": [_same(line) for line in new]})
    told = notes.get("failed") or {}
    needs = [Choice(row["module"], OFF,
                    f"{row.get('words') or ', '.join(told.get(row['module'], ())) or _UNSAID}"
                    f"; see above", row["command"], label=label(row, "run again"))
             for row in failed.values()]
    own = {name: "failed" if name in failed and answer == "yes" else answer
           for name, answer in (notes.get("own") or {}).items()}
    if whole:
        try:
            offers, rest = choices.not_installed(module)
        except (OSError, catalogue.CatalogueError) as exc:
            offers, rest = [], []
            problems.append(f"Moxi's catalogue can't be read: {exc}")
        footer = ("This list again: moxi modules --choices"
                  "     What each package adds: moxi modules")
        out = rows(lines, offers=offers, rest=[row["name"] for row in rest], needs=needs,
                   own=own, set_off=set_off, typed=module, footer=footer, capped=True)
        return "\n".join([*_header(module, installed), *problems, "", *out])
    out = rows(new, needs=needs, own=own, set_off=set_off)
    head = _header(module, installed) if new or installed else []
    if new and not needs:
        head[-1] += " New:"
    nothing = "Nothing else changed" if new or installed or needs else "Nothing changed"
    return "\n".join([*head, *problems, *out,
                      f"{nothing}. All of it: moxi modules --choices {module}"])


_UNSAID = "its setup didn't finish"


def _header(module: str, installed: list[str]) -> list[str]:
    """What the install brought, on as many rows as it takes."""
    from . import choices, modules

    def named(name: str) -> str:
        return f"{name} {modules.announced(name).version or ''}".rstrip()

    others = [named(name) for name in sorted(installed) if name != module]
    if module in installed:
        text = f"Installed {named(module)}"
        text += f", with {choices._and(others)}." if others else "."
    else:
        text = f"{module} was already installed; its setup ran again."
        text += f" Installed {choices._and(others)}." if others else ""
    return textwrap.wrap(text, width=COLUMNS, break_long_words=False)
