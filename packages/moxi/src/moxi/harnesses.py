"""The harness table: each harness's name, display name, process names, home variable,
own folder and tool marks.

    built_in()                       the rows the core ships, by name; reads no config
    table(env=None, settings=None)   those joined with the `harnesses` setting's rows,
                                     and one line per row or key skipped
    known(env=None)                  table()'s rows, or built_in() when the settings
                                     can't be read; never raises
    display_name(name, env=None)     the name a person knows a harness by
    own_dir(name, env=None)          a harness's own folder in `env`
    config_dir(name, env=None)       the folder a harness reads a person's files from
    install_place(name, env=None)    where a harness's own installer puts its program
    binary(name, env=None)           a harness's program: on PATH, else at its install
                                     place

The core ships one row per harness it knows (`moxi._harness_rows`). The `harnesses`
setting (`moxi config moxi`) adds a person's own: a row whose name no shipped row has
adds a harness with every key below. A row whose name a shipped row has gives that
harness its skills and agents folders (the placer's, `moxi.place`), and may widen it,
never narrow it: it may set `display_name` and add `programs` and `tool_marks`, which join
the shipped ones. Its `own_dir_env` and `own_dir` are not read, nor are the shipped
facts `config_dir`, `accounts` and `signin_status`, which no setting row gives (a harness
of yours reads your files from its own folder and has neither of the others), and an
empty `programs` or `tool_marks` removes nothing, so no row makes the agent test name fewer harnesses.

A row's keys, each optional but `name`:

    name          a lower-case word (letters, digits, `-`, `_`)
    display_name  a string that is not blank; the row's name without one
    programs      a list of bare process names: not empty, no whitespace, no `/` or `\\`,
                  not ending in `.exe`
    own_dir_env   a variable name, `[A-Za-z_][A-Za-z0-9_]*`; "" for none
    own_dir       a path, `~`-relative or absolute; "" for none
    tool_marks    a list of variable names

A row that isn't a table, or whose name is bad or repeats an earlier row's, is skipped
whole, as the placer skips it. A new row with a bad key is left out of the table, and a
shipped harness's row with a bad key has that key left out; each says one line. A
program or tool mark that a shipped row of another harness has, in any case, is left out
of any setting row with one line, so no row takes over another harness's process. Of two new
rows that give one program or mark, the first keeps it.

`known()` is what the fences read: a config that can't be read leaves them the shipped
rows, never none. This module loads `dataclasses`, so the light paths (the record step,
statusline's render, cache's segment) read `moxi._harness_rows` instead.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from . import _harness_rows, paths

#: A variable's name: what `own_dir_env` and each tool mark must be.
_VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
#: The keys `table()` reads from a setting row, beside `name`.
IDENTITY_KEYS = ("display_name", "programs", "own_dir_env", "own_dir", "tool_marks")


@dataclass(frozen=True)
class SigninStatus:
    """The command that says whether a harness's folder is signed in: the program run with
    `args`, its answer a JSON object whose field `signed_in` holds whether it is signed
    in, `tier` the plan's tier, `plan_id` the provider's plan id and `who` the field that
    names the signed-in account (None when the answer names nobody)."""

    args: tuple[str, ...]
    signed_in: str
    tier: str
    plan_id: str
    who: str | None = None


@dataclass(frozen=True)
class Facts:
    """One harness's row: its `name` in Moxi, the `display_name` a person knows it by, the
    `programs` the agent test reads, its home variable `own_dir_env` and default folder
    `own_dir` ("" for none; the folder as written, `~` not placed), its `tool_marks`, and
    whether the core ships it (`built_in`). `config_dir` is the folder it reads a person's
    own files from, as written ("" where that is its own folder; the function `config_dir`
    places it). `accounts` says whether its home variable
    moves both its transcripts and its sign-in, so the core setting `accounts` may list
    several accounts of it; `signin_status` is the command that reads its sign-in, or
    None. These three come from the shipped row alone."""

    name: str
    display_name: str
    programs: tuple[str, ...]
    own_dir_env: str
    own_dir: str
    tool_marks: tuple[str, ...]
    built_in: bool = field(default=False, kw_only=True)
    config_dir: str = field(default="", kw_only=True)
    accounts: bool = field(default=False, kw_only=True)
    signin_status: SigninStatus | None = field(default=None, kw_only=True)


def built_in() -> dict[str, Facts]:
    """The rows the core ships, by name, in order. Reads no config."""
    return {row["name"]: Facts(row["name"], row["display_name"], tuple(row["programs"]),
                               row["own_dir_env"], row["own_dir"], tuple(row["tool_marks"]),
                               built_in=True, config_dir=row["config_dir"],
                               accounts=row["accounts"],
                               signin_status=_signin_status(row["signin_status"]))
            for row in _harness_rows.ROWS}


def _signin_status(given) -> SigninStatus | None:
    if given is None:
        return None
    return SigninStatus(tuple(given["args"]), given["signed_in"], given["tier"],
                        given["plan_id"], given.get("who"))


def table(env: Mapping[str, str] | None = None, *, settings=None
          ) -> tuple[dict[str, Facts], list[str]]:
    """The shipped rows joined with the `harnesses` setting's (module doc), by name in
    order, and one line per row or key skipped. `settings` are the core settings as
    `moxi.place.harnesses` takes them; without them they are read from `env`'s config
    file (`os.environ` without one). Raises `moxi.config.ConfigError` when they can't be
    read."""
    from . import place

    if settings is None:
        settings = place._core_settings(env)
    rows = built_in()
    shipped = {name: (facts.programs, facts.tool_marks) for name, facts in rows.items()}
    lines: list[str] = []
    seen: set[str] = set()
    for number, row in enumerate(settings["harnesses"], 1):
        if not isinstance(row, dict):
            continue
        name = row.get("name")
        if (not isinstance(name, str) or not name or not set(name) <= place._NAME_CHARS
                or name in seen):
            continue  # the placer skips it, and says so
        seen.add(name)
        given, bad = _given(row)
        if name in shipped:
            for key in bad:
                lines.append(f"harnesses row {number} ({name}): its {key} is "
                             f"{_PROBLEMS[key]}, so it is not read")
            for key in ("own_dir_env", "own_dir", "config_dir"):
                if (row if key == "config_dir" else given).get(key):
                    lines.append(f"harnesses row {number} ({name}): its {key} is not read, "
                                 f"since {rows[name].display_name}'s comes with Moxi")
        elif bad:
            lines.append(f"harnesses row {number} is skipped: its {bad[0]} is "
                         f"{_PROBLEMS[bad[0]]}")
            continue
        programs = _own(given.get("programs", ()), name, shipped, 0, number, "program", lines)
        marks = _own(given.get("tool_marks", ()), name, shipped, 1, number, "tool mark", lines)
        if name in shipped:
            facts = rows[name]
            rows[name] = Facts(
                name, given.get("display_name") or facts.display_name,
                _joined(facts.programs, programs), facts.own_dir_env, facts.own_dir,
                _joined(facts.tool_marks, marks), built_in=True,
                config_dir=facts.config_dir, accounts=facts.accounts,
                signin_status=facts.signin_status)
        else:
            rows[name] = Facts(name, given.get("display_name") or name, programs,
                               given.get("own_dir_env", ""), given.get("own_dir", ""), marks)
    return rows, lines


def known(env: Mapping[str, str] | None = None) -> dict[str, Facts]:
    """`table()`'s rows, or `built_in()`'s when the settings can't be read. Never
    raises."""
    from . import config

    try:
        return table(env)[0]
    except (config.ConfigError, LookupError, OSError):
        return built_in()


def display_name(name: str, env: Mapping[str, str] | None = None) -> str:
    """The name a person knows harness `name` by (`known()`'s), else `name` itself. Never
    raises."""
    facts = known(env).get(name)
    return name if facts is None else facts.display_name


def own_dir(name: str, env: Mapping[str, str] | None = None) -> Path | None:
    """Harness `name`'s own folder in `env` (`os.environ` without one): its home
    variable's value when that is set and not empty, else its default folder, a leading
    `~` placed under `env`'s home (`moxi.paths.home`) as `moxi.paths.claude_home` places
    it. None when its row gives neither or no row has that name. A shipped name reads no
    config. Raises `LookupError`, as `moxi.paths.home` does, when the home is needed and
    nothing places one."""
    facts = built_in().get(name)
    if facts is None:
        facts = known(env).get(name)
    if facts is None:
        return None
    return paths._own_dir(facts.own_dir_env, facts.own_dir, env)


#: What a row's `config_dir` starts with when the folder is in the user's config folder.
_IN_CONFIG_HOME = "$XDG_CONFIG_HOME/"


def config_dir(name: str, env: Mapping[str, str] | None = None) -> Path | None:
    """The folder harness `name` reads a person's own files from in `env` (`os.environ`
    without one): its row's `config_dir`, else its own folder (`own_dir`, its variable
    included). A leading `$XDG_CONFIG_HOME/` is that variable's folder, taken as given,
    when it is set and not empty, else `~/.config`, on Windows too; a leading `~` is
    placed under `env`'s home (`moxi.paths.home`). None when no row has that name, or it
    has neither folder. A shipped name reads no config. Raises `LookupError` as `own_dir`
    does."""
    facts = built_in().get(name)
    written = facts.config_dir if facts is not None else ""
    if not written:
        return own_dir(name, env)
    if written.startswith(_IN_CONFIG_HOME):
        rest = written.removeprefix(_IN_CONFIG_HOME)
        given = (os.environ if env is None else env).get("XDG_CONFIG_HOME")
        if given:
            return Path(given) / rest
        written = f"~/.config/{rest}"
    return paths._own_dir("", written, env)


#: Where a harness's own installer puts its program, as parts under the home: Claude
#: Code's installer puts `claude` in `~/.local/bin`.
_INSTALL_DIRS = {"claude": (".local", "bin")}


def install_place(name: str, env: Mapping[str, str] | None = None) -> Path | None:
    """Where harness `name`'s own installer puts its program, under the home `env` places
    (`moxi.paths.home`): its first program in its install folder, with `.exe` on
    Windows (`~/.local/bin/claude` for Claude Code). None for a harness with no known
    install folder, or when nothing places the home. Reads no config."""
    facts = built_in().get(name)
    parts = _INSTALL_DIRS.get(name)
    if facts is None or parts is None or not facts.programs:
        return None
    try:
        base = paths.home(env)
    except LookupError:
        return None
    program = facts.programs[0] + (".exe" if paths._WINDOWS else "")
    return base.joinpath(*parts, program)


def binary(name: str, env: Mapping[str, str] | None = None) -> str | None:
    """Harness `name`'s program as a service would run it: its first program on `env`'s
    PATH (`os.environ` without one), else at its install place (`install_place`) when
    that is a file this account may run, since a user service's PATH often lacks that
    folder. None when neither has it, or the table has no such harness."""
    import shutil

    effective_env = os.environ if env is None else env
    facts = built_in().get(name) or known(env).get(name)
    if facts is None or not facts.programs:
        return None
    found = shutil.which(facts.programs[0], path=effective_env.get("PATH"))
    if found:
        return found
    place = install_place(name, env)
    if place is not None and place.is_file() and os.access(place, os.X_OK):
        return str(place)
    return None


# -- a setting row's keys --------------------------------------------------------------------

_PROBLEMS = {
    "display_name": "not a string with words in it",
    "programs": "not a list of bare process names",
    "own_dir_env": "not a variable name",
    "own_dir": "not a ~-relative or absolute path",
    "tool_marks": "not a list of variable names",
}


def _given(row: Mapping) -> tuple[dict, list[str]]:
    """The identity keys `row` gives that hold to the grammar, and the names of those that
    don't, in `IDENTITY_KEYS` order."""
    given: dict = {}
    bad: list[str] = []
    for key in IDENTITY_KEYS:
        if key not in row:
            continue
        value = _valid(key, row[key])
        if value is None:
            bad.append(key)
        else:
            given[key] = value
    return given, bad


def _valid(key: str, value):
    """`value` as key `key` keeps it, or None when it breaks the key's grammar."""
    if key == "display_name":
        return value if isinstance(value, str) and value.strip() else None
    if key == "own_dir_env":
        ok = isinstance(value, str) and (not value or _VARIABLE.fullmatch(value))
        return value if ok else None
    if key == "own_dir":
        ok = isinstance(value, str) and (not value or paths._home_relative(value)
                                         or os.path.isabs(value))
        return value if ok else None
    if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
        return None
    test = _program if key == "programs" else _VARIABLE.fullmatch
    if not all(test(v) for v in value):
        return None
    return tuple(dict.fromkeys(value))


def _program(value: str) -> bool:
    """Whether `value` is a bare process name the walk can match."""
    return (bool(value) and not any(c.isspace() or c in "/\\" for c in value)
            and not value.lower().endswith(".exe"))


def _own(values: tuple[str, ...], name: str, shipped: dict, at: int, number: int,
         what: str, lines: list[str]) -> tuple[str, ...]:
    """`values` without those a shipped row of another harness has, each left out with one
    line."""
    kept: list[str] = []
    for value in values:
        owner = next((other for other, facts in shipped.items() if other != name
                      and value.casefold() in {v.casefold() for v in facts[at]}), None)
        if owner is None:
            kept.append(value)
        else:
            lines.append(f"harnesses row {number} ({name}): {what} {value} is "
                         f"{owner}'s, which comes with Moxi, so it is not read")
    return tuple(kept)


def _joined(first: tuple[str, ...], more: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(first + more))


__all__ = [
    # keep-sorted start
    "Facts",
    "IDENTITY_KEYS",
    "SigninStatus",
    "binary",
    "built_in",
    "config_dir",
    "display_name",
    "install_place",
    "known",
    "own_dir",
    "table",
    # keep-sorted end
]
